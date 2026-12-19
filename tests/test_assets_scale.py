import os
import json

from conftest import PROFILE, ENV_PROFILE, approve_master, figure_png
from studio_engine.media import inspect_image, write_png


def test_master_first_rule(configured):
    st = configured
    img = figure_png(st.tmp / "front.png")
    v = st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "view.front", "--file", img)
    assert v["status"] == "candidate"
    st.fails("MASTER_FIRST", "asset", "approve", "--asset", "CHAR_A", "--slot", "view.front", "--ver", 1)


def test_profile_required_before_profile_approval(configured):
    configured.fails("INCOMPLETE", "asset", "approve-profile", "--asset", "CHAR_A")


def test_source_reference_immutable_and_hashed(configured):
    st = configured
    src = figure_png(st.tmp / "orig.png")
    original = src.read_bytes()
    digest = inspect_image(src)["sha256"]
    r = st.run("asset", "import-source", "--asset", "CHAR_A", "--file", src)
    stored = st.ws / r["source"]["file"]
    assert r["source"]["sha256"] == digest
    assert not src.exists()  # one location: the outside original was moved into the project folder
    assert not os.access(stored, os.W_OK) or os.geteuid() == 0  # read-only (root ignores mode bits)
    src.write_bytes(original)
    assert st.run("asset", "import-source", "--asset", "CHAR_A", "--file", src)["duplicate"] is True
    os.chmod(stored, 0o644)
    stored.write_bytes(b"tampered")
    probs = st.run("asset", "verify", "--asset", "CHAR_A")["problems"]
    assert probs and probs[0]["problem"] == "source missing or modified"


def test_corrupt_and_missing_references(configured):
    st = configured
    good = figure_png(st.tmp / "good.png")
    bad = st.tmp / "bad.png"
    bad.write_bytes(good.read_bytes()[:-20])
    v = st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "master", "--file", bad)
    assert v["technical_qc"]["status"] == "fail" and v["status"] == "rejected"
    st.fails("INVALID_TRANSITION", "asset", "approve", "--asset", "CHAR_A", "--slot", "master", "--ver", 1)
    st.fails("FILE_MISSING", "asset", "add-version", "--asset", "CHAR_A", "--slot", "master", "--file", st.tmp / "nope.png")
    jpg = st.tmp / "x.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xe0garbage")
    v = st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "master", "--file", jpg)
    assert v["technical_qc"]["status"] == "fail"


def test_identity_lock(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    a = st.run("asset", "show", "--asset", "CHAR_A")
    assert a["identity"]["locked"] and a["identity"]["attributes"] == ["silhouette", "palette"]
    # identity fields cannot change silently
    st.fails("IDENTITY_LOCKED", "asset", "profile", "--asset", "CHAR_A",
             "--file", st.file("p.json", {"clothing": "different"}))
    # non-identity fields can
    st.run("asset", "profile", "--asset", "CHAR_A", "--file", st.file("p2.json", {"personality": "updated"}))
    # derivative approved under identity v1
    f = figure_png(st.tmp / "f.png")
    st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "view.front", "--file", f)
    st.run("asset", "approve", "--asset", "CHAR_A", "--slot", "view.front", "--ver", 1)
    # cosmetic master cleanup: allowed, identity unchanged, derivatives keep approval
    m2 = figure_png(st.tmp / "m2.png", color=(201, 80, 60))
    st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "master", "--file", m2, "--change-kind", "cosmetic")
    st.run("asset", "approve", "--asset", "CHAR_A", "--slot", "master", "--ver", 2)
    a = st.run("asset", "show", "--asset", "CHAR_A")
    assert a["identity"]["version"] == 1 and a["slots"]["view.front"]["status"] == "approved"
    # identity change requires explicit flag, then invalidates derivatives
    m3 = figure_png(st.tmp / "m3.png", color=(10, 200, 10))
    st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "master", "--file", m3, "--change-kind", "identity")
    st.fails("IDENTITY_LOCKED", "asset", "approve", "--asset", "CHAR_A", "--slot", "master", "--ver", 3)
    st.run("asset", "approve", "--asset", "CHAR_A", "--slot", "master", "--ver", 3, "--identity-change")
    a = st.run("asset", "show", "--asset", "CHAR_A")
    assert a["identity"]["version"] == 2
    assert a["slots"]["view.front"]["status"] == "needs_review"
    st.fails("STALE_IDENTITY", "asset", "approve", "--asset", "CHAR_A", "--slot", "view.front", "--ver", 1)
    # an approved version is immutable: cannot be rejected
    st.fails("INVALID_TRANSITION", "asset", "reject", "--asset", "CHAR_A", "--slot", "master", "--ver", 3, "--reason", "x")


def test_missing_lists_only_open_work_and_waiver(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    m = st.run("asset", "missing", "--asset", "CHAR_A")
    slots = {t["slot"] for t in m["todo"]}
    assert "master" not in slots and "pose.jumping" in slots
    st.run("asset", "waive-slot", "--asset", "CHAR_A", "--slot", "pose.jumping", "--reason", "character cannot jump")
    slots = {t["slot"] for t in st.run("asset", "missing", "--asset", "CHAR_A")["todo"]}
    assert "pose.jumping" not in slots
    st.fails("FORBIDDEN", "asset", "waive-slot", "--asset", "CHAR_A", "--slot", "master", "--reason", "x")


def test_upscaled_recorded_as_native(configured):
    st = configured
    img = figure_png(st.tmp / "u.png")
    v = st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "master", "--file", img, "--upscaled-from", "60x120")
    assert v["upscaled"] and v["native_resolution"] == {"width": 60, "height": 120}
    assert any("upscaled" in w for w in v["technical_qc"]["warnings"])


