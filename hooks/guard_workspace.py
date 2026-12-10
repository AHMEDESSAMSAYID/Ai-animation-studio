#!/usr/bin/env python3
"""PreToolUse guard: deny direct edits to studio workspace files.

Production state (JSON records, approved media, ledgers) must only change via
scripts/studio.py so that validation, locking, versioning and audit apply.
Fails open (exit 0, no decision) on any internal error so it never breaks
unrelated work.
"""
import json
import os
import pathlib
import re
import sys

MARKER = "studio-workspace.json"
DESTRUCTIVE = re.compile(r"(^|[\s;&|(])(rm|mv|cp|rsync|chmod|chown|truncate|tee|dd|unzip|sed\s+-i|perl\s+-i|python3?\s+-c)\b")
REDIRECT = re.compile(r"(?<![0-9&])>{1,2}\s*['\"]?([^\s'\";|&]+)")


def find_ws(p: pathlib.Path):
    for c in [p, *p.parents]:
        try:
            if (c / MARKER).exists():
                return c
        except OSError:
            return None
    return None


def known_workspaces():
    out = []
    for base in (os.environ.get("STUDIO_CONTEXT_DIR"), os.environ.get("CLAUDE_PLUGIN_DATA"),
                 str(pathlib.Path.home() / ".ma-ocean-studio")):
        if base:
            try:
                ws = json.loads((pathlib.Path(base) / "context.json").read_text(encoding="utf-8")).get("workspace")
                if ws:
                    out.append(str(pathlib.Path(ws).resolve()))
            except (OSError, ValueError):
                pass
    return out


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))
    sys.exit(0)


def main() -> None:
    data = json.load(sys.stdin)
    tool = data.get("tool_name", "")
    ti = data.get("tool_input", {}) or {}
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        fp = ti.get("file_path") or ti.get("notebook_path")
        if not fp:
            return
        p = pathlib.Path(fp).expanduser()
        if not p.is_absolute():
            p = pathlib.Path(data.get("cwd") or os.getcwd()) / p
        ws = find_ws(p.resolve().parent)
        if ws and "drafts" not in p.resolve().relative_to(ws).parts:
            deny(f"'{p}' is inside the studio workspace {ws}. Production data may only change through the studio "
                 "engine (scripts/studio.py) so validation, approvals and audit apply. Write drafts outside the "
                 "workspace (or under a 'drafts' folder) and submit them with the engine.")
    elif tool == "Bash":
        cmd = ti.get("command", "")
        if "studio.py" in cmd:
            return
        for ws in known_workspaces():
            redirects_into_ws = any(t.startswith(ws) for t in REDIRECT.findall(cmd))
            if redirects_into_ws or (ws in cmd and DESTRUCTIVE.search(cmd)):
                deny(f"This command would modify files in the studio workspace {ws} outside the studio engine. "
                     "Use scripts/studio.py commands instead (backups: 'backup create').")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # fail open
        sys.exit(0)
