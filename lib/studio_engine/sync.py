"""Turn-based workspace sync through a private Git remote (for example a private GitHub repository).

For teams that cannot share one folder (different cities or countries). Every member keeps a full clone of
the workspace. Only ONE member may change it at a time: the "turn" holder recorded in `.studio/turn.json`,
which is itself committed and pushed. Write operations of the engine refuse to run without the turn
(see Workspace.lock), so two people can never edit diverging copies.

    start  : fetch, fast-forward, take the turn, push the claim   (refused if someone else holds it)
    save   : commit and push progress, keep the turn
    finish : commit, push and hand the turn back
    release: admin-only forced hand-back when the holder is unreachable

Only fast-forward merges are performed: if histories ever diverge the engine stops and changes nothing
instead of merging JSON. Large media go through Git LFS when it is installed.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import socket
import subprocess

from .util import StudioError, atomic_write_json, check_actor, now, read_json
from .workspace import MARKER, Workspace

TURN = ".studio/turn.json"
BRANCH = "main"
GITIGNORE = """# MA Ocean Animation Studio: local-only files (never shared)
.studio/write.lock
.studio/probe-*
.studio/lock-breaks.jsonl
.tmp-*
**/.tmp-*
backups/
inbox/
"""
LFS_PATTERNS = ["*.png", "*.jpg", "*.jpeg", "*.webp", "*.gif", "*.tif", "*.tiff", "*.psd",
                "*.mp4", "*.mov", "*.mkv", "*.webm", "*.wav", "*.mp3", "*.aac", "*.m4a", "*.flac", "*.ogg",
                "*.zip", "*.pdf"]
MAX_PLAIN_FILE = 50 * 1024 * 1024  # GitHub warns at 50 MB and refuses files over 100 MB without LFS


def _git(root, *args, check=True, actor=None) -> subprocess.CompletedProcess:
    if not shutil.which("git"):
        raise StudioError("GIT_MISSING", "Git is not installed on this computer (install Git for Windows / git).")
    cmd = ["git"]
    if actor:
        cmd += ["-c", f"user.name={actor}", "-c", "user.email=studio@localhost"]
    cmd += ["-c", "core.quotePath=false", "-C", str(root), *args]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise StudioError("GIT_FAILED", f"git {' '.join(args)} failed", stderr=r.stderr.strip()[-2000:],
                          stdout=r.stdout.strip()[-1000:])
    return r


def lfs_available() -> bool:
    return bool(shutil.which("git")) and subprocess.run(["git", "lfs", "version"], capture_output=True).returncode == 0


def is_git_mode(ws: Workspace) -> bool:
    return (ws.meta.get("settings", {}).get("sync") or {}).get("mode") == "git"


def read_turn(ws: Workspace) -> dict:
    return read_json(ws.root / TURN, default={"holder": None})


def _write_turn(ws: Workspace, holder: str | None, by: str, note: str | None = None) -> dict:
    t = {"holder": holder, "since": now() if holder else None, "host": socket.gethostname() if holder else None,
         "changed_by": by, "changed_at": now()}
    if note:
        t["note"] = note
    atomic_write_json(ws.root / TURN, t)
    return t


def _dirty(ws: Workspace) -> list[str]:
    out = _git(ws.root, "status", "--porcelain", "--untracked-files=all").stdout
    return [ln[3:] for ln in out.splitlines() if ln.strip()]


def _has_remote(ws: Workspace) -> bool:
    return bool(_git(ws.root, "remote", check=False).stdout.strip())


def _fetch_ff(ws: Workspace) -> dict:
    """Fetch and fast-forward to the remote. Never merges, never discards local commits."""
    if not _has_remote(ws):
        return {"remote": False}
    _git(ws.root, "fetch", "origin", BRANCH)
    remote = f"origin/{BRANCH}"
    if _git(ws.root, "rev-parse", "--verify", "--quiet", remote, check=False).returncode != 0:
        return {"remote": True, "remote_branch": False}
    ahead = int(_git(ws.root, "rev-list", "--count", f"{remote}..HEAD").stdout.strip())
    behind = int(_git(ws.root, "rev-list", "--count", f"HEAD..{remote}").stdout.strip())
    if ahead and behind:
        raise StudioError("DIVERGED", "This copy and the shared copy have both changed. Nothing was merged or lost; "
                                      "an admin must reconcile them (see docs/ar/operating-guide.md).",
                          ahead=ahead, behind=behind)
    if behind:
        _git(ws.root, "merge", "--ff-only", remote)
    return {"remote": True, "ahead": ahead, "pulled_commits": behind}


def _commit(ws: Workspace, actor: str, message: str) -> str | None:
    _check_sizes(ws)
    _git(ws.root, "add", "-A")
    if not _git(ws.root, "diff", "--cached", "--name-only").stdout.strip():
        return None
    _git(ws.root, "commit", "-q", "-m", message, actor=actor)
    return _git(ws.root, "rev-parse", "--short", "HEAD").stdout.strip()


def _check_sizes(ws: Workspace) -> None:
    lfs = (ws.root / ".gitattributes").exists() and lfs_available()
    lfs_ext = {p[1:] for p in LFS_PATTERNS}
    big = []
    for rel in _dirty(ws):
        p = ws.root / rel.strip('"')
        if p.is_file() and p.stat().st_size > MAX_PLAIN_FILE and not (lfs and p.suffix.lower() in lfs_ext):
            big.append({"file": rel, "mb": round(p.stat().st_size / 1048576, 1)})
    if big:
        raise StudioError("FILE_TOO_LARGE", "These files are too large for Git without Git LFS. Install Git LFS "
                                            "(included with Git for Windows) and run 'sync enable-lfs'.", files=big)


def _push(ws: Workspace) -> None:
    if not _has_remote(ws):
        return
    r = _git(ws.root, "push", "-u", "origin", BRANCH, check=False)
    if r.returncode != 0:
        raise StudioError("PUSH_REJECTED", "Upload to the shared copy was refused. Your work is safe on this computer.",
                          stderr=r.stderr.strip()[-2000:])


def _require_holder(ws: Workspace, actor: str) -> dict:
    t = read_turn(ws)
    if t.get("holder") != actor:
        raise StudioError("NOT_YOUR_TURN", f"'{actor}' does not hold the turn (holder: {t.get('holder')}).", turn=t)
    return t


# ---------------------------------------------------------------- public operations

def enable(ws: Workspace, actor: str, remote: str | None) -> dict:
    """Turn an existing workspace into a Git-synced one and push it to an EMPTY private remote."""
    actor = ws.require_role(actor, "admin")
    if is_git_mode(ws):
        raise StudioError("ALREADY_ENABLED", "Git sync is already enabled for this workspace.")
    if ws.lock_holder():
        raise StudioError("LOCKED", "Workspace is being written right now; try again shortly.")
    if (ws.root / ".git").exists():
        raise StudioError("ALREADY_GIT", "This folder is already a Git repository; use a plain workspace folder.")
    _git(ws.root, "init", "-q", "-b", BRANCH)
    (ws.root / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    lfs = lfs_available()
    if lfs:
        _git(ws.root, "lfs", "install", "--local")
        (ws.root / ".gitattributes").write_text(
            "".join(f"{p} filter=lfs diff=lfs merge=lfs -text\n" for p in LFS_PATTERNS), encoding="utf-8")
    with ws.lock(actor, _sync=True):
        meta = ws.meta
        meta.setdefault("settings", {})["sync"] = {"mode": "git", "branch": BRANCH, "lfs": lfs, "enabled_at": now(),
                                                   "enabled_by": actor}
        meta["settings"]["concurrency"] = "git-turn-single-writer"
        ws.save_doc(ws.meta_path, meta)
        _write_turn(ws, actor, actor)
        ws.audit(actor, "sync.enable", "git", {"lfs": lfs, "remote_set": bool(remote)})
    sha = _commit(ws, actor, "Studio: enable shared sync")
    if remote:
        _git(ws.root, "remote", "add", "origin", remote)
        _push(ws)
    return {"enabled": True, "lfs": lfs, "commit": sha, "pushed": bool(remote), "turn_holder": actor,
            "next": "share the private repository with your colleague, then run 'sync finish' to hand back the turn"}


def join(remote: str, dest: str, actor: str | None) -> dict:
    """Clone the shared workspace onto this computer."""
    d = pathlib.Path(dest).resolve()
    if d.exists() and any(d.iterdir()):
        raise StudioError("NOT_EMPTY", f"{d} is not empty; choose a new empty folder.")
    d.parent.mkdir(parents=True, exist_ok=True)
    if lfs_available():
        subprocess.run(["git", "lfs", "install", "--skip-repo"], capture_output=True)
    _git(d.parent, "clone", "-q", remote, str(d))
    if not (d / MARKER).exists():
        raise StudioError("NOT_A_WORKSPACE", "The repository does not contain a studio workspace.")
    ws = Workspace.open(d)
    if not is_git_mode(ws):
        raise StudioError("NOT_SYNCED", "That workspace is not set up for shared sync.")
    if (ws.root / ".gitattributes").exists():
        if not lfs_available():
            raise StudioError("LFS_MISSING", "This workspace stores media with Git LFS; install Git LFS and retry.")
        _git(ws.root, "lfs", "pull")
    member = bool(actor) and actor in ws.meta["members"]
    return {"workspace": str(ws.root), "member": member, "turn": read_turn(ws),
            "next": "take the turn with 'sync start' before changing anything" if member
            else "ask the admin to add you as a member (they need the turn), then 'sync start'"}


def status(ws: Workspace, actor: str | None, fetch: bool = True) -> dict:
    if not is_git_mode(ws):
        return {"mode": "folder", "note": "shared-folder mode (no Git sync)"}
    out = {"mode": "git", "local_turn": read_turn(ws), "dirty_files": _dirty(ws)[:50], "remote": _has_remote(ws)}
    if fetch and out["remote"]:
        r = _git(ws.root, "fetch", "origin", BRANCH, check=False)
        out["fetch_ok"] = r.returncode == 0
        if r.returncode == 0 and not out["dirty_files"]:
            try:  # safe refresh: fast-forward only, clean tree only
                out["pulled_commits"] = _fetch_ff(ws).get("pulled_commits", 0)
                out["local_turn"] = read_turn(ws)
            except StudioError as e:
                out["diverged"] = e.to_dict()
        if r.returncode == 0:
            remote = f"origin/{BRANCH}"
            raw = _git(ws.root, "show", f"{remote}:{TURN}", check=False)
            out["shared_turn"] = json.loads(raw.stdout) if raw.returncode == 0 else None
            out["ahead"] = int(_git(ws.root, "rev-list", "--count", f"{remote}..HEAD").stdout.strip())
            out["behind"] = int(_git(ws.root, "rev-list", "--count", f"HEAD..{remote}").stdout.strip())
        else:
            out["fetch_error"] = r.stderr.strip()[-500:]
    turn = out.get("shared_turn") or out["local_turn"]
    out["holder"] = turn.get("holder")
    out["you_hold_turn"] = bool(actor) and turn.get("holder") == actor
    log = _git(ws.root, "log", "-5", "--format=%h|%an|%ad|%s", "--date=iso", check=False).stdout.splitlines()
    out["recent"] = [dict(zip(["commit", "by", "at", "message"], ln.split("|", 3))) for ln in log]
    return out


def start(ws: Workspace, actor: str) -> dict:
    """Take the turn: get the latest shared copy, then claim it for `actor`."""
    actor = check_actor(actor)
    if actor not in ws.meta["members"]:
        raise StudioError("UNKNOWN_MEMBER", f"'{actor}' is not a member of this workspace.")
    if not is_git_mode(ws):
        raise StudioError("NOT_SYNCED", "Git sync is not enabled for this workspace.")
    dirty = _dirty(ws)
    if dirty and read_turn(ws).get("holder") != actor:
        raise StudioError("LOCAL_CHANGES", "This copy has unsaved changes made without the turn; nothing was changed.",
                          files=dirty[:50])
    ff = _fetch_ff(ws)
    if actor not in ws.meta["members"]:
        raise StudioError("UNKNOWN_MEMBER", f"'{actor}' is no longer a member of this workspace.")
    t = read_turn(ws)
    if t.get("holder") == actor:
        return {"turn": t, "already_yours": True, **ff}
    if t.get("holder"):
        raise StudioError("TURN_TAKEN", f"{t['holder']} is working now (since {t.get('since')}). Wait until they finish.",
                          turn=t)
    with ws.lock(actor, _sync=True):
        t = _write_turn(ws, actor, actor)
        ws.audit(actor, "sync.start", "turn", {})
    _commit(ws, actor, f"Studio: {actor} starts working")
    try:
        _push(ws)
    except StudioError:
        # someone else claimed it first: drop only our claim commit (the tree was clean before it)
        _git(ws.root, "fetch", "origin", BRANCH, check=False)
        _git(ws.root, "reset", "-q", "--hard", f"origin/{BRANCH}")
        raise StudioError("TURN_TAKEN", "Someone else started at the same moment. Try again in a minute.",
                          turn=read_turn(ws))
    return {"turn": t, **ff}


def save(ws: Workspace, actor: str, message: str | None = None) -> dict:
    actor = check_actor(actor)
    _require_holder(ws, actor)
    if ws.lock_holder():
        raise StudioError("LOCKED", "A write is in progress; try again shortly.")
    sha = _commit(ws, actor, f"Studio: {actor} — {message or 'progress'}")
    _push(ws)
    return {"commit": sha, "uploaded": _has_remote(ws), "turn_kept": True}


def finish(ws: Workspace, actor: str, message: str | None = None) -> dict:
    actor = check_actor(actor)
    _require_holder(ws, actor)
    if ws.lock_holder():
        raise StudioError("LOCKED", "A write is in progress; try again shortly.")
    sha = _commit(ws, actor, f"Studio: {actor} — {message or 'progress'}")
    with ws.lock(actor, _sync=True):
        _write_turn(ws, None, actor)
        ws.audit(actor, "sync.finish", "turn", {"commit": sha})
    _commit(ws, actor, f"Studio: {actor} finished working")
    _push(ws)
    return {"commit": sha, "uploaded": _has_remote(ws), "turn": read_turn(ws)}


def force_release(ws: Workspace, actor: str, reason: str) -> dict:
    """Admin hands the turn back when the holder cannot (lost computer, travel). The holder's unsent work stays
    on their computer; when they next sync the engine reports DIVERGED instead of overwriting anything."""
    actor = ws.require_role(actor, "admin")
    if not reason or not reason.strip():
        raise StudioError("REASON_REQUIRED", "A reason is required to take the turn from someone.")
    if _dirty(ws) and read_turn(ws).get("holder") != actor:
        raise StudioError("LOCAL_CHANGES", "This copy has unsaved changes; nothing was changed.", files=_dirty(ws)[:50])
    _fetch_ff(ws)
    prev = read_turn(ws)
    if not prev.get("holder"):
        return {"turn": prev, "note": "nobody held the turn"}
    with ws.lock(actor, _sync=True):
        t = _write_turn(ws, None, actor, note=f"forced release of {prev['holder']}: {reason}")
        ws.audit(actor, "sync.force_release", "turn", {"previous": prev, "reason": reason})
    _commit(ws, actor, f"Studio: {actor} released the turn of {prev['holder']} ({reason})")
    _push(ws)
    return {"previous": prev, "turn": t}


def enable_lfs(ws: Workspace, actor: str) -> dict:
    actor = check_actor(actor)
    _require_holder(ws, actor)
    if not lfs_available():
        raise StudioError("LFS_MISSING", "Git LFS is not installed on this computer.")
    _git(ws.root, "lfs", "install", "--local")
    (ws.root / ".gitattributes").write_text(
        "".join(f"{p} filter=lfs diff=lfs merge=lfs -text\n" for p in LFS_PATTERNS), encoding="utf-8")
    with ws.lock(actor, _sync=True):
        meta = ws.meta
        meta["settings"]["sync"]["lfs"] = True
        ws.save_doc(ws.meta_path, meta)
    return {"lfs": True, "note": "new media files will be stored with Git LFS from now on"}
