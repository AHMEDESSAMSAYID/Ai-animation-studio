"""Workspace layout, members, locking, audit log and optimistic revisions.

Production data lives in a workspace folder OUTSIDE the plugin source tree.
All mutations happen while holding the workspace write lock, and every
document carries a `rev` counter checked on write so out-of-band edits (for
example a sync-folder overwrite) are detected instead of silently lost.
"""
from __future__ import annotations

import contextlib
import json
import os
import pathlib
import re
import socket
import time
from typing import Any, Iterator

from . import ENGINE_FORMAT
from .util import (StudioError, append_jsonl, atomic_write_json, check_actor,
                   check_id, now, read_json)

MARKER = "studio-workspace.json"
LOCK_WAIT_SECONDS = float(os.environ.get("STUDIO_LOCK_WAIT", "15"))
LOCK_STALE_SECONDS = float(os.environ.get("STUDIO_LOCK_STALE", "600"))
ROLES = {"producer", "approver", "spender", "admin"}
CONFLICT_PATTERNS = [
    re.compile(r"conflicted copy", re.I),            # Dropbox
    re.compile(r"-[A-Z0-9-]+-\d+\.\w+$"),            # OneDrive  name-HOST-2.json  (heuristic)
    re.compile(r" \(\d+\)\.(json|jsonl)$"),          # Google Drive / generic duplicates
    re.compile(r"\.sync-conflict-", re.I),           # Syncthing
]


def find_workspace(start: str | os.PathLike) -> pathlib.Path | None:
    p = pathlib.Path(start).resolve()
    for c in [p, *p.parents]:
        if (c / MARKER).exists():
            return c
    return None


