"""Schema parity with the reference `jsonschema` library and plugin structure checks."""
import json
import pathlib
import re
import shutil
import subprocess

import pytest

from conftest import ROOT
from episode_helpers import card
from studio_engine import schema as mini

SCHEMAS = sorted((ROOT / "schemas").rglob("*.schema.json"))


def _registry():
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    from referencing.jsonschema import DRAFT202012
    res = []
    for p in SCHEMAS:
        rel = str(p.relative_to(ROOT / "schemas"))
        doc = json.loads(p.read_text())
        res.append((rel, referencing.Resource.from_contents(doc, default_specification=DRAFT202012)))
        res.append((p.name, referencing.Resource.from_contents(doc, default_specification=DRAFT202012)))
    return jsonschema, referencing.Registry().with_resources(res)


@pytest.mark.parametrize("path", SCHEMAS, ids=lambda p: p.name)
def test_schema_files_are_valid(path):
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator.check_schema(json.loads(path.read_text()))


CASES = [
    ("shot-card", card("SH010", 1, 4)),
    ("shot-card", dict(card("SH010", 1, 4), duration_seconds=0)),
    ("shot-card", dict(card("SH010", 1, 4), unexpected=1)),
    ("shot-card", dict(card("SH010", 1, 4), characters=[{"id": "A", "ref": "bad"}])),
    ("stages/brief", {"title": "t"}),
    ("stages/script", {"scenes": [{"id": "S1", "environment_id": "E", "characters": [], "summary": "s",
                                   "lines": [{"id": "L1", "character_id": None, "text": "x"}]}]}),
    ("stages/final_qc", {"final_file": "f", "gates": [{"gate": "g", "result": "maybe", "evidence": "e"}]}),
]


@pytest.mark.parametrize("name,doc", CASES)
def test_mini_validator_agrees_with_jsonschema(name, doc):
    jsonschema, registry = _registry()
    schema = json.loads((ROOT / "schemas" / f"{name}.schema.json").read_text())
    ref_valid = jsonschema.Draft202012Validator(schema, registry=registry).is_valid(doc)
    assert (not mini.validate(doc, name)) == ref_valid


def _frontmatter(p):
    m = re.match(r"^---\n(.*?)\n---\n", p.read_text(encoding="utf-8"), re.S)
    assert m, f"{p} lacks frontmatter"
    return dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line and not line.startswith(" "))


def test_manifest_and_marketplace():
    pj = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", pj["name"])
    assert pj["version"] and pj["description"] and pj["author"]["name"]
    mk = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    assert mk["owner"]["name"] and mk["plugins"][0]["name"] == pj["name"] and mk["plugins"][0]["source"] == "./"


def test_every_workflow_skill_exists_and_has_frontmatter():
    skills = {p.parent.name: _frontmatter(p) for p in (ROOT / "skills").glob("*/SKILL.md")}
    for name, fm in skills.items():
        assert fm.get("description", "").strip(), name
    wf = json.loads((ROOT / "config" / "workflow.json").read_text())
    for s in wf["stages"]:
        assert s["skill"] in skills, f"stage {s['id']} references missing skill {s['skill']}"
    for agent in (ROOT / "agents").glob("*.md"):
        fm = _frontmatter(agent)
        assert fm.get("name") and fm.get("description"), agent


def test_no_series_specific_content_in_plugin():
    """The framework must stay generic: no production series data baked into the plugin."""
    banned = re.compile(r"zaytoon|زيتون", re.I)
    hits = []
    for p in ROOT.rglob("*"):
        if p.is_file() and ".git" not in p.parts and p.suffix in {".md", ".json", ".py"} and p.name != "test_schemas_plugin.py":
            if banned.search(p.read_text(encoding="utf-8", errors="ignore")):
                hits.append(str(p.relative_to(ROOT)))
    assert not hits, hits


def test_hooks_file_valid():
    h = json.loads((ROOT / "hooks" / "hooks.json").read_text())
    assert "PreToolUse" in h["hooks"]


@pytest.mark.skipif(not shutil.which("claude"), reason="claude CLI not installed")
def test_claude_plugin_validate():
    r = subprocess.run(["claude", "plugin", "validate", str(ROOT)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def _hook(payload, env=None):
    import os, sys
    r = subprocess.run([sys.executable, str(ROOT / "hooks" / "guard_workspace.py")], input=json.dumps(payload),
                       capture_output=True, text=True, env=dict(os.environ, **(env or {})))
    return json.loads(r.stdout) if r.stdout.strip() else None


def test_guard_hook_blocks_direct_workspace_edits(studio):
    studio.run("series", "create")
    target = studio.ws / "series" / "TESTSERIES" / "series.json"
    out = _hook({"tool_name": "Write", "tool_input": {"file_path": str(target), "content": "{}"}})
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert _hook({"tool_name": "Write", "tool_input": {"file_path": str(studio.tmp / "draft.json")}}) is None
    assert _hook({"tool_name": "Write", "tool_input": {"file_path": str(studio.ws / "drafts" / "x.json")}}) is None
    env = {"STUDIO_CONTEXT_DIR": str(studio.tmp / "ctx")}
    studio.run("context", "set")
    out = _hook({"tool_name": "Bash", "tool_input": {"command": f"rm -rf {studio.ws}/series"}}, env)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert _hook({"tool_name": "Bash", "tool_input": {"command": f"python3 scripts/studio.py --workspace {studio.ws} next"}}, env) is None
    assert _hook({"tool_name": "Bash", "tool_input": {"command": f"ls {studio.ws}"}}, env) is None
    assert _hook({"tool_name": "Bash", "tool_input": {"command": f"ls {studio.ws} 2>&1 | head"}}, env) is None
    assert _hook({"tool_name": "Bash", "tool_input": {"command": f"cat {studio.ws}/x.json > /tmp/copy.json"}}, env) is None
    out = _hook({"tool_name": "Bash", "tool_input": {"command": f"echo '{{}}' > {studio.ws}/series/x.json"}}, env)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert _hook({"tool_name": "Bash", "tool_input": "garbage"}) is None  # fails open


def test_shot_card_template_is_schema_valid():
    doc = json.loads((ROOT / "templates" / "shot-card.example.json").read_text())
    assert mini.validate(doc, "shot-card") == []
