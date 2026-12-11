import json
import os
import threading

from conftest import ADMIN, PARTNER, PROFILE, approve_master, figure_png, verify_provider


def _asset_request(st, slot="view.front", estimate=10, provider="mock", **kw):
    args = ["attempt", "request", "--provider", provider, "--purpose", "asset_reference", "--unit", "credits",
            "--asset", "CHAR_A", "--slot", slot, "--prompt", "front view of the approved master"]
    if estimate is not None:
        args += ["--estimate", estimate]
    for k, v in kw.items():
        args += [f"--{k.replace('_', '-')}", v]
    return st.run(*args)


def test_paid_generation_requires_approved_master(configured):
    e = configured.fails("GATE_BLOCKED", *["attempt", "request", "--provider", "mock", "--purpose", "asset_reference",
                                           "--unit", "credits", "--asset", "CHAR_A", "--slot", "view.front", "--prompt", "x",
                                           "--estimate", 1])
    assert "master" in e.message
    # blocked requests are still recorded
    assert configured.run("attempt", "list", "--status", "blocked")


def test_authorization_required_before_result(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    att = _asset_request(st)
    assert att["status"] == "requested"
    st.fails("NOT_AUTHORIZED", "attempt", "result", "--attempt", att["id"], "--result", "succeeded",
             "--output", figure_png(st.tmp / "o.png"))
    st.fails("NOT_AUTHORIZED", "attempt", "prepare", "--attempt", att["id"])
    # only named spend authorisers
    st.fails("FORBIDDEN", "attempt", "authorize", "--attempt", att["id"], actor=PARTNER)
    st.fails("HUMAN_REQUIRED", "attempt", "authorize", "--attempt", att["id"], actor="claude")
    st.run("attempt", "authorize", "--attempt", att["id"])
    pkg = st.run("attempt", "prepare", "--attempt", att["id"])
    assert pkg["mode"] == "mock"
    r = st.run("attempt", "result", "--attempt", att["id"], "--result", "succeeded", "--output", pkg["output_file"],
               "--actual", 10, "--unit", "credits")
    assert r["output"]["ref"] == "CHAR_A/view.front@v1"
    st.fails("NOT_AUTHORIZED", "attempt", "result", "--attempt", att["id"], "--result", "succeeded", "--output", pkg["output_file"])


def test_budget_rejection_and_units(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    e = st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "mock", "--purpose", "asset_reference", "--unit", "credits",
                 "--asset", "CHAR_A", "--slot", "view.front", "--prompt", "x", "--estimate", 150)
    assert "exceeds limit" in e.message
    # undeclared unit
    e = st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "nano_banana", "--purpose", "asset_reference",
                 "--unit", "seconds", "--asset", "CHAR_A", "--slot", "view.front", "--prompt", "x", "--estimate", 1)
    assert "not declared" in e.message
    # reservations count against the limit
    a1 = _asset_request(st, estimate=70)
    st.run("attempt", "authorize", "--attempt", a1["id"])
    st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "mock", "--purpose", "asset_reference", "--unit", "credits",
             "--asset", "CHAR_A", "--slot", "view.back", "--prompt", "x", "--estimate", 40)
    # unit mismatch at result time is refused
    st.fails("UNIT_MISMATCH", "attempt", "result", "--attempt", a1["id"], "--result", "failed", "--failure-reason", "x",
             "--actual", 5, "--unit", "seconds")