class Workspace:
    def __init__(self, root: str | os.PathLike):
        self.root = pathlib.Path(root).resolve()
        self.meta_path = self.root / MARKER
        self.lock_path = self.root / ".studio" / "write.lock"
        self._lock_depth = 0
        self.actor: str | None = None

    # ---------- lifecycle ----------
    @classmethod
    def init(cls, root: str | os.PathLike, name: str, admin: str) -> "Workspace":
        from .util import PLUGIN_ROOT
        admin = check_actor(admin)
        ws = cls(root)
        if ws.meta_path.exists():
            raise StudioError("ALREADY_EXISTS", f"Workspace already initialised at {ws.root}")
        try:
            ws.root.relative_to(PLUGIN_ROOT)
            raise StudioError("WORKSPACE_IN_PLUGIN", "The workspace must be outside the plugin source folder.")
        except ValueError:
            pass
        ws.root.mkdir(parents=True, exist_ok=True)
        meta = {"format": ENGINE_FORMAT, "name": name, "created_at": now(), "rev": 1,
                "members": {admin: {"roles": sorted(ROLES), "added_at": now()}},
                "settings": {"concurrency": "locked-single-writer", "lock_stale_seconds": LOCK_STALE_SECONDS}}
        atomic_write_json(ws.meta_path, meta)
        for d in ["series", "backups", ".studio"]:
            (ws.root / d).mkdir(exist_ok=True)
        (ws.root / ".gitignore").write_text("*\n", encoding="utf-8")
        ws.audit(admin, "workspace.init", str(ws.root), {"name": name})
        return ws

    @classmethod
    def open(cls, root: str | os.PathLike) -> "Workspace":
        ws = cls(root)
        if not ws.meta_path.exists():
            raise StudioError("NO_WORKSPACE", f"No studio workspace at {ws.root}. Run 'workspace init' first.")
        meta = ws.meta
        if meta.get("format") != ENGINE_FORMAT:
            raise StudioError("FORMAT_MISMATCH", f"Workspace format {meta.get('format')} != engine {ENGINE_FORMAT}")
        return ws

    @property
    def meta(self) -> dict:
        return read_json(self.meta_path)

    # ---------- members & roles ----------
    def require_role(self, actor: str | None, role: str) -> str:
        actor = check_actor(actor)
        m = self.meta["members"].get(actor)
        if not m:
            raise StudioError("UNKNOWN_MEMBER", f"'{actor}' is not a member of this workspace.")
        if role not in m["roles"] and "admin" not in m["roles"]:
            raise StudioError("FORBIDDEN", f"'{actor}' lacks the '{role}' role.", role=role)
        return actor

    def add_member(self, by: str, name: str, roles: list[str]) -> dict:
        self.require_role(by, "admin")
        check_actor(name)
        bad = set(roles) - ROLES
        if bad:
            raise StudioError("INVALID_ROLE", f"Unknown roles {sorted(bad)}; allowed {sorted(ROLES)}")
        with self.lock(by):
            meta = self.meta
            meta["members"][name] = {"roles": sorted(set(roles)), "added_at": now(), "added_by": by}
            self.save_doc(self.meta_path, meta)
            self.audit(by, "member.add", name, {"roles": roles})
        return meta["members"][name]

    # ---------- locking ----------
    @contextlib.contextmanager
    def lock(self, actor: str | None = None, _sync: bool = False) -> Iterator[None]:
        if self._lock_depth:
            self._lock_depth += 1
            try:
                yield
            finally:
                self._lock_depth -= 1
            return
        if not _sync:
            self._check_turn(actor)
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        info = {"actor": actor, "host": socket.gethostname(), "pid": os.getpid(), "at": time.time()}
        deadline = time.time() + LOCK_WAIT_SECONDS
        while True:
            try:
                fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                with os.fdopen(fd, "w") as f:
                    json.dump(info, f)
                break
            except FileExistsError:
                if self._break_if_stale():
                    continue
                if time.time() > deadline:
                    holder = self.lock_holder()
                    raise StudioError("LOCKED", "Workspace is being written by someone else; try again shortly.",
                                      holder=holder)
                time.sleep(0.1)
        self._lock_depth = 1
        try:
            yield
        finally:
            self._lock_depth = 0
            with contextlib.suppress(FileNotFoundError):
                os.unlink(self.lock_path)

    def _check_turn(self, actor: str | None) -> None:
        """In Git-sync mode only the member holding the turn may change anything (see sync.py)."""
        if (self.meta.get("settings", {}).get("sync") or {}).get("mode") != "git":
            return
        turn = read_json(self.root / ".studio" / "turn.json", default={"holder": None})
        if not actor or turn.get("holder") != actor:
            raise StudioError("NOT_YOUR_TURN",
                              f"Shared sync: '{actor}' must take the turn ('sync start') before changing anything "
                              f"(current holder: {turn.get('holder')}).", turn=turn)

    def lock_holder(self) -> dict | None:
        try:
            return json.loads(self.lock_path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def _break_if_stale(self) -> bool:
        h = self.lock_holder()
        if h is None:
            # unreadable lock: treat as stale only if old
            try:
                age = time.time() - self.lock_path.stat().st_mtime
            except FileNotFoundError:
                return True
            stale = age > LOCK_STALE_SECONDS
        else:
            age = time.time() - float(h.get("at", 0))
            same_host = h.get("host") == socket.gethostname()
            dead = same_host and not _pid_alive(int(h.get("pid", 0)))
            stale = dead or age > LOCK_STALE_SECONDS
        if stale:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(self.lock_path)
            append_jsonl(self.root / ".studio" / "lock-breaks.jsonl", {"at": now(), "broken": h})
        return stale

    def force_unlock(self, actor: str) -> dict | None:
        self.require_role(actor, "admin")
        h = self.lock_holder()
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.lock_path)
        self.audit(actor, "workspace.force_unlock", "lock", {"previous": h})
        return h

    # ---------- documents ----------
    def save_doc(self, path: str | os.PathLike, doc: dict, *, new: bool = False) -> dict:
        """Write `doc` if on-disk rev equals doc['rev']; bump rev. Must hold the lock."""
        if not self._lock_depth:
            raise StudioError("LOCK_REQUIRED", "Internal error: write without workspace lock.")
        p = pathlib.Path(path)
        if p.exists():
            if new:
                raise StudioError("ALREADY_EXISTS", f"{p.name} already exists")
            disk = read_json(p)
            if disk.get("rev") != doc.get("rev"):
                raise StudioError("CONFLICT", f"{p.name} changed since it was read (disk rev {disk.get('rev')}, "
                                              f"expected {doc.get('rev')}). Reload and retry.")
            doc["rev"] = int(doc.get("rev") or 0) + 1
        else:
            doc["rev"] = 1
        doc["updated_at"] = now()
        atomic_write_json(p, doc)
        return doc

    def audit(self, actor: str | None, action: str, target: str, details: dict | None = None) -> None:
        append_jsonl(self.root / ".studio" / "audit.jsonl",
                     {"at": now(), "actor": actor, "action": action, "target": target, "details": details or {}})

    def audit_log(self, limit: int = 50) -> list:
        from .util import read_jsonl
        return read_jsonl(self.root / ".studio" / "audit.jsonl")[-limit:]

    # ---------- series ----------
    def series_dir(self, series_id: str) -> pathlib.Path:
        return self.root / "series" / check_id(series_id, "series ID")

    def list_series(self) -> list[str]:
        d = self.root / "series"
        return sorted(p.name for p in d.iterdir() if (p / "series.json").exists()) if d.exists() else []

    def sync_conflicts(self) -> list[str]:
        hits = []
        for p in self.root.rglob("*"):
            if p.is_file() and any(r.search(p.name) for r in CONFLICT_PATTERNS) and "/media/" not in str(p):
                hits.append(str(p.relative_to(self.root)))
        return hits

    def check_storage(self) -> dict:
        """Read/write/rename/lock probe for the shared storage location."""
        probe = self.root / ".studio" / f"probe-{socket.gethostname()}-{os.getpid()}.tmp"
        result = {"path": str(self.root), "write": False, "read": False, "atomic_rename": False,
                  "exclusive_create": False, "free_bytes": None}
        try:
            probe.write_text("probe", encoding="utf-8")
            result["write"] = True
            result["read"] = probe.read_text(encoding="utf-8") == "probe"
            tgt = probe.with_suffix(".renamed")
            os.replace(probe, tgt)
            result["atomic_rename"] = tgt.exists()
            try:
                fd = os.open(tgt, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
            except FileExistsError:
                result["exclusive_create"] = True
            tgt.unlink()
            st = os.statvfs(self.root) if hasattr(os, "statvfs") else None
            if st:
                result["free_bytes"] = st.f_bavail * st.f_frsize
        except OSError as e:
            result["error"] = str(e)
        result["ok"] = all(result[k] for k in ("write", "read", "atomic_rename", "exclusive_create"))
        return result


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True
