import json

from conftest import PARTNER, figure_png
from episode_helpers import (approve_all_masters, card, clip, ensure_ready, generate, needs_ffmpeg, shots_data,
                             submit, to_keyframes, to_shot_list)


def test_episode_requires_approved_config(studio):
    studio.run("series", "create")
    studio.fails("PREREQUISITE", "episode", "create", "--title", "x", episode="EP01")


def test_invalid_transitions_and_approval_rules(configured):
    st = configured
    ensure_ready(st)
    st.run("episode", "create", "--title", "t", episode="EP01")
    # cannot skip ahead
    st.fails("INVALID_TRANSITION", "episode", "submit", "--stage", "story",
             "--file", st.file("s.json", {"logline": "l", "synopsis": "s", "beats": [{"id": "B1", "description": "d"}],
                                          "learning_outcome": "lo", "resolution": "r"}), episode="EP01")
    brief = {"title": "t", "objective": "o", "learning_outcome": "lo", "target_duration_seconds": 20, "premise": "p",
             "characters": ["CHAR_A"], "environments": ["ENV_1"]}
    # schema + cross validation
    st.fails("SCHEMA_INVALID", "episode", "submit", "--stage", "brief", "--file", st.file("b0.json", {"title": "t"}), episode="EP01")
    st.fails("VALIDATION_FAILED", "episode", "submit", "--stage", "brief",
             "--file", st.file("b1.json", dict(brief, characters=["NOPE"])), episode="EP01")
    r = st.run("episode", "submit", "--stage", "brief", "--file", st.file("b.json", brief), episode="EP01")
    # AI cannot approve; wrong version cannot be approved; silence is not approval
    st.fails("HUMAN_REQUIRED", "episode", "approve", "--stage", "brief", "--ver", r["version"], actor="claude", episode="EP01")
    st.fails("NOT_PENDING", "episode", "approve", "--stage", "brief", "--ver", 99, episode="EP01")
    assert st.run("episode", "status", episode="EP01")["stages"][0]["status"] == "submitted"
    # rejection then resubmission
    st.run("episode", "reject", "--stage", "brief", "--ver", 1, "--reason", "objective unclear", episode="EP01")
    r2 = st.run("episode", "submit", "--stage", "brief", "--file", st.file("b2.json", brief), episode="EP01")
    assert r2["version"] == 2
    st.run("episode", "approve", "--stage", "brief", "--ver", 2, episode="EP01")
    st.fails("INVALID_TRANSITION", "episode", "submit", "--stage", "brief", "--file", st.file("b3.json", brief), episode="EP01")


def test_episodes_locked_until_masters_approved(configured):
    st = configured
    e = st.fails("NOT_READY", "episode", "create", "--title", "t", episode="EP01")
    assert "asset:CHAR_A:master" in e.details["missing"]
    # masters can never be excepted
    st.fails("FORBIDDEN", "readiness", "except", "--check", "asset:CHAR_A:master", "--reason", "no time")


@needs_ffmpeg
def test_shot_card_validation(configured):
    st = configured
    approve_all_masters(st)
    to_shot_list(st)
    bad = {"shots": [card("SH010", 1, 30)]}  # exceeds max shot seconds
    e = st.fails("VALIDATION_FAILED", "episode", "submit", "--stage", "shot_list", "--file", st.file("sl.json", bad), episode="EP01")
    assert any("split" in x for x in e.details["errors"])
    bad = {"shots": [card("SH010", 1, 4, action_beats=["a", "b", "c"])]}
    st.fails("VALIDATION_FAILED", "episode", "submit", "--stage", "shot_list", "--file", st.file("sl2.json", bad), episode="EP01")
    bad = {"shots": [card("SH010", 1, 4, characters=[{"id": "CHAR_A", "ref": "CHAR_A/master@v7"}])]}
    st.fails("VALIDATION_FAILED", "episode", "submit", "--stage", "shot_list", "--file", st.file("sl3.json", bad), episode="EP01")
    bad = {"shots": [card("SH010", 1, 4, line="L99")]}
    st.fails("VALIDATION_FAILED", "episode", "submit", "--stage", "shot_list", "--file", st.file("sl4.json", bad), episode="EP01")


