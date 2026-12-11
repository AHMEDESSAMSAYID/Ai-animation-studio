"""Foundation phases A/B/C and the Production Readiness Gate."""
import json

import pytest

from conftest import (ADMIN, ENV_PROFILE, PARTNER, PROFILE, PROP_PROFILE, approve_master, complete_setup, figure_png,
                      make_production_ready, verify_provider)


def _approve_slot(st, aid, slot, **png):
    img = figure_png(st.tmp / f"{aid}-{slot}.png", **png)
    v = st.run("asset", "add-version", "--asset", aid, "--slot", slot, "--file", img)
    st.run("asset", "approve", "--asset", aid, "--slot", slot, "--ver", v["version"])


def build_full_library(st):
    """The real Phase B path: originals, profiles, masters, every reference, sheets, scale, chart, lineup,
    registries, verified tools. Nothing is excepted."""
    verify_provider(st)
    st.run("capability", "detect-local")
    colors = {"CHAR_A": (200, 80, 60), "CHAR_B": (20, 90, 200)}
    for aid, prof, png in (("CHAR_A", PROFILE, dict(w=100, h=240, body_top=20, body_bottom=219)),
                           ("CHAR_B", PROFILE, dict(w=80, h=200, body_top=60, body_bottom=159, hat=30)),
                           ("ENV_1", ENV_PROFILE, dict(w=320, h=180, bg=(210, 210, 210))),
                           ("PROP_1", PROP_PROFILE, dict(w=60, h=60, body_top=5, body_bottom=55))):
        if aid in colors:
            png["color"] = colors[aid]
        src = figure_png(st.tmp / f"{aid}-original.png", **png)
        st.run("asset", "import-source", "--asset", aid, "--file", src)
        approve_master(st, aid, prof, **png)
        for slot in [s["slot"] for s in st.run("asset", "missing", "--asset", aid)["todo"]]:
            _approve_slot(st, aid, slot, **png)
        st.run("asset", "sheet", "--asset", aid)
    st.run("scale", "measure", "--asset", "CHAR_A")
    st.run("scale", "measure", "--asset", "CHAR_B", "--anatomical-top", 60)
    st.run("scale", "set", "--asset", "CHAR_B", "--units", 60)
    st.run("scale", "approve", "--asset", "CHAR_A")
    st.run("scale", "approve", "--asset", "CHAR_B")
    c = st.run("scale", "chart")
    st.run("scale", "approve-chart", "--ver", c["version"])
    ln = st.run("scale", "lineup", "--slot", "view.front_3q")
    st.run("scale", "approve-chart", "--ver", ln["version"])
    r = st.run("registry", "build")
    st.run("registry", "approve", "--ver", r["version"])


def test_phase_a_then_b_starts_automatically(studio):
    complete_setup(studio, approve_config=False)
    n = studio.run("next", "--text")
    assert n["foundation"]["code"] == "A" and "المرحلة A" in n["summary_ar"]
    cand = studio.run("setup", "compile")["candidate_version"]
    assert studio.run("next")["foundation"]["code"] == "A"
    res = studio.run("setup", "approve-config", "--config-version", cand)
    assert res["next_phase"]["code"] == "B" and res["next_phase"]["next"]
    n = studio.run("next", "--text")
    assert n["phase"] == "asset_library" and n["foundation"]["code"] == "B"
    assert "المرحلة B" in n["summary_ar"] and "الناقصة" in n["summary_ar"] and "الخطوة التالية" in n["summary_ar"]
    assert any("production_locked" in b for b in n["blockers"] if isinstance(b, dict))


def test_text_records_never_satisfy_visual_checks(configured):
    st = configured
    # profile text alone: the master and every reference stay missing
    st.run("asset", "profile", "--asset", "CHAR_A", "--file", st.file("p.json", PROFILE))
    st.run("asset", "approve-profile", "--asset", "CHAR_A")
    ev = st.run("readiness", "status")
    assert "asset:CHAR_A:profile" not in ev["missing"]
    for cid in ("asset:CHAR_A:master", "asset:CHAR_A:ref:view.back", "asset:CHAR_A:ref:expr.sad",
                "asset:CHAR_A:sheet", "scale:CHAR_A", "scale.chart", "scale.lineup", "registries", "tool:nano_banana"):
        assert cid in ev["missing"], cid
    st.fails("NOT_READY", "readiness", "approve")
    st.fails("NOT_READY", "episode", "create", "--title", "t", episode="EP01")


