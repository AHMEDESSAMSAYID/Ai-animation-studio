import json

from conftest import ADMIN, PARTNER, SETUP_ANSWERS, complete_setup


def test_first_run_detects_missing_configuration(studio):
    n = studio.run("next")
    assert n["phase"] == "series_create"
    studio.run("series", "create")
    n = studio.run("next")
    assert n["phase"] == "setup" and n["section"]["section"] == "identity"
    assert "series_title" in n["missing"]


def test_partial_setup_is_persisted_and_resumable(studio):
    studio.run("series", "create")
    studio.run("setup", "answer", "--section", "identity", "--field", "series_title", "--value", '"Test"')
    # simulate a brand-new process/session: nothing in memory, read from disk
    nx = studio.run("setup", "next")["current_section"]
    asked = [f["field"] for f in nx["ask_user"]]
    assert "series_title" not in asked
    assert "series_title" in nx["already_confirmed_do_not_ask"]
    assert "dialect" in asked


def test_confirmed_answer_cannot_be_silently_overwritten(studio):
    studio.run("series", "create")
    studio.run("setup", "answer", "--section", "identity", "--field", "genre", "--value", '"a"')
    studio.fails("ALREADY_CONFIRMED", "setup", "answer", "--section", "identity", "--field", "genre", "--value", '"b"')
    r = studio.run("setup", "answer", "--section", "identity", "--field", "genre", "--value", '"b"', "--reason", "producer changed mind")
    assert r["status"] == "confirmed"
    hist = studio.run("setup", "answers", "--section", "identity")["genre"]["history"]
    assert hist[-1]["value"] == "a" and hist[-1]["change_reason"] == "producer changed mind"


def test_technical_defaults_are_proposed_not_confirmed(studio):
    studio.run("series", "create")
    ans = studio.run("setup", "answers", "--section", "quality")
    assert ans["retry_limit"]["value"] == 3 and ans["retry_limit"]["status"] == "proposed"
    nx = studio.run("setup", "next")
    q = [s for s in nx["sections"] if s["section"] == "quality"][0]
    assert q["ready_for_approval"] is False


def test_invalid_value_rejected_by_schema(studio):
    studio.run("series", "create")
    studio.fails("SCHEMA_INVALID", "setup", "answer", "--section", "identity", "--field", "episode_duration_seconds", "--value", "-5")


def test_section_approval_requires_confirmation_and_order(studio):
    studio.run("series", "create")
    studio.fails("PREREQUISITE", "setup", "approve-section", "--section", "audience_education")
    studio.fails("INCOMPLETE", "setup", "approve-section", "--section", "identity")


def test_ai_actor_cannot_confirm_or_approve(studio):
    studio.run("series", "create")
    studio.fails("HUMAN_REQUIRED", "setup", "answer", "--section", "identity", "--field", "genre", "--value", '"x"', actor="claude")
    r = studio.run("setup", "answer", "--section", "identity", "--field", "logline", "--value", '"proposal"',
                   "--status", "proposed", "--source", "ai", actor="ai:claude")
    assert r["status"] == "proposed"
    studio.fails("HUMAN_REQUIRED", "setup", "approve-section", "--section", "identity", actor="ai:claude")


def test_full_setup_generates_versioned_config_and_registers_assets(studio):
    complete_setup(studio)
    cfg = studio.run("setup", "show-config")
    assert cfg["version"] == 1 and cfg["status"] == "approved" and cfg["approved_by"] == ADMIN
    assert cfg["sections"]["quality"]["retry_limit"] == 3
    ids = {a["id"] for a in studio.run("asset", "list")}
    assert ids == {"CHAR_A", "CHAR_B", "ENV_1", "PROP_1"}
    n = studio.run("next")
    assert n["phase"] == "asset_library" and n["foundation"]["code"] == "B"


def test_config_is_reused_not_reasked(configured):
    n = configured.run("next")
    assert n["phase"] != "setup"
    assert configured.run("setup", "next")["all_sections_approved"] is True


def test_amendment_creates_new_version_and_reopens_dependants(configured):
    r = configured.run("setup", "reopen", "--section", "characters", "--reason", "add a character")
    assert "voices" in r["needs_reapproval"]
    assert configured.run("next")["phase"] == "setup"
    configured.run("setup", "approve-section", "--section", "characters")
    configured.run("setup", "reapprove", "--section", "voices")
    c = configured.run("setup", "compile")
    assert c["candidate_version"] == 2
    configured.run("setup", "approve-config", "--config-version", 2)
    assert configured.run("setup", "show-config", "--config-version", 1)["version"] == 1  # old version kept


def test_cross_check_rejects_unknown_approver(studio):
    complete_setup(studio, approve_config=False)
    studio.run("setup", "reopen", "--section", "quality", "--reason", "test")
    studio.run("setup", "answer", "--section", "quality", "--field", "approvers", "--value", json.dumps(["Nobody"]),
               "--reason", "test")
    studio.fails("CROSS_CHECK", "setup", "approve-section", "--section", "quality")


def test_config_tamper_detected(configured):
    import pathlib, os
    p = configured.ws / "series" / "TESTSERIES" / "config" / "series-config.v001.json"
    os.chmod(p, 0o644)
    d = json.loads(p.read_text())
    d["sections"]["quality"]["retry_limit"] = 99
    p.write_text(json.dumps(d))
    configured.fails("TAMPERED", "setup", "show-config")