def test_scale_chart_programmatic(configured):
    st = configured
    # CHAR_A anchor: body 200px (20..219); CHAR_B: body 100px with a 30px hat extension
    approve_master(st, "CHAR_A", PROFILE, w=100, h=240, body_top=20, body_bottom=219)
    approve_master(st, "CHAR_B", PROFILE, w=80, h=200, body_top=60, body_bottom=159, hat=30, color=(20, 90, 200))
    a = st.run("scale", "measure", "--asset", "CHAR_A", "--eye-level", 60, "--chin", 70)
    assert a["measurement"]["anatomical_height_px"] == 200
    st.fails("ANCHOR_FIXED", "scale", "set", "--asset", "CHAR_A", "--units", 90)
    b = st.run("scale", "measure", "--asset", "CHAR_B", "--anatomical-top", 60)
    assert b["measurement"]["anatomical_height_px"] == 100 and b["measurement"]["silhouette_height_px"] == 130
    st.run("scale", "set", "--asset", "CHAR_B", "--units", 60)
    st.fails("INCOMPLETE", "scale", "chart")
    st.run("scale", "approve", "--asset", "CHAR_A")
    e = st.run("scale", "approve", "--asset", "CHAR_B")
    assert e["derived_units"] == {"anatomical": 60.0, "silhouette": 78.0}
    chart = st.run("scale", "chart")
    pl = {p["id"]: p for p in chart["placements"]}
    ppu = chart["px_per_unit"]
    # anatomical heights land exactly at units * px_per_unit
    assert abs(pl["CHAR_A"]["scale"] * 200 - 100 * ppu) < 1e-6
    assert abs(pl["CHAR_B"]["scale"] * 100 - 60 * ppu) < 1e-6
    # uniform scaling: aspect ratio of each placed image equals the source aspect ratio
    assert abs(pl["CHAR_A"]["width"] / pl["CHAR_A"]["height"] - 100 / 240) < 1e-9
    assert abs(pl["CHAR_B"]["width"] / pl["CHAR_B"]["height"] - 80 / 200) < 1e-9
    # common ground line: feet bottoms coincide
    foot_a = pl["CHAR_A"]["y"] + (219 + 1) * pl["CHAR_A"]["scale"]
    foot_b = pl["CHAR_B"]["y"] + (159 + 1) * pl["CHAR_B"]["scale"]
    assert abs(foot_a - foot_b) < 1e-6
    assert (st.ws / chart["svg"]).exists()
    reg = st.run("registry", "build")
    assert any("proportion-registry" in w for w in reg["written"])
    cb = json.loads((st.ws / [w for w in reg["written"] if "color-bible" in w][0]).read_text())
    sw = cb["assets"]["CHAR_A"]["sampled_swatches"]
    assert sw[0]["hex"] == "#C8503C" and sw[0]["share"] == 1.0 and "estimate" in sw[0]["note"]


def test_contact_sheet_from_approved_only(configured):
    st = configured
    approve_master(st, "CHAR_A", PROFILE)
    f = figure_png(st.tmp / "f.png")
    st.run("asset", "add-version", "--asset", "CHAR_A", "--slot", "view.front", "--file", f)
    sheet = st.run("asset", "sheet", "--asset", "CHAR_A")
    assert sheet["items"] == ["CHAR_A/master@v1"]  # candidate front view excluded


def test_png_decoder_matches_pillow(tmp_path):
    from studio_engine import media
    p = tmp_path / "t.png"
    write_png(p, 7, 5, lambda x, y: (x * 30, y * 40, (x + y) * 10, 255 if x != 3 else 0))
    try:
        from PIL import Image
    except ImportError:
        return
    im = Image.open(p).convert("RGBA")
    real = [tuple(x) for x in (im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())]
    import builtins, sys
    saved = sys.modules.pop("PIL", None)
    sys.modules["PIL"] = None  # force stdlib path
    try:
        w, h, px = media.load_rgba(p)
    finally:
        if saved is not None:
            sys.modules["PIL"] = saved
        else:
            del sys.modules["PIL"]
    assert (w, h) == (7, 5) and px == real


def test_environment_and_prop_slots(configured):
    st = configured
    env = st.run("asset", "show", "--asset", "ENV_1")
    assert {"master", "plan.floor", "camera.reverse", "scale.anchor", "lighting.default"} <= set(env["slots"])
    prop = st.run("asset", "show", "--asset", "PROP_1")
    assert {"master", "view.front", "view.side", "view.back"} <= set(prop["slots"])
    approve_master(st, "ENV_1", ENV_PROFILE, w=320, h=180, bg=(200, 200, 200))
    assert st.run("asset", "show", "--asset", "ENV_1")["identity"]["locked"]