@needs_ffmpeg
def test_full_episode_to_export(configured):
    st = configured
    approve_all_masters(st)
    to_keyframes(st)
    # video before keyframe approval is refused (gate + engine)
    st.fails("KEYFRAME_FIRST", "attempt", "request", "--provider", "mock", "--purpose", "video", "--unit", "credits",
             "--estimate", 1, "--shot", "SH010", episode="EP01")
    e = st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "mock", "--purpose", "video", "--unit", "credits",
                 "--estimate", 1, "--shot", "SH010", "--prompt", "x", "--refs", "CHAR_A/master@v1", episode="EP01")
    assert any(c["check"] == "inputs_approved" and not c["ok"] for c in e.details["checks"])
    for s in ("SH010", "SH020"):
        p = st.run("shot", "prompt", "--shot", s, "--kind", "keyframe", episode="EP01")
        assert p["language"] == "en" and "Keyframe" in p["prompt"] and p["references"]
        kf = figure_png(st.tmp / f"kf_{s}.png", w=320, h=180, bg=(200, 220, 240))
        r = generate(st, "keyframe", s, kf)
        assert r["output"]["qc"] == "pass"
        st.run("shot", "assess", "--shot", s, "--kind", "keyframe", "--ver", 1, "--result", "pass",
               "--notes", "identity matches", actor="ai:claude", episode="EP01")
        st.run("shot", "approve", "--shot", s, "--kind", "keyframe", "--ver", 1, episode="EP01")
    r = st.run("episode", "submit", "--stage", "keyframes", episode="EP01")
    st.run("episode", "approve", "--stage", "keyframes", "--ver", r["version"], episode="EP01")
    for s in ("SH010", "SH020"):
        vp = st.run("shot", "prompt", "--shot", s, "--kind", "video", episode="EP01")
        assert vp["references"][0]["role"] == "start_frame"
        c = clip(st.tmp / f"{s}.mp4", 4.5, size="320x180")
        generate(st, "video", s, c)
        st.run("shot", "approve", "--shot", s, "--kind", "video", "--ver", 1, episode="EP01")
    r = st.run("episode", "submit", "--stage", "video", episode="EP01")
    st.run("episode", "approve", "--stage", "video", "--ver", r["version"], episode="EP01")
    # media handoff for CapCut
    m = st.run("post", "manifest", "--preview", episode="EP01")
    man = json.loads((st.ws / m["manifest"]).read_text())
    assert [c["shot_id"] for c in man["clips"]] == ["SH010", "SH020"]
    assert man["clips"][0]["trim_needed"] is True and man["target"]["automation"].startswith("none")
    assert man["clips"][0]["dialogue"][0]["audio_file"]
    assert m["preview"]["created"] is True
    draft = clip(st.tmp / "draft.mp4", 8, size="320x180")
    submit(st, "post", {"edit_manifest": str(st.ws / m["manifest"]), "audio_mix": str(st.tmp / "L1.wav"),
                        "draft_file": str(draft)})
    from studio_engine.qc import final_gate_ids
    gates = [{"gate": g, "result": "pass", "evidence": "checked"} for g in final_gate_ids()]
    final = clip(st.tmp / "final.mp4", 20, audio=True)
    e = st.fails("VALIDATION_FAILED", "episode", "submit", "--stage", "final_qc",
                 "--file", st.file("fq0.json", {"final_file": str(final), "gates": gates[:-1]}), episode="EP01")
    assert "not recorded" in e.details["errors"][0]
    submit(st, "final_qc", {"final_file": str(final), "gates": gates})
    wrong = clip(st.tmp / "wrong.mp4", 20, size="1280x720")
    st.fails("VALIDATION_FAILED", "episode", "submit", "--stage", "export",
             "--file", st.file("ex0.json", {"file": str(wrong), "delivery_targets": ["archive"]}), episode="EP01")
    submit(st, "export", {"file": str(final), "delivery_targets": ["archive"]})
    status = st.run("episode", "status", episode="EP01")
    assert status["status"] == "complete"
    rep = st.run("cost", "report", episode="EP01")
    g = rep["by_provider_unit"][0]
    assert g["unit"] == "credits" and g["actual_known"] == 4.0 and g["actual_total"] == 4.0


