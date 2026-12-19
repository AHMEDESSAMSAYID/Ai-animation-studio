"""One location for every production file.

Every file the studio uses must live inside the workspace folder (the project path). Files that arrive from
anywhere else (a browser download in ~/Downloads, a file on the Desktop, another drive) are MOVED into
`<workspace>/inbox/…` before the engine uses them, with a hash check and a record of where they came from,
so no copy is left scattered on the computer.

    bring_in(ws, path)        move one outside file into the workspace (no-op for files already inside)
    strays(ws, since)         media files in the watched download folders that are not in the project yet
    collect(ws, attempt=…)    move those files into inbox/<ATTEMPT>/ (browser downloads of a generation)
"""
from __future__ import annotations

import datetime as _dt
import os
import pathlib
import shutil
import time

from .util import StudioError, append_jsonl, now, read_jsonl, sha256_file

MEDIA_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff", ".mp4", ".mov", ".mkv", ".webm",
             ".wav", ".mp3", ".aac", ".m4a", ".flac", ".ogg", ".srt"}
PARTIAL_EXT = {".crdownload", ".part", ".download", ".tmp"}
LOG = ".studio/files.jsonl"


def is_media(path: str | os.PathLike) -> bool:
    return pathlib.Path(str(path)).suffix.lower() in MEDIA_EXT


def inside(ws, path: str | os.PathLike) -> bool:
    try:
        pathlib.Path(path).expanduser().resolve().relative_to(ws.root)
        return True
    except ValueError:
        return False


def inbox(ws) -> pathlib.Path:
    return ws.root / "inbox"


def watch_dirs(ws) -> list[pathlib.Path]:
    """Folders where browsers and people usually drop files. Extra folders: settings.files.watch_dirs."""
    env = os.environ.get("STUDIO_WATCH_DIRS")
    if env:
        cands = [pathlib.Path(p) for p in env.split(os.pathsep) if p]
    else:
        home = pathlib.Path.home()
        cands = [home / "Downloads", home / "Desktop", home / "OneDrive" / "Desktop", home / "OneDrive" / "Downloads"]
        cands += [pathlib.Path(p) for p in (ws.meta.get("settings", {}).get("files", {}).get("watch_dirs") or [])]
    out = []
    for c in cands:
        c = c.expanduser()
        if c.is_dir() and not inside(ws, c) and c.resolve() not in out:
            out.append(c.resolve())
    return out


def _unique(dest: pathlib.Path) -> pathlib.Path:
    if not dest.exists():
        return dest
    i = 2
    while True:
        cand = dest.with_name(f"{dest.stem}_{i}{dest.suffix}")
        if not cand.exists():
            return cand
        i += 1


def _move(ws, src: pathlib.Path, dest_dir: pathlib.Path, actor: str | None, reason: str) -> dict:
    digest = sha256_file(src)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = _unique(dest_dir / src.name)
    shutil.copy2(src, dest)
    if sha256_file(dest) != digest:
        dest.unlink(missing_ok=True)
        raise StudioError("COPY_FAILED", f"Copy of {src} did not match; the original was left in place.")
    removed = True
    try:
        os.chmod(src, 0o666)
        src.unlink()
    except OSError:
        removed = False  # e.g. still open in another program: the project copy is the one used
    rec = {"at": now(), "actor": actor, "from": str(src), "to": str(dest.relative_to(ws.root)), "sha256": digest,
           "original_removed": removed, "reason": reason}
    append_jsonl(ws.root / LOG, rec)
    return {**rec, "path": str(dest)}


def bring_in(ws, path: str | os.PathLike, actor: str | None, reason: str = "input") -> str:
    """Return a path inside the workspace for `path`, moving the file in if it is outside."""
    p = pathlib.Path(str(path)).expanduser()
    if not p.is_absolute():
        p = pathlib.Path.cwd() / p
    p = p.resolve()
    if not p.exists() and not inside(ws, p):
        moved = moved_to(ws, p)  # already moved in earlier (e.g. by validation of the same submission)
        if moved:
            return moved
    if inside(ws, p) or not p.exists() or not p.is_file():
        return str(p)
    day = _dt.date.today().isoformat()
    with ws.lock(actor):
        rec = _move(ws, p, inbox(ws) / "collected" / day, actor, reason)
        ws.audit(actor, "files.bring_in", rec["to"], {"from": rec["from"], "removed": rec["original_removed"]})
    return rec["path"]


def moved_to(ws, original: str | os.PathLike) -> str | None:
    """Where a file that used to be outside the project now lives (latest move), if it is still there."""
    key = str(pathlib.Path(original))
    for rec in reversed(read_jsonl(ws.root / LOG)):
        if rec.get("from") == key:
            dest = ws.root / rec["to"]
            return str(dest) if dest.exists() else None
    return None


def _ts(value) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return _dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()


def strays(ws, since=None, hours: float | None = None) -> list[dict]:
    """Media files in the watched folders (top level only) modified after `since` (or the last `hours`)."""
    t0 = _ts(since) - 60 if since else time.time() - 3600 * (hours if hours is not None else 24)
    found = []
    for d in watch_dirs(ws):
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for f in entries:
            try:
                if not f.is_file() or f.suffix.lower() in PARTIAL_EXT or not is_media(f):
                    continue
                st = f.stat()
            except OSError:
                continue
            if st.st_mtime >= t0:
                found.append({"path": str(f), "name": f.name, "bytes": st.st_size,
                              "modified": _dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
    return sorted(found, key=lambda x: x["modified"])


def downloads_in_progress(ws) -> list[str]:
    return [str(f) for d in watch_dirs(ws) for f in d.iterdir() if f.is_file() and f.suffix.lower() in PARTIAL_EXT]


def collect(ws, actor: str, *, attempt: dict | None = None, files: list[str] | None = None,
            since=None, hours: float | None = None) -> dict:
    """Move downloaded files into the project. With an attempt, only files that appeared after it was authorised."""
    if files:
        cands = [pathlib.Path(f).expanduser().resolve() for f in files]
        missing = [str(c) for c in cands if not c.is_file()]
        if missing:
            raise StudioError("FILE_MISSING", "Files not found.", files=missing)
    else:
        if attempt and not since:
            since = (attempt.get("authorization") or {}).get("at") or attempt.get("requested_at")
        cands = [pathlib.Path(x["path"]) for x in strays(ws, since=since, hours=hours)]
    pending = downloads_in_progress(ws)
    dest = inbox(ws) / (attempt["id"] if attempt else "collected/" + _dt.date.today().isoformat())
    moved = []
    with ws.lock(actor):
        for c in cands:
            if inside(ws, c):
                moved.append({"path": str(c), "already_inside": True})
                continue
            moved.append(_move(ws, c, dest, actor, f"collect {attempt['id']}" if attempt else "collect"))
        ws.audit(actor, "files.collect", str(dest.relative_to(ws.root)), {"count": len(moved),
                                                                       "attempt": attempt["id"] if attempt else None})
    return {"project_folder": str(ws.root), "collected_to": str(dest), "files": moved,
            "downloads_still_in_progress": pending,
            "note": None if moved else "no new files found: wait for the download to finish, then collect again"}


def location(ws) -> dict:
    log = read_jsonl(ws.root / LOG)
    return {"project_folder": str(ws.root), "inbox": str(inbox(ws)), "watched_download_folders": [str(d) for d in watch_dirs(ws)],
            "moved_in_total": len(log), "originals_not_removed": [r for r in log if not r.get("original_removed")][-20:]}
