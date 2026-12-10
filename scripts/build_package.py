#!/usr/bin/env python3
"""Build an installable zip of the plugin (dist/ma-ocean-animation-studio-<version>.zip)."""
import json
import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXCLUDE_DIRS = {".git", "__pycache__", ".pytest_cache", "dist", "tests"}


def main() -> None:
    version = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())["version"]
    out = ROOT / "dist" / f"ma-ocean-animation-studio-{version}.zip"
    out.parent.mkdir(exist_ok=True)
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(ROOT.rglob("*")):
            rel = p.relative_to(ROOT)
            if p.is_file() and not (set(rel.parts) & EXCLUDE_DIRS) and p.suffix not in {".pyc"}:
                z.write(p, f"ma-ocean-animation-studio/{rel.as_posix()}")
                n += 1
    print(json.dumps({"package": str(out), "files": n, "version": version}))


if __name__ == "__main__":
    main()
