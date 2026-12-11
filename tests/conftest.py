"""Shared fixtures. Everything is synthetic: placeholder shapes, mock provider, no network, no credits."""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from studio_engine import cli  # noqa: E402
from studio_engine.media import write_png  # noqa: E402
from studio_engine.util import StudioError  # noqa: E402

ADMIN = "Producer A"
PARTNER = "Producer B"


class Studio:
    def __init__(self, ws: pathlib.Path, tmp: pathlib.Path):
        self.ws, self.tmp = ws, tmp
        self.series = "TESTSERIES"
        self.episode = None
        self.actor = ADMIN

    def run(self, *args, actor=None, episode=None):
        base = ["--workspace", str(self.ws), "--series", self.series, "--actor", actor or self.actor]
        ep = episode or self.episode
        if ep:
            base += ["--episode", ep]
        return cli.run(base + [str(a) for a in args])

    def fails(self, code, *args, **kw):
        with pytest.raises(StudioError) as e:
            self.run(*args, **kw)
        assert e.value.code == code, (e.value.code, e.value.message, e.value.details)
        return e.value

    def file(self, name, obj):
        p = self.tmp / name
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        return p


def figure_png(path, w=120, h=240, body_top=20, body_bottom=None, color=(200, 80, 60), hat=0, bg=None):
    """Synthetic placeholder 'character': a coloured column on a transparent (or flat) background.
    `hat` adds a silhouette extension of that many pixels above the anatomical top."""
    body_bottom = h - 10 if body_bottom is None else body_bottom
    def px(x, y):
        inside = w * 0.3 <= x <= w * 0.7 and body_top <= y <= body_bottom
        in_hat = hat and w * 0.4 <= x <= w * 0.6 and body_top - hat <= y < body_top
        if inside or in_hat:
            return (*color, 255)
        return (*(bg or (0, 0, 0)), 255 if bg else 0)
    write_png(path, w, h, px)
    return path


@pytest.fixture()
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_CONTEXT_DIR", str(tmp_path / "ctx"))
    monkeypatch.setenv("STUDIO_TEST_MODE", "1")
    monkeypatch.setenv("STUDIO_LOCK_WAIT", "1")
    ws = tmp_path / "workspace"
    cli.run(["--workspace", str(ws), "--actor", ADMIN, "workspace", "init", "--name", "Test Studio"])
    st = Studio(ws, tmp_path)
    st.run("workspace", "member-add", "--name", PARTNER, "--roles", "producer,approver,spender")
    return st


SETUP_ANSWERS = {
    "identity": {"series_title": "Test Series", "working_language": "ar", "dialect": "test-dialect", "genre": "educational",
                 "episode_duration_seconds": 20, "logline": "placeholder logline", "existing_materials": []},
    "audience_education": {"age_min": 4, "age_max": 7, "educational_objectives": ["OBJ-1 placeholder"],
                           "forbidden_topics": [], "lesson_delivery_style": "placeholder", "child_safety_rules": ["placeholder"],
                           "educational_reviewer": ADMIN},
    "visual_direction": {"design_status": "new", "art_style": "placeholder flat style", "reference_style_files": [],
                         "palette_direction": "placeholder", "rendering_conventions": "placeholder"},
    "characters": {"roster": [{"id": "CHAR_A", "name": "Placeholder A", "role": "lead"},
                              {"id": "CHAR_B", "name": "Placeholder B", "role": "support"}],
                   "anchor_character_id": "CHAR_A", "character_reference_files": []},
    "environments": {"recurring_environments": [{"id": "ENV_1", "name": "Placeholder Room"}], "environment_reference_files": [],
                     "default_time_of_day": "day"},
    "props": {"recurring_props": [{"id": "PROP_1", "name": "Placeholder Ball"}], "prop_reference_files": []},
    "voices": {"voice_profiles": [{"character_id": "CHAR_A", "description": "placeholder"},
                                  {"character_id": "CHAR_B", "description": "placeholder"}],
               "voice_rights_confirmed": True, "lip_sync_method": "none"},
    "cinematography": {"camera_style": "placeholder", "transition_rules": ["cut"]},
    "animation": {"motion_style": "placeholder", "exaggeration_limits": "placeholder"},
    "quality": {"approvers": [ADMIN, PARTNER], "acceptance_criteria": ["placeholder"]},
    "budget": {"usage_units": [{"provider": "mock", "unit": "credits"}, {"provider": "nano_banana", "unit": "credits"}],
               "monthly_limits": [{"unit": "credits", "limit": 100}], "episode_limits": [{"unit": "credits", "limit": 60}],
               "spend_authorizers": [ADMIN]},
    "integration": {"backup_policy": "placeholder"},
}

