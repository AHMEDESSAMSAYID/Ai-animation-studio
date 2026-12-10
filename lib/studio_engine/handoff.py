"""Post-production handoff: ordered edit manifest, subtitles and numbered media
folder for manual import into CapCut Desktop (no project automation assumed).
Optional FFmpeg rough-cut preview."""
from __future__ import annotations

import csv
import io
import pathlib
import shutil
import subprocess

from .shots import Shots
from .util import StudioError, atomic_write_json, atomic_write_text, now


def _ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_manifest(ep, actor: str, *, preview: bool = False) -> dict:
    ep.ws.require_role(actor, "producer")
    doc = ep.doc()
    if doc["stages"]["video"]["status"] != "approved":
        raise StudioError("PREREQUISITE", "All shot clips must be approved (video stage) before building the edit manifest.")
    shots = Shots(ep).list(active_only=True)
    voice = ep.stage_data("scratch_voice", doc) or {"tracks": []}
    tracks = {t["line_id"]: t for t in voice["tracks"]}
    cfg = ep.series.config(doc["config_version"])["sections"]
    out = ep.series.dir / "media" / "handoff" / ep.id / f"edit-{now()[:19].replace(':', '').replace('-', '')}"
    (out / "video").mkdir(parents=True, exist_ok=True)
    (out / "audio").mkdir(parents=True, exist_ok=True)
    clips, subs, t = [], [], 0.0
    for i, sh in enumerate(shots, 1):
        card = sh["card"]
        o = sh["outputs"]["video"]
        v = o["versions"][o["approved_version"] - 1]
        src = ep.ws.root / v["file"]
        name = f"{i:03d}_{card['scene_id']}_{sh['id']}_v{v['version']:02d}{src.suffix}"
        shutil.copy2(src, out / "video" / name)
        dur = card["duration_seconds"]
        clip_dur = (v["technical_qc"].get("measured") or {}).get("duration")
        clips.append({"order": i, "shot_id": sh["id"], "scene_id": card["scene_id"], "file": f"video/{name}",
                      "sha256": v["sha256"], "timeline_in": round(t, 3), "timeline_out": round(t + dur, 3),
                      "source_in": 0.0, "source_out": dur, "source_duration": clip_dur,
                      "trim_needed": bool(clip_dur and clip_dur > dur + 0.04),
                      "transition_in": card["transition"]["in"], "transition_out": card["transition"]["out"],
                      "audio_cues": card["audio_cues"],
                      "dialogue": [{"line_id": d["line_id"], "character_id": d.get("character_id"), "text": d["text"],
                                    "audio_file": None} for d in card["dialogue"]]})
        offset = t
        for d in clips[-1]["dialogue"]:
            tr = tracks.get(d["line_id"])
            if tr:
                src_a = ep.ws.root / tr["file"]
                if src_a.exists():
                    aname = f"{i:03d}_{d['line_id']}{src_a.suffix}"
                    shutil.copy2(src_a, out / "audio" / aname)
                    d["audio_file"] = f"audio/{aname}"
                    d["timeline_in"] = round(offset, 3)
                    subs.append((offset, min(offset + tr["duration_seconds"], t + dur), d["text"]))
                    offset += tr["duration_seconds"]
        t += dur
    manifest = {"episode": ep.id, "series": ep.series.id, "created_at": now(), "created_by": actor,
                "target": {"application": "CapCut Desktop", "automation": "none (manual import)",
                           "resolution": cfg["cinematography"]["resolution"], "frame_rate": cfg["cinematography"]["frame_rate"],
                           "aspect_ratio": cfg["cinematography"]["aspect_ratio"]},
                "total_duration": round(t, 3), "clips": clips,
                "subtitles": "subtitles.srt", "loudness_target_lufs": cfg["quality"].get("audio_loudness_lufs")}
    atomic_write_json(out / "edit-manifest.json", manifest)
    srt = "\n".join(f"{n}\n{_ts(a)} --> {_ts(b)}\n{txt}\n" for n, (a, b, txt) in enumerate(subs, 1))
    atomic_write_text(out / "subtitles.srt", srt)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["order", "shot_id", "scene_id", "file", "timeline_in", "timeline_out", "trim_to_seconds", "transition_in", "transition_out", "audio_cues"])
    for c in clips:
        w.writerow([c["order"], c["shot_id"], c["scene_id"], c["file"], c["timeline_in"], c["timeline_out"],
                    c["source_out"], c["transition_in"], c["transition_out"], " | ".join(c["audio_cues"])])
    atomic_write_text(out / "edit-list.csv", buf.getvalue())
    steps = ["# تعليمات الاستيراد إلى CapCut Desktop", "",
             f"1. أنشئ مشروعاً جديداً بدقة {cfg['cinematography']['resolution']} ومعدل {cfg['cinematography']['frame_rate']} إطاراً/ثانية.",
             "2. استورد مجلد video كاملاً وضع اللقطات على الخط الزمني بترتيب أرقامها (001، 002، ...).",
             "3. قصّ كل لقطة إلى المدة في عمود trim_to_seconds في edit-list.csv.",
             "4. استورد مجلد audio وضع كل ملف عند الوقت timeline_in المذكور في edit-manifest.json.",
             "5. استورد subtitles.srt للترجمة.",
             "6. طبّق الانتقالات المذكورة فقط، ثم صدّر مسودة وأعطها لـ Claude للفحص.",
             "", "لا يوجد ربط آلي مع CapCut؛ هذا تسليم يدوي موثق."]
    atomic_write_text(out / "README_ar.md", "\n".join(steps) + "\n")
    result = {"handoff_dir": str(out), "manifest": str((out / "edit-manifest.json").relative_to(ep.ws.root)),
              "clips": len(clips), "total_duration": round(t, 3)}
    if preview:
        result["preview"] = _preview(out, clips)
    ep.ws.audit(actor, "post.manifest", f"{ep.series.id}/{ep.id}", {"dir": str(out)})
    return result


def _preview(out: pathlib.Path, clips: list[dict]) -> dict:
    exe = shutil.which("ffmpeg")
    if not exe:
        return {"created": False, "reason": "ffmpeg unavailable"}
    lst = out / "concat.txt"
    lst.write_text("".join(f"file '{(out / c['file']).as_posix()}'\ninpoint 0\noutpoint {c['source_out']}\n" for c in clips))
    dest = out / "rough-preview.mp4"
    r = subprocess.run([exe, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-an", str(dest)], capture_output=True, text=True, timeout=1800)
    return {"created": r.returncode == 0, "file": str(dest) if r.returncode == 0 else None,
            "error": r.stderr[-400:] if r.returncode else None, "note": "rough technical preview only, not the edit"}