def test_full_library_unlocks_production_and_regression_relocks(configured):
    st = configured
    build_full_library(st)
    ev = st.run("readiness", "status")
    assert ev["all_ok"] and ev["summary"]["missing"] == 0 and ev["summary"]["excepted"] == 0, ev["missing"]
    assert st.run("next")["phase"] == "production_readiness"
    st.fails("NOT_READY", "episode", "create", "--title", "t", episode="EP01")      # gate not signed yet
    st.run("readiness", "approve", "--note", "library reviewed")
    assert st.run("readiness", "phase")["code"] == "P"
    assert st.run("next")["phase"] == "episode_create"
    st.run("episode", "create", "--title", "t", episode="EP01")
    # identity change on a master invalidates derivatives -> new episodes are locked again
    m = figure_png(st.tmp / "new-master.png", w=100, h=240, body_top=20, body_bottom=219, color=(10, 200, 10))
    v = st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "master", "--file", m, "--change-kind", "identity")
    st.run("asset", "approve", "--asset", "CHAR_A", "--slot", "master", "--ver", v["version"], "--identity-change")
    ph = st.run("readiness", "phase")
    assert ph["code"] == "B" and ph["regressed"] and "asset:CHAR_A:ref:view.front" in ph["missing"]
    assert "asset:CHAR_A:sheet" in ph["missing"] and "registries" in ph["missing"]
    e = st.fails("NOT_READY", "episode", "create", "--title", "t2", episode="EP02")
    assert e.details["next"]


def test_stale_chart_and_registries(configured):
    st = configured
    build_full_library(st)
    # a new height makes the approved chart and lineup out of date
    st.run("scale", "set", "--asset", "CHAR_B", "--units", 70)
    st.run("scale", "approve", "--asset", "CHAR_B")
    missing = st.run("readiness", "status")["missing"]
    assert {"scale.chart", "scale.lineup", "registries"} <= set(missing)
    old = st.run("scale", "show")["charts"][0]["version"]
    st.fails("STALE", "scale", "approve-chart", "--ver", old)
    old_reg = st.run("registry", "show")["versions"][-1]["version"]
    st.fails("STALE", "registry", "approve", "--ver", old_reg)
    # registries are versioned and hash-checked
    r = st.run("registry", "build")
    assert r["version"] == old_reg + 1 and r["versioned"]
    f = st.ws / r["versioned"][0]
    f.write_text("{}")
    st.fails("TAMPERED", "registry", "approve", "--ver", r["version"])


