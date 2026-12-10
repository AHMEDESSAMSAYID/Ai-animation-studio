"""Shared helpers: errors, IDs, time, atomic JSON IO, hashing."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import pathlib
import re
import tempfile
from typing import Any

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parents[2]
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
RESERVED_ACTORS = {"claude", "ai", "assistant", "system", "bot", "auto", "model"}


class StudioError(Exception):
    """A refused operation. `code` is stable and machine readable."""

    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self) -> dict:
        d = {"code": self.code, "message": self.message}
        if self.details:
            d["details"] = self.details
        return d


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def month_key(ts: str | None = None) -> str:
    return (ts or now())[:7]


def check_id(value: str | None, what: str = "ID") -> str:
    if value is None or not ID_RE.fullmatch(str(value)):
        raise StudioError("INVALID_ID", f"Invalid {what}: {value!r}. Use letters, digits, '_' or '-' (max 64).")
    return str(value)


def check_actor(actor: str | None, *, human: bool = True) -> str:
    if not actor or not str(actor).strip():
        raise StudioError("ACTOR_REQUIRED", "An explicit actor name is required for this operation.")
    actor = str(actor).strip()
    if human and actor.lower().split(":")[0] in RESERVED_ACTORS:
        raise StudioError("HUMAN_REQUIRED", f"'{actor}' is not a human actor; this operation needs a named person.")
    return actor


def read_json(path: os.PathLike | str, default: Any = ...) -> Any:
    p = pathlib.Path(path)
    if not p.exists():
        if default is ...:
            raise StudioError("NOT_FOUND", f"File not found: {p}")
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise StudioError("CORRUPT_JSON", f"Corrupt JSON in {p}: {e}") from e


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False)


def atomic_write_text(path: os.PathLike | str, text: str) -> None:
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".tmp-", suffix=p.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def atomic_write_json(path: os.PathLike | str, obj: Any) -> None:
    atomic_write_text(path, dumps(obj) + "\n")


def append_jsonl(path: os.PathLike | str, obj: Any) -> None:
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def read_jsonl(path: os.PathLike | str) -> list:
    p = pathlib.Path(path)
    if not p.exists():
        return []
    out = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise StudioError("CORRUPT_JSON", f"Corrupt line {i} in {p}: {e}") from e
    return out


def sha256_file(path: os.PathLike | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def load_plugin_json(rel: str) -> Any:
    return read_json(PLUGIN_ROOT / rel)


def make_readonly(path: os.PathLike | str) -> None:
    try:
        os.chmod(path, 0o444)
    except OSError:
        pass


def is_empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and len(v) == 0)