DERIVED = {("identity", "existing_materials"), ("visual_direction", "art_style"), ("visual_direction", "reference_style_files"),
           ("characters", "character_reference_files"), ("environments", "environment_reference_files"),
           ("props", "prop_reference_files")}


def complete_setup(st: Studio, *, approve_config=True):
    st.run("series", "create")
    from studio_engine.series import sections_def
    for sec in sections_def():
        sid = sec["id"]
        for f, v in SETUP_ANSWERS.get(sid, {}).items():
            status = "derived" if (sid, f) in DERIVED else "confirmed"
            st.run("setup", "answer", "--section", sid, "--field", f, "--value", json.dumps(v),
                   "--status", status, "--source", "test-fixture" if status == "derived" else "user")
        if sid == "integration":
            st.run("capability", "record", "--provider", "nano_banana", "--mode", "manual",
                   "--checks", json.dumps({"usage_unit": "credits"}), "--evidence", "test fixture")
            st.run("setup", "autodetect")
            st.run("setup", "answer", "--section", "integration", "--field", "providers", "--value",
                   json.dumps([{"provider": "mock", "mode": "manual"}, {"provider": "nano_banana", "mode": "manual"}]),
                   "--status", "derived", "--source", "test-fixture")
        pending = [k for k, a in st.run("setup", "answers", "--section", sid).items() if a["status"] == "proposed"]
        if pending:
            st.run("setup", "confirm", "--section", sid, "--fields", ",".join(pending))
        st.run("setup", "approve-section", "--section", sid)
    if approve_config:
        c = st.run("setup", "compile")
        st.run("setup", "approve-config", "--config-version", c["candidate_version"])


@pytest.fixture()
def configured(studio):
    complete_setup(studio)
    return studio


PROFILE = {"role": "placeholder", "age": "placeholder", "relationships": ["placeholder"], "personality": "placeholder",
           "facial_features": "placeholder", "body_proportions": "placeholder", "clothing": "placeholder",
           "accessories": ["placeholder"], "primary_colors": ["#C85038"], "secondary_colors": ["#FFFFFF"],
           "materials": ["placeholder"], "motion_characteristics": "placeholder",
           "immutable_identity_attributes": ["silhouette", "palette"]}
ENV_PROFILE = {"spatial_layout": "placeholder", "entrances_exits": ["door"], "landmarks": ["window"],
               "lighting_conditions": "placeholder", "scale_anchors": ["door = 120u"]}
PROP_PROFILE = {"dimensions": "10u", "materials": ["placeholder"], "colors": ["#00F"], "interaction_rules": "placeholder"}


def approve_master(st: Studio, aid: str, profile: dict, **png):
    st.run("asset", "profile", "--asset", aid, "--file", st.file(f"{aid}-profile.json", profile))
    st.run("asset", "approve-profile", "--asset", aid)
    img = figure_png(st.tmp / f"{aid}-master.png", **png)
    v = st.run("asset", "add-version", "--asset", aid, "--slot", "master", "--file", img)
    st.run("asset", "approve", "--asset", aid, "--slot", "master", "--ver", v["version"])
    return img


NANO_CHECKS = {"reference_image_input": True, "max_reference_images": 3, "generation_modes": ["image_to_image"],
               "output_retrieval": "download", "native_resolution": "1024x1024", "usage_unit": "credits",
               "error_handling": "error message shown"}


def verify_provider(st: Studio, provider="nano_banana", mode="manual"):
    """A real (here synthetic) authorised capability test, then verification with its evidence."""
    st.run("capability", "record", "--provider", provider, "--mode", mode, "--checks", json.dumps(NANO_CHECKS),
           "--evidence", "test fixture", *(["--tool-name", "mcp__example__generate"] if mode == "connector" else []))
    att = st.run("attempt", "request", "--provider", provider, "--purpose", "capability_test", "--unit", "credits",
                 "--prompt", "small test image", "--estimate", 1)
    st.run("attempt", "authorize", "--attempt", att["id"])
    out = figure_png(st.tmp / f"captest-{att['id']}.png")
    st.run("attempt", "result", "--attempt", att["id"], "--result", "succeeded", "--output", out, "--actual", 1)
    return st.run("capability", "verify", "--provider", provider, "--note", "test image returned and inspected")


def make_production_ready(st: Studio, reason="test fixture: synthetic library"):
    """Record admin exceptions for every exceptable open readiness check, then approve the gate."""
    ev = st.run("readiness", "status")
    for c in ev["checks"]:
        if c["status"] == "missing":
            st.run("readiness", "except", "--check", c["id"], "--reason", reason)
    return st.run("readiness", "approve", "--note", "test")
