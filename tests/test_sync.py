"""Turn-based Git sync between two computers, using a local bare repository as the 'GitHub' remote."""
import json
import subprocess

import pytest

from conftest import ADMIN, PARTNER, figure_png
from studio_engine import cli
from studio_engine.util import StudioError

pytestmark = pytest.mark.skipif(subprocess.run(["git", "--version"], capture_output=True).returncode != 0,
                                reason="git not installed")


def run(ws, actor, *args):
    return cli.run(["--workspace", str(ws), "--series", "TESTSERIES", "--actor", actor, *[str(a) for a in args]])


def fails(code, ws, actor, *args):
    with pytest.raises(StudioError) as e:
        run(ws, actor, *args)
    assert e.value.code == code, (e.value.code, e.value.message, e.value.details)
    return e.value


@pytest.fixture()
def pair(studio, tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    a = studio.ws
    r = run(a, ADMIN, "sync", "enable", "--remote", remote)
    assert r["enabled"] and r["pushed"] and r["turn_holder"] == ADMIN
    run(a, ADMIN, "series", "create")
    run(a, ADMIN, "sync", "finish", "--message", "series created")
    b = tmp_path / "computer-b" / "workspace"
    j = cli.run(["--actor", PARTNER, "sync", "join", "--remote", str(remote), "--to", str(b)])
    assert j["member"] and j["turn"]["holder"] is None
    return a, b, remote


def test_changes_need_the_turn_and_travel_between_computers(pair):
    a, b, _ = pair
    assert (b / "series" / "TESTSERIES" / "series.json").exists()
    fails("NOT_YOUR_TURN", b, PARTNER, "setup", "answer", "--section", "identity", "--field", "series_title",
          "--value", "X")
    run(b, PARTNER, "sync", "start")
    run(b, PARTNER, "setup", "answer", "--section", "identity", "--field", "series_title", "--value", "Shared Title")
    # A cannot take the turn nor edit while B holds it
    fails("TURN_TAKEN", a, ADMIN, "sync", "start")
    fails("NOT_YOUR_TURN", a, ADMIN, "setup", "answer", "--section", "identity", "--field", "logline", "--value", "x")
    run(b, PARTNER, "sync", "finish", "--message", "title")
    st = run(a, ADMIN, "sync", "status")
    assert st["holder"] is None and st["pulled_commits"] >= 1 and st["behind"] == 0
    run(a, ADMIN, "sync", "start")
    ans = run(a, ADMIN, "setup", "answers", "--section", "identity")
    assert ans["series_title"]["value"] == "Shared Title" and ans["series_title"]["status"] == "confirmed"


def test_reads_work_without_turn_and_next_step_reports_holder(pair):
    a, b, _ = pair
    run(a, ADMIN, "sync", "start")
    assert run(b, PARTNER, "setup", "next")  # reading is always allowed
    st = run(b, PARTNER, "sync", "status")      # refreshes B's copy (fast-forward only)
    assert st["holder"] == ADMIN and not st["you_hold_turn"] and st["pulled_commits"] >= 1
    n = cli.run(["--workspace", str(b), "--series", "TESTSERIES", "--actor", PARTNER, "next", "--text"])
    assert n["sync"]["turn_holder"] == ADMIN
    assert ADMIN in n["summary_ar"]


def test_simultaneous_start_only_one_wins(pair):
    a, b, _ = pair
    run(a, ADMIN, "sync", "start")          # A claims and pushes
    # B's local copy is stale (still shows nobody holding the turn); start must fetch and refuse
    fails("TURN_TAKEN", b, PARTNER, "sync", "start")


def test_forced_release_never_overwrites_unsent_work(pair):
    a, b, _ = pair
    run(b, PARTNER, "sync", "start")
    run(b, PARTNER, "setup", "answer", "--section", "identity", "--field", "logline", "--value", "unsent work")
    fails("REASON_REQUIRED", a, ADMIN, "sync", "release", "--reason", " ")
    fails("FORBIDDEN", b, PARTNER, "sync", "release", "--reason", "x")
    run(a, ADMIN, "sync", "release", "--reason", "B unreachable")
    run(a, ADMIN, "sync", "start")
    run(a, ADMIN, "setup", "answer", "--section", "identity", "--field", "genre", "--value", "educational")
    run(a, ADMIN, "sync", "finish")
    # B's work is committed locally but the upload is refused; nothing is merged or lost
    e = fails("PUSH_REJECTED", b, PARTNER, "sync", "finish")
    assert e
    log = subprocess.run(["git", "-C", str(b), "log", "--format=%s"], capture_output=True, text=True).stdout
    assert "PARTNER" not in log and "Producer B" in log
    e = fails("DIVERGED", b, PARTNER, "sync", "start")
    assert e.details["ahead"] >= 1 and e.details["behind"] >= 1


def test_local_files_never_shared_and_lfs_used_for_media(pair, tmp_path):
    a, b, remote = pair
    ign = (a / ".gitignore").read_text()
    assert "write.lock" in ign and "backups/" in ign
    run(a, ADMIN, "sync", "start")
    run(a, ADMIN, "backup", "create")
    run(a, ADMIN, "sync", "finish")
    tracked = subprocess.run(["git", "-C", str(a), "ls-files"], capture_output=True, text=True).stdout
    assert "backups/" not in tracked and ".studio/turn.json" in tracked
    meta = json.loads((a / "studio-workspace.json").read_text())
    if meta["settings"]["sync"]["lfs"]:
        assert "*.png filter=lfs" in (a / ".gitattributes").read_text()


def test_join_refuses_non_empty_folder_and_unsynced_status(pair, tmp_path, studio):
    a, b, remote = pair
    with pytest.raises(StudioError) as e:
        cli.run(["--actor", PARTNER, "sync", "join", "--remote", str(remote), "--to", str(b)])
    assert e.value.code == "NOT_EMPTY"
    plain = tmp_path / "plain"
    cli.run(["--workspace", str(plain), "--actor", ADMIN, "workspace", "init", "--name", "P"])
    assert cli.run(["--workspace", str(plain), "--actor", ADMIN, "sync", "status"])["mode"] == "folder"


def test_non_member_cannot_take_turn(pair):
    a, b, _ = pair
    fails("UNKNOWN_MEMBER", b, "Stranger", "sync", "start")


def test_media_files_reach_the_other_computer(pair, tmp_path):
    a, b, remote = pair
    run(a, ADMIN, "sync", "start")
    img = figure_png(a / "series" / "TESTSERIES" / "drafts" / "pose.png")
    original = img.read_bytes()
    run(a, ADMIN, "sync", "finish", "--message", "draft image")
    st = run(b, PARTNER, "sync", "status")
    assert st["pulled_commits"] >= 1
    assert (b / "series" / "TESTSERIES" / "drafts" / "pose.png").read_bytes() == original
    meta = json.loads((a / "studio-workspace.json").read_text())
    if meta["settings"]["sync"]["lfs"]:
        lfs = subprocess.run(["git", "-C", str(a), "lfs", "ls-files"], capture_output=True, text=True).stdout
        assert "pose.png" in lfs
