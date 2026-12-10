import json
import multiprocessing
import os
import socket
import subprocess
import sys
import time

from conftest import ADMIN, PARTNER, ROOT, complete_setup


def _worker(ws, ctx, n, q):
    os.environ["STUDIO_CONTEXT_DIR"] = ctx
    os.environ["STUDIO_LOCK_WAIT"] = "30"
    sys.path.insert(0, str(ROOT / "lib"))
    from studio_engine import cli
    from studio_engine.util import StudioError
    ok = 0
    for i in range(n):
        try:
            cli.run(["--workspace", ws, "--series", "TESTSERIES", "--actor", ADMIN, "setup", "answer",
                     "--section", "identity", "--field", "genre", "--value", json.dumps(f"g{os.getpid()}-{i}"),
                     "--status", "proposed", "--source", "ai"])
            ok += 1
        except StudioError as e:
            q.put(e.code)
    q.put(ok)


def test_concurrent_writers_serialised(studio):
    studio.run("series", "create")
    q = multiprocessing.Queue()
    ps = [multiprocessing.Process(target=_worker, args=(str(studio.ws), str(studio.tmp / "ctx"), 15, q)) for _ in range(4)]
    [p.start() for p in ps]
    [p.join(60) for p in ps]
    results = [q.get() for _ in range(4)]
    assert results == [15] * 4, results
    hist = studio.run("setup", "answers", "--section", "identity")["genre"]["history"]
    assert len(hist) == 59  # 60 writes, every previous value preserved: nothing lost
    from studio_engine.util import read_json
    doc = read_json(studio.ws / "series" / "TESTSERIES" / "setup" / "state.json")
    assert doc["rev"] >= 61


def test_lock_held_and_stale_lock(studio, monkeypatch):
    studio.run("series", "create")
    lock = studio.ws / ".studio" / "write.lock"
    # live lock held by another host -> LOCKED
    lock.write_text(json.dumps({"actor": PARTNER, "host": "other-host", "pid": 1, "at": time.time()}))
    e = studio.fails("LOCKED", "setup", "answer", "--section", "identity", "--field", "genre", "--value", '"x"')
    assert e.details["holder"]["actor"] == PARTNER
    # dead process on this host -> broken automatically and recorded
    lock.write_text(json.dumps({"actor": PARTNER, "host": socket.gethostname(), "pid": 999999, "at": time.time()}))
    studio.run("setup", "answer", "--section", "identity", "--field", "genre", "--value", '"x"')
    assert (studio.ws / ".studio" / "lock-breaks.jsonl").exists()


def test_out_of_band_edit_detected(studio):
    studio.run("series", "create")
    from studio_engine.series import Series
    from studio_engine.workspace import Workspace
    from studio_engine.util import read_json, atomic_write_json
    ws = Workspace.open(studio.ws)
    s = Series(ws, "TESTSERIES")
    stale = s.setup()                                 # reader A loads rev N
    studio.run("setup", "answer", "--section", "identity", "--field", "genre", "--value", '"x"')  # writer B saves N+1
    import pytest
    from studio_engine.util import StudioError
    with pytest.raises(StudioError) as e:
        with ws.lock(ADMIN):
            ws.save_doc(s.setup_path, stale)
    assert e.value.code == "CONFLICT"


def test_sync_conflict_copies_block(studio):
    studio.run("series", "create")
    (studio.ws / "series" / "TESTSERIES" / "series (conflicted copy 2026-01-01).json").write_text("{}")
    n = studio.run("next")
    assert any(isinstance(b, dict) and "sync_conflicts" in b for b in n["blockers"])


def test_non_member_and_roles(studio):
    studio.run("series", "create")
    studio.fails("UNKNOWN_MEMBER", "setup", "answer", "--section", "identity", "--field", "genre", "--value", '"x"', actor="Stranger")
    studio.run("workspace", "member-add", "--name", "Viewer", "--roles", "producer")
    studio.fails("FORBIDDEN", "setup", "approve-section", "--section", "identity", actor="Viewer")
    studio.fails("FORBIDDEN", "workspace", "member-add", "--name", "X", "--roles", "admin", actor="Viewer")


def test_backup_and_recovery(configured, tmp_path):
    st = configured
    b = st.run("backup", "create")
    v = st.run("backup", "verify", "--file", b["backup"])
    assert v["ok"] and v["files"] > 5
    target = tmp_path / "restored"
    st.fails("TARGET_NOT_EMPTY", "backup", "restore", "--file", b["backup"], "--to", st.ws)
    r = st.run("backup", "restore", "--file", b["backup"], "--to", target)
    from studio_engine import cli
    cfg = cli.run(["--workspace", str(target), "--series", "TESTSERIES", "--actor", ADMIN, "setup", "show-config"])
    assert cfg["version"] == 1
    # a corrupted backup is refused
    data = bytearray(open(b["backup"], "rb").read())
    data[len(data) // 2] ^= 0xFF
    bad = tmp_path / "bad.zip"
    bad.write_bytes(bytes(data))
    import pytest
    from studio_engine.util import StudioError
    with pytest.raises(Exception):
        cli.run(["backup", "restore", "--file", str(bad), "--to", str(tmp_path / "r2")])


def test_workspace_cannot_live_in_plugin(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_CONTEXT_DIR", str(tmp_path / "ctx"))
    from studio_engine import cli
    import pytest
    from studio_engine.util import StudioError
    with pytest.raises(StudioError) as e:
        cli.run(["--workspace", str(ROOT / "workspace-test"), "--actor", ADMIN, "workspace", "init", "--name", "x"])
    assert e.value.code == "WORKSPACE_IN_PLUGIN"


def test_cli_subprocess_clean_install(tmp_path):
    """Run the real entry point as a fresh process with only the standard library on the path."""
    env = dict(os.environ, STUDIO_CONTEXT_DIR=str(tmp_path / "ctx"), PYTHONNOUSERSITE="1")
    ws = tmp_path / "ws"
    out = subprocess.run([sys.executable, "-S", str(ROOT / "scripts" / "studio.py"), "--workspace", str(ws), "--actor", ADMIN,
                          "workspace", "init", "--name", "Clean"], capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stdout + out.stderr
    assert json.loads(out.stdout)["ok"] is True
    out = subprocess.run([sys.executable, "-S", str(ROOT / "scripts" / "studio.py"), "next"], capture_output=True, text=True, env=env)
    assert json.loads(out.stdout)["result"]["phase"] == "series_create"
    out = subprocess.run([sys.executable, "-S", str(ROOT / "scripts" / "studio.py"), "--series", "bad id!", "series", "create"],
                         capture_output=True, text=True, env=env)
    assert out.returncode == 2 and json.loads(out.stdout)["error"]["code"] == "INVALID_ID"