def test_unknown_cost_stays_unknown(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    att = _asset_request(st, estimate=None)
    assert att["status"] == "requested"
    st.fails("GATE_BLOCKED", "attempt", "authorize", "--attempt", att["id"])
    st.run("attempt", "authorize", "--attempt", att["id"], "--accept-unknown-cost")
    st.run("attempt", "result", "--attempt", att["id"], "--result", "failed", "--failure-reason", "provider error 500",
           "--failure-category", "provider_error")
    rep = st.run("cost", "report")
    g = rep["by_provider_unit"][0]
    assert g["actual_unknown"] == 1 and g["actual_total"] is None and g["actual_known"] == 0
    b = rep["budgets"][0]
    assert b["remaining_is_upper_bound"] is True and att["id"] in b["unknown_cost_attempts"]


def test_retry_needs_diagnosis_and_limit(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    first = _asset_request(st, estimate=1)
    st.run("attempt", "authorize", "--attempt", first["id"])
    st.run("attempt", "result", "--attempt", first["id"], "--result", "failed", "--failure-reason", "identity drift",
           "--failure-category", "identity_drift", "--actual", 1, "--unit", "credits")
    e = st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "mock", "--purpose", "asset_reference", "--unit", "credits",
                 "--asset", "CHAR_A", "--slot", "view.front", "--prompt", "x", "--estimate", 1)
    assert "diagnosis" in e.message
    for _ in range(2):
        a = _asset_request(st, estimate=1, diagnosis="drift from missing reference", change="add master as reference")
        st.run("attempt", "authorize", "--attempt", a["id"])
        st.run("attempt", "result", "--attempt", a["id"], "--result", "failed", "--failure-reason", "drift",
               "--actual", 1, "--unit", "credits")
    e = st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "mock", "--purpose", "asset_reference", "--unit", "credits",
                 "--asset", "CHAR_A", "--slot", "view.front", "--prompt", "x", "--estimate", 1, "--diagnosis", "d", "--change", "c")
    assert "limit 3" in e.message
    # escalation: approver overrides with a reason at authorisation
    blocked = e.details["attempt"]
    st.run("attempt", "authorize", "--attempt", blocked, "--override-retry-reason", "simplified prompt, approved escalation")
    assert "advice" in st.run("qc", "advice", "--category", "identity_drift")


def test_do_not_regenerate_approved_reference(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    e = st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "mock", "--purpose", "asset_reference", "--unit", "credits",
                 "--asset", "CHAR_A", "--slot", "master", "--prompt", "x", "--estimate", 1)
    assert "already has an approved version" in e.message


def test_provider_adapter_failure_and_manual_handoff(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    verify_provider(st)
    att = st.run("attempt", "request", "--provider", "nano_banana", "--purpose", "asset_reference", "--unit", "credits",
                 "--asset", "CHAR_A", "--slot", "view.front", "--prompt", "front view", "--estimate", 2,
                 "--refs", "CHAR_A/master@v1")
    st.run("attempt", "authorize", "--attempt", att["id"])
    pkg = st.run("attempt", "prepare", "--attempt", att["id"])
    assert pkg["mode"] == "manual" and len(pkg["references"]) == 1
    assert os.path.exists(os.path.join(pkg["handoff_dir"], "README_ar.md"))
    # the provider failed: a failure without a reason is refused, with a reason it is recorded
    st.fails("REASON_REQUIRED", "attempt", "result", "--attempt", att["id"], "--result", "failed")
    st.fails("OUTPUT_REQUIRED", "attempt", "result", "--attempt", att["id"], "--result", "succeeded")
    r = st.run("attempt", "result", "--attempt", att["id"], "--result", "failed", "--failure-reason", "timeout after 300s",
               "--failure-category", "timeout")
    assert r["status"] == "failed" and r["actual_usage"] is None


def test_connector_requires_verified_capability(configured):
    st = configured
    st.fails("TOOL_NAME_REQUIRED", "capability", "record", "--provider", "dreamina", "--mode", "connector",
             "--checks", "{}", "--evidence", "x")
    st.run("capability", "record", "--provider", "dreamina", "--mode", "connector", "--tool-name", "mcp__example__tool",
           "--checks", json.dumps({"usage_unit": "credits"}), "--evidence", "listed in this environment")
    e = st.fails("INCOMPLETE", "capability", "verify", "--provider", "dreamina", "--note", "tested")
    assert "durations_seconds" in e.details["missing"]
    st.fails("MODE_NOT_ALLOWED", "capability", "record", "--provider", "capcut_desktop", "--mode", "connector",
             "--tool-name", "x", "--checks", "{}", "--evidence", "x")


def test_mock_provider_refused_outside_test_mode(configured, monkeypatch):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    monkeypatch.setenv("STUDIO_TEST_MODE", "0")
    e = st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "mock", "--purpose", "asset_reference", "--unit", "credits",
                 "--asset", "CHAR_A", "--slot", "view.front", "--prompt", "x", "--estimate", 1)
    assert "test mode" in e.message
