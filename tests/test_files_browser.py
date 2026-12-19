"""One project location for every file, and browser-mode generation (Claude in Chrome) planning."""
import json

import pytest

from conftest import NANO_CHECKS, figure_png

BROWSER_CHECKS = {**NANO_CHECKS, "browser_tool": "claude-in-chrome", "start_url": "https://example.test/generate",
                  "signed_in": True, "reference_image_upload": True, "download_method": "download button"}


@pytest.fixture()
def downloads(tmp_path, monkeypatch):
    d = tmp_path / "Downloads"
    d.mkdir()
    monkeypatch.setenv("STUDIO_WATCH_DIRS", str(d))
    return d


def test_outside_file_is_moved_into_project(configured, tmp_path):
    st = configured
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    img = figure_png(desktop / "drawing.png")
    r = st.run("asset", "import-source", "--asset", "CHAR_A", "--file", img)
    assert not img.exists(), "no copy may stay on the Desktop"
    where = st.run("files", "where")
    assert where["project_folder"] == str(st.ws) and where["moved_in_total"] == 1
    log = [json.loads(x) for x in (st.ws / ".studio" / "files.jsonl").read_text().splitlines()]
    assert log[0]["from"] == str(img) and log[0]["original_removed"] and (st.ws / log[0]["to"]).exists()
    assert (st.ws / r["source"]["file"]).exists()


def test_file_already_inside_project_is_not_moved(configured):
    st = configured
    inside = figure_png(st.ws / "inbox" / "here.png")
    st.run("asset", "import-source", "--asset", "CHAR_A", "--file", inside)
    assert inside.exists() and not (st.ws / ".studio" / "files.jsonl").exists()


def _browser_attempt(st):
    st.run("capability", "record", "--provider", "nano_banana", "--mode", "browser", "--checks",
           json.dumps(BROWSER_CHECKS), "--evidence", "opened the site in Claude in Chrome")
    att = st.run("attempt", "request", "--provider", "nano_banana", "--purpose", "capability_test", "--unit", "credits",
                 "--prompt", "small test image", "--estimate", 1)
    st.run("attempt", "authorize", "--attempt", att["id"])
    return att


def test_browser_download_collected_into_project_then_recorded(configured, downloads):
    st = configured
    att = _browser_attempt(st)
    plan = st.run("attempt", "prepare", "--attempt", att["id"])
    assert plan["mode"] == "browser" and plan["browser_tool"] == "claude-in-chrome"
    assert plan["start_url"] == BROWSER_CHECKS["start_url"] and plan["project_folder"] == str(st.ws)
    assert any("files collect" in s for s in plan["steps"]) and any("password" in s for s in plan["steps"])
    # the browser saved the result in Downloads; a half-finished download must not be collected
    (downloads / "other.png.crdownload").write_bytes(b"partial")
    dl = figure_png(downloads / "generated.png")
    n = st.run("next")
    assert any(isinstance(b, dict) and b.get("files_outside_project") == [str(dl)] for b in n["blockers"])
    got = st.run("files", "collect", "--attempt", att["id"])
    assert len(got["files"]) == 1 and got["downloads_still_in_progress"]
    path = got["files"][0]["path"]
    assert not dl.exists() and path.startswith(str(st.ws / "inbox" / att["id"]))
    st.run("attempt", "result", "--attempt", att["id"], "--result", "succeeded", "--output", path, "--actual", 1)
    assert not any(isinstance(b, dict) and b.get("files_outside_project") for b in st.run("next")["blockers"])
    assert st.run("capability", "verify", "--provider", "nano_banana", "--note", "browser test ok")["verified"]


def test_result_given_from_downloads_is_moved_in(configured, downloads):
    st = configured
    att = _browser_attempt(st)
    dl = figure_png(downloads / "result.png")
    r = st.run("attempt", "result", "--attempt", att["id"], "--result", "succeeded", "--output", dl, "--actual", 1)
    assert not dl.exists() and r["status"] == "succeeded"


def test_browser_mode_needs_observed_details(configured):
    st = configured
    bad = {k: v for k, v in BROWSER_CHECKS.items() if k != "start_url"}
    st.fails("BROWSER_DETAILS_REQUIRED", "capability", "record", "--provider", "nano_banana", "--mode", "browser",
             "--checks", json.dumps(bad), "--evidence", "x")


def test_unverified_browser_provider_cannot_do_production(configured):
    st = configured
    st.run("capability", "record", "--provider", "nano_banana", "--mode", "browser", "--checks",
           json.dumps(BROWSER_CHECKS), "--evidence", "x")
    st.fails("GATE_BLOCKED", "attempt", "request", "--provider", "nano_banana", "--purpose", "asset_reference",
             "--unit", "credits", "--asset", "CHAR_A", "--slot", "master", "--prompt", "p", "--estimate", 1)
