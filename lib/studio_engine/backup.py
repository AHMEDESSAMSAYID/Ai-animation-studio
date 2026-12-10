"""Backup and recovery of production metadata (and optionally media)."""
from __future__ import annotations

import hashlib
import json
import pathlib
import zipfile

from .util import StudioError, now

EXCLUDE_DIRS = {"backups"}


def create(ws, actor: str, include_media: bool = False, label: str | None = None) -> dict:
    ws.require_role(actor, "producer")
    stamp = now().replace(":", "").replace("-", "")[:15]
    dest = ws.root / "backups" / f"backup-{stamp}{'-' + label if label else ''}.zip"
    files = {}
    with ws.lock(actor):
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(ws.root.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(ws.root)
                if rel.parts[0] in EXCLUDE_DIRS or rel.name == "write.lock":
                    continue
                if not include_media and "media" in rel.parts:
                    continue
                data = p.read_bytes()
                files[str(rel)] = hashlib.sha256(data).hexdigest()
                z.writestr(str(rel), data)
            z.writestr("BACKUP-MANIFEST.json", json.dumps({"created_at": now(), "created_by": actor,
                                                          "include_media": include_media, "files": files}, indent=1))
    ws.audit(actor, "backup.create", str(dest.name), {"files": len(files), "media": include_media})
    return {"backup": str(dest), "files": len(files), "include_media": include_media}


def verify(path: str) -> dict:
    p = pathlib.Path(path)
    if not p.exists():
        raise StudioError("NOT_FOUND", f"Backup not found: {p}")
    bad = []
    with zipfile.ZipFile(p) as z:
        if z.testzip() is not None:
            bad.append("zip CRC error")
        man = json.loads(z.read("BACKUP-MANIFEST.json"))
        for rel, h in man["files"].items():
            if hashlib.sha256(z.read(rel)).hexdigest() != h:
                bad.append(rel)
    return {"backup": str(p), "ok": not bad, "files": len(man["files"]), "problems": bad,
            "include_media": man["include_media"], "created_at": man["created_at"]}


def restore(path: str, target: str) -> dict:
    """Restore into an EMPTY directory (never over live data)."""
    v = verify(path)
    if not v["ok"]:
        raise StudioError("CORRUPT_BACKUP", "Backup failed verification; not restoring.", problems=v["problems"])
    t = pathlib.Path(target).resolve()
    if t.exists() and any(t.iterdir()):
        raise StudioError("TARGET_NOT_EMPTY", "Restore target must be an empty folder; live data is never overwritten.")
    t.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name == "BACKUP-MANIFEST.json":
                continue
            dest = (t / name).resolve()
            if t not in dest.parents:
                raise StudioError("UNSAFE_PATH", f"Refusing to extract {name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(name))
    (t / "backups").mkdir(exist_ok=True)
    return {"restored_to": str(t), "files": v["files"], "include_media": v["include_media"],
            "note": "Media not included in this backup must be restored from shared storage." if not v["include_media"] else ""}