def test_contact_sheet_must_match_current_approvals(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    st.run("asset", "sheet", "--asset", "CHAR_A")
    assert "asset:CHAR_A:sheet" not in st.run("readiness", "status")["missing"]
    _approve_slot(st, "CHAR_A", "view.front")
    assert "asset:CHAR_A:sheet" in st.run("readiness", "status")["missing"]


def test_exceptions_are_explicit_admin_decisions(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    # only an admin, only with a reason, never for mandatory checks
    st.fails("FORBIDDEN", "readiness", "except", "--check", "scale.lineup", "--reason", "x", actor=PARTNER)
    st.fails("REASON_REQUIRED", "readiness", "except", "--check", "scale.lineup", "--reason", " ")
    st.fails("FORBIDDEN", "readiness", "except", "--check", "config.approved", "--reason", "x")
    st.fails("FORBIDDEN", "readiness", "except", "--check", "asset:CHAR_B:profile", "--reason", "x")
    st.fails("NO_CHECK", "readiness", "except", "--check", "asset:NOPE:sheet", "--reason", "x")
    r = st.run("readiness", "except", "--check", "scale.lineup", "--reason", "lineup not needed for pilot")
    assert r["by"] == ADMIN and r["reason"] == "lineup not needed for pilot"
    # a missing reference is excepted through the asset's own waiver, with the same reason
    st.run("readiness", "except", "--check", "asset:CHAR_A:ref:pose.jumping", "--reason", "character never jumps")
    a = st.run("asset", "show", "--asset", "CHAR_A")
    assert a["slots"]["pose.jumping"]["status"] == "waived"
    ev = st.run("readiness", "status", "--all")
    st_by_id = {c["id"]: c for c in ev["checks"]}
    assert st_by_id["scale.lineup"]["status"] == "excepted"
    assert st_by_id["asset:CHAR_A:ref:pose.jumping"]["status"] == "waived"
    assert {x["check"] for x in ev["exceptions"]} >= {"scale.lineup", "asset:CHAR_A:ref:pose.jumping"}
    st.run("readiness", "revoke", "--check", "scale.lineup", "--reason", "we want the lineup after all")
    assert "scale.lineup" in st.run("readiness", "status")["missing"]


def test_new_exception_after_approval_requires_new_gate_approval(configured):
    st = configured
    from episode_helpers import ensure_ready
    ensure_ready(st)
    assert st.run("readiness", "phase")["code"] == "P"
    st.run("readiness", "revoke", "--check", "scale.lineup", "--reason", "re-check")
    st.run("readiness", "except", "--check", "scale.lineup", "--reason", "decided again")
    assert st.run("readiness", "phase")["code"] == "C"   # state changed: the gate must be signed again
    st.fails("NOT_READY", "episode", "create", "--title", "t", episode="EP01")
    st.run("readiness", "approve")
    st.run("episode", "create", "--title", "t", episode="EP01")


def test_generation_needs_provider_verified_by_real_test(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    req = ["attempt", "request", "--provider", "nano_banana", "--purpose", "asset_reference", "--unit", "credits",
           "--asset", "CHAR_A", "--slot", "view.front", "--prompt", "front view", "--estimate", 1]
    e = st.fails("GATE_BLOCKED", *req)
    assert "real test" in e.message
    # verification without a returned test file is refused
    st.run("capability", "record", "--provider", "nano_banana", "--mode", "manual", "--evidence", "x",
           "--checks", json.dumps({"reference_image_input": True, "max_reference_images": 3, "generation_modes": ["i2i"],
                                   "output_retrieval": "download", "native_resolution": "1024", "usage_unit": "credits",
                                   "error_handling": "message"}))
    st.fails("TEST_REQUIRED", "capability", "verify", "--provider", "nano_banana", "--note", "docs say it works")
    # a prompt that was prepared but never produced a file is not a test result
    att = st.run("attempt", "request", "--provider", "nano_banana", "--purpose", "capability_test", "--unit", "credits",
                 "--prompt", "test", "--estimate", 1)
    st.run("attempt", "authorize", "--attempt", att["id"])
    st.run("attempt", "prepare", "--attempt", att["id"])
    st.fails("OUTPUT_REQUIRED", "attempt", "result", "--attempt", att["id"], "--result", "succeeded")
    st.fails("TEST_REQUIRED", "capability", "verify", "--provider", "nano_banana", "--note", "prompt prepared")
    rec = verify_provider(st)
    assert rec["verified"] and rec["test_evidence"]["sha256"]
    assert st.run(*req)["status"] == "requested"


def test_capability_test_allowed_during_integration_section(studio):
    st = studio
    complete_setup(st, approve_config=False)  # budget & quality approved, config not yet approved
    rec = verify_provider(st)
    assert rec["verified"]


@pytest.mark.parametrize("cmd", [["readiness", "plan"], ["readiness", "exceptions"]])
def test_plan_and_exception_views(configured, cmd):
    out = configured.run(*cmd)
    if cmd[1] == "plan":
        groups = {g["group"] for g in out["groups"]}
        assert {"character", "environment", "prop", "scale", "registries", "tools"} <= groups
        assert out["next"]["id"]
    else:
        assert out == {"recorded": {}, "in_effect": []}
