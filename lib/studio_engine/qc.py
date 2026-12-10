"""Quality control: gate catalogue, technical checks, defects and retry diagnosis."""
from __future__ import annotations

import pathlib

from .media import loudness, probe, tools
from .util import StudioError, append_jsonl, load_plugin_json, now, read_jsonl


def gates() -> list[dict]:
    return load_plugin_json("config/qc-gates.json")["gates"]


def final_gate_ids() -> list[str]:
    return [g["id"] for g in gates() if g.get("final")]


def check_video_spec(path: str | pathlib.Path, cfg_sections: dict, expected_duration: float | None) -> dict:
    """Technical check of a finished video against the series cinematography/quality spec."""
    errors, warnings = [], []
    if not tools()["ffprobe"]["available"]:
        return {"status": "unverified", "errors": ["ffprobe unavailable: export cannot be verified"], "warnings": []}
    pr = probe(path)
    if pr["integrity"] != "pass" or "video" not in pr:
        return {"status": "fail", "errors": ["unreadable file or no video stream"], "warnings": [], "probe": pr}
    w, h = (int(x) for x in cfg_sections["cinematography"]["resolution"].split("x"))
    if (pr["video"]["width"], pr["video"]["height"]) != (w, h):
        errors.append(f"resolution {pr['video']['width']}x{pr['video']['height']} != {w}x{h}")
    fps = cfg_sections["cinematography"]["frame_rate"]
    if pr["video"]["fps"] and abs(pr["video"]["fps"] - fps) > 0.01:
        errors.append(f"frame rate {pr['video']['fps']} != {fps}")
    tol = cfg_sections["quality"].get("duration_tolerance_seconds", 0.5)
    if expected_duration and abs(pr["duration"] - expected_duration) > tol:
        errors.append(f"duration {pr['duration']:.2f}s vs expected {expected_duration:.2f}s")
    target_dur = cfg_sections["identity"]["episode_duration_seconds"]
    if abs(pr["duration"] - target_dur) > 0.3 * target_dur:
        warnings.append(f"duration {pr['duration']:.1f}s differs >30% from series target {target_dur}s")
    if "audio" not in pr:
        warnings.append("no audio stream")
    else:
        ld = loudness(path)
        if ld:
            tgt = cfg_sections["quality"].get("audio_loudness_lufs", -16)
            if abs(ld["integrated_lufs"] - tgt) > 2:
                warnings.append(f"loudness {ld['integrated_lufs']} LUFS vs target {tgt}")
            tp = cfg_sections["quality"].get("true_peak_dbtp", -1)
            if ld["true_peak_dbtp"] is not None and ld["true_peak_dbtp"] > tp + 0.5:
                errors.append(f"peak {ld['true_peak_dbtp']} dBFS above limit {tp}")
            pr["loudness"] = ld
    return {"status": "fail" if errors else "pass", "errors": errors, "warnings": warnings, "probe": pr}


class Defects:
    """Append-only defect log; used for diagnosis before any retry."""

    def __init__(self, series):
        self.series = series
        self.path = series.dir / "ledger" / "defects.jsonl"

    def add(self, actor: str, target: str, gate: str, severity: str, evidence: str, suggested_fix: str | None = None) -> dict:
        if gate not in {g["id"] for g in gates()}:
            raise StudioError("UNKNOWN_GATE", f"Unknown QC gate '{gate}'", valid=[g["id"] for g in gates()])
        if severity not in ("blocking", "major", "minor"):
            raise StudioError("INVALID_VALUE", "severity must be blocking, major or minor")
        rec = {"at": now(), "by": actor, "target": target, "gate": gate, "severity": severity, "evidence": evidence,
               "suggested_fix": suggested_fix, "id": f"DEF-{len(read_jsonl(self.path)) + 1:05d}"}
        with self.series.ws.lock(actor):
            append_jsonl(self.path, rec)
        return rec

    def list(self, target: str | None = None) -> list[dict]:
        rows = read_jsonl(self.path)
        return [r for r in rows if target is None or r["target"].startswith(target)]


RETRY_ADVICE = {
    "identity_drift": "Add the approved master and a matching view as references; shorten the prompt; remove style adjectives that compete with the reference.",
    "motion_defect": "Reduce to one action beat; lower camera movement; split the shot.",
    "continuity_defect": "State initial/final state explicitly; use start-end frames if verified; check screen direction.",
    "content_policy": "Rephrase the action neutrally; do not retry the same prompt.",
    "invalid_output": "Check output retrieval and format; verify capability record.",
    "timeout": "Retry once unchanged only if the provider confirms no charge; otherwise escalate.",
    "provider_error": "Inspect the provider error text; do not retry blindly.",
    "quality_reject": "Name the failing QC gate and make one targeted change.",
}


def retry_advice(category: str | None) -> str:
    return RETRY_ADVICE.get(category or "", "Diagnose the defect against the QC gates and make one targeted change.")
