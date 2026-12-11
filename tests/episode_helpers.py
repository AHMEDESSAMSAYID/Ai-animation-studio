"""Builds a complete synthetic episode through the real workflow engine."""
import json
import shutil
import subprocess

import pytest

from conftest import ENV_PROFILE, PROFILE, PROP_PROFILE, approve_master, figure_png, make_production_ready

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg not installed")


def tone(path, seconds):
    subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    "-ac", "1", str(path)], check=True)
    return path


def clip(path, seconds, size="1920x1080", fps=24, audio=False):
    cmd = [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={size}:rate={fps}:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", "-shortest", "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)
    return path


def approve_all_masters(st):
    approve_master(st, "CHAR_A", PROFILE)
    approve_master(st, "CHAR_B", PROFILE, color=(10, 90, 200))
    approve_master(st, "ENV_1", ENV_PROFILE, w=320, h=180, bg=(210, 210, 210))
    approve_master(st, "PROP_1", PROP_PROFILE, w=60, h=60, body_top=5, body_bottom=55)


def ensure_ready(st):
    """Masters are mandatory for the readiness gate; everything else is excepted in these synthetic tests."""
    if st.run("readiness", "phase")["code"] == "P":
        return
    for aid in ("CHAR_A", "CHAR_B", "ENV_1", "PROP_1"):
        if not st.run("asset", "show", "--asset", aid)["slots"]["master"]["approved_version"]:
            approve_all_masters(st)
            break
    make_production_ready(st)


def card(sid, order, dur, line=None, **over):
    c = {"id": sid, "episode_id": "EP01", "scene_id": "SC01", "order": order, "duration_seconds": dur,
         "characters": [{"id": "CHAR_A", "ref": "CHAR_A/master@v1"}],
         "environment": {"id": "ENV_1", "ref": "ENV_1/master@v1"},
         "props": [{"id": "PROP_1", "ref": "PROP_1/master@v1"}],
         "camera": {"framing": "medium", "angle": "eye level", "movement": "static"},
         "screen_direction": "left to right", "eyeline": "toward camera right", "lighting": "soft day",
         "initial_state": "placeholder start", "action": "placeholder action", "final_state": "placeholder end",
         "dialogue": [{"line_id": line, "character_id": "CHAR_A", "text": "placeholder"}] if line else [],
         "audio_cues": [], "transition": {"in": "cut", "out": "cut"},
         "continuity": {"from_previous": "-", "to_next": "-"}}
    c.update(over)
    return c


def submit(st, stage, data, ep="EP01"):
    r = st.run("episode", "submit", "--stage", stage, "--file", st.file(f"{stage}.json", data), episode=ep)
    st.run("episode", "approve", "--stage", stage, "--ver", r["version"], episode=ep)
    return r


def to_shot_list(st, ep="EP01"):
    ensure_ready(st)
    st.run("episode", "create", "--title", "Placeholder Episode", episode=ep)
    submit(st, "brief", {"title": "t", "objective": "OBJ-1", "learning_outcome": "lo", "target_duration_seconds": 8,
                         "premise": "p", "characters": ["CHAR_A"], "environments": ["ENV_1"]}, ep)
    submit(st, "story", {"logline": "l", "synopsis": "s", "beats": [{"id": "B1", "description": "d"}],
                         "learning_outcome": "lo", "resolution": "r"}, ep)
    submit(st, "script", {"scenes": [{"id": "SC01", "environment_id": "ENV_1", "characters": ["CHAR_A"], "summary": "s",
                                      "lines": [{"id": "L1", "character_id": "CHAR_A", "text": "placeholder"}]}]}, ep)
    if FFMPEG:
        a = tone(st.tmp / "L1.wav", 1.5)
    else:
        a = st.tmp / "L1.wav"
        a.write_bytes(b"RIFF")
    submit(st, "scratch_voice", {"tracks": [{"line_id": "L1", "file": str(a), "duration_seconds": 1.5}],
                                 "total_dialogue_seconds": 1.5}, ep)
    submit(st, "scene_breakdown", {"scenes": [{"id": "SC01", "environment_id": "ENV_1", "characters": ["CHAR_A"],
                                               "props": ["PROP_1"], "time_of_day": "day", "estimated_seconds": 8,
                                               "beats": ["b"], "continuity_in": "-", "continuity_out": "-"}]}, ep)
    submit(st, "directing", {"scenes": [{"scene_id": "SC01", "approach": "a", "blocking": "b", "axis_of_action": "x",
                                         "screen_direction": "l-r", "lighting_mood": "soft"}]}, ep)


def shots_data():
    return {"shots": [card("SH010", 1, 4, line="L1"), card("SH020", 2, 4)]}


def to_keyframes(st, ep="EP01"):
    to_shot_list(st, ep)
    submit(st, "shot_list", shots_data(), ep)
    panels = []
    for s in ("SH010", "SH020"):
        panels.append({"shot_id": s, "file": str(figure_png(st.tmp / f"panel_{s}.png", w=160, h=90, bg=(250, 250, 250)))})
    submit(st, "storyboard", {"panels": panels}, ep)
    anim = clip(st.tmp / "animatic.mp4", 8, size="320x180")
    submit(st, "animatic", {"file": str(anim), "shot_timings": [{"shot_id": "SH010", "start": 0, "end": 4},
                                                                {"shot_id": "SH020", "start": 4, "end": 8}]}, ep)


def generate(st, purpose, shot, file, estimate=1.0, ep="EP01", actual=1.0):
    att = st.run("attempt", "request", "--provider", "mock", "--purpose", purpose, "--unit", "credits",
                 "--estimate", estimate, "--shot", shot, episode=ep)
    st.run("attempt", "authorize", "--attempt", att["id"], episode=ep)
    return st.run("attempt", "result", "--attempt", att["id"], "--result", "succeeded", "--output", file,
                  "--actual", actual, "--unit", "credits", episode=ep)