@needs_ffmpeg
def test_revision_invalidates_downstream_only(configured):
    st = configured
    approve_all_masters(st)
    to_keyframes(st)
    for s in ("SH010", "SH020"):
        generate(st, "keyframe", s, figure_png(st.tmp / f"k{s}.png", w=320, h=180, bg=(9, 9, 9)))
        st.run("shot", "approve", "--shot", s, "--kind", "keyframe", "--ver", 1, episode="EP01")
    r = st.run("episode", "revise", "--stage", "directing", "--reason", "new blocking", episode="EP01")
    assert r["stale_downstream"] == ["shot_list", "storyboard", "animatic"]
    stages = {s["stage"]: s["status"] for s in st.run("episode", "status", episode="EP01")["stages"]}
    assert stages["script"] == "approved" and stages["directing"] == "ready" and stages["shot_list"] == "stale"
    assert stages["keyframes"] == "locked"
    # shot work for unchanged shots survives a re-approved shot list
    submit(st, "directing", {"scenes": [{"scene_id": "SC01", "approach": "a2", "blocking": "b2", "axis_of_action": "x",
                                         "screen_direction": "l-r", "lighting_mood": "soft"}]})
    changed = shots_data()
    changed["shots"][1]["action"] = "a different action"
    r = st.run("episode", "submit", "--stage", "shot_list", "--file", st.file("sl.json", changed), episode="EP01")
    a = st.run("episode", "approve", "--stage", "shot_list", "--ver", r["version"], episode="EP01")
    assert a["effects"]["unchanged"] == ["SH010"] and a["effects"]["changed"] == ["SH020"]
    shots = {s["id"]: s for s in st.run("shot", "list", episode="EP01")}
    assert shots["SH010"]["keyframe"] == "approved" and shots["SH020"]["keyframe"] == "stale"


@needs_ffmpeg
def test_per_shot_revision_and_split(configured):
    st = configured
    approve_all_masters(st)
    to_keyframes(st)
    for s in ("SH010", "SH020"):
        generate(st, "keyframe", s, figure_png(st.tmp / f"k{s}.png", w=320, h=180, bg=(9, 9, 9)))
        st.run("shot", "approve", "--shot", s, "--kind", "keyframe", "--ver", 1, episode="EP01")
    r = st.run("episode", "submit", "--stage", "keyframes", episode="EP01")
    st.run("episode", "approve", "--stage", "keyframes", "--ver", r["version"], episode="EP01")
    rv = st.run("shot", "revise", "--shot", "SH020", "--kind", "keyframe", "--reason", "pose wrong", episode="EP01")
    assert "keyframes" in rv["stale_stages"]
    shots = {s["id"]: s for s in st.run("shot", "list", episode="EP01")}
    assert shots["SH010"]["keyframe"] == "approved" and shots["SH020"]["keyframe"] == "pending"
    # split SH020 into SH020A/B; SH010 keeps its approved keyframe
    new = [card("SH020A", 2, 2), card("SH020B", 3, 2)]
    res = st.run("shot", "split", "--shot", "SH020", "--file", st.file("split.json", new), "--reason", "too complex", episode="EP01")
    st.run("episode", "approve", "--stage", "shot_list", "--ver", res["version"], episode="EP01")
    shots = {s["id"]: s for s in st.run("shot", "list", episode="EP01")}
    assert shots["SH020"]["status"] == "split"
    assert shots["SH010"]["keyframe"] == "approved"
    assert shots["SH020A"]["keyframe"] == "pending"


def test_team_claims(configured):
    st = configured
    ensure_ready(st)
    st.run("episode", "create", "--title", "t", episode="EP01")
    st.run("episode", "claim", "--stage", "brief", episode="EP01")
    st.fails("CLAIMED", "episode", "claim", "--stage", "brief", actor=PARTNER, episode="EP01")
    brief = {"title": "t", "objective": "o", "learning_outcome": "lo", "target_duration_seconds": 20, "premise": "p",
             "characters": ["CHAR_A"], "environments": ["ENV_1"]}
    st.fails("CLAIMED", "episode", "submit", "--stage", "brief", "--file", st.file("b.json", brief), actor=PARTNER, episode="EP01")
    r = st.run("episode", "claim", "--stage", "brief", "--takeover", actor=PARTNER, episode="EP01")
    assert r["previous"] == "Producer A"
