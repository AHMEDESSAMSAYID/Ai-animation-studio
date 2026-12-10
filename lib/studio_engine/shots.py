"""Shot-level production: Shot Card validation, registration, per-shot outputs,
deterministic prompt generation and shot splitting."""
from __future__ import annotations

import copy
import pathlib
import shutil

from .assets import parse_ref
from .media import inspect_image, probe, tools
from .util import (StudioError, check_actor, make_readonly, now, read_json, sha256_json)

KINDS = ("keyframe", "video")


def card_hash(card: dict) -> str:
    """Content hash of a Shot Card. `order` is sequence metadata and is excluded so that
    inserting or splitting another shot never invalidates unrelated approved work."""
    return sha256_json({k: v for k, v in card.items() if k != "order"})


def validate_shot_list(ep, d: dict, doc: dict, cfg: dict, errs: list[str], warnings: list[str]) -> None:
    anim = cfg["animation"]
    script = ep.stage_data("script", doc)
    breakdown = ep.stage_data("scene_breakdown", doc)
    line_ids = {ln["id"] for sc in script["scenes"] for ln in sc["lines"]}
    scenes = {s["id"]: s for s in breakdown["scenes"]}
    seen, orders, total = set(), set(), 0.0
    for sh in d["shots"]:
        sid = sh["id"]
        if sid in seen:
            errs.append(f"duplicate shot id {sid}")
        seen.add(sid)
        if sh["order"] in orders:
            errs.append(f"{sid}: duplicate order {sh['order']}")
        orders.add(sh["order"])
        if sh.get("episode_id") not in (None, ep.id):
            errs.append(f"{sid}: episode_id {sh['episode_id']} != {ep.id}")
        if sh["scene_id"] not in scenes:
            errs.append(f"{sid}: unknown scene {sh['scene_id']}")
        total += sh["duration_seconds"]
        if sh["duration_seconds"] > anim["max_shot_seconds"]:
            errs.append(f"{sid}: {sh['duration_seconds']}s exceeds max {anim['max_shot_seconds']}s — split the shot")
        beats = sh.get("action_beats") or [sh["action"]]
        if len(beats) > anim["max_actions_per_shot"]:
            errs.append(f"{sid}: {len(beats)} action beats exceed max {anim['max_actions_per_shot']} — split the shot")
        if len(sh["characters"]) > anim.get("max_characters_per_shot", 99):
            warnings.append(f"{sid}: {len(sh['characters'])} characters exceeds recommended {anim['max_characters_per_shot']}")
        if len(sh["action"].split()) > 60:
            warnings.append(f"{sid}: action description is long ({len(sh['action'].split())} words); consider simplifying")
        for ln in sh["dialogue"]:
            if ln["line_id"] not in line_ids:
                errs.append(f"{sid}: dialogue line {ln['line_id']} not in script")
        refs = [(c["id"], c["ref"], "character") for c in sh["characters"]]
        refs += [(c["id"], r, "character") for c in sh["characters"] for r in c.get("extra_refs", [])]
        refs.append((sh["environment"]["id"], sh["environment"]["ref"], "environment"))
        refs += [(sh["environment"]["id"], r, "environment") for r in sh["environment"].get("extra_refs", [])]
        refs += [(p["id"], p["ref"], "prop") for p in sh["props"]]
        for aid, ref, atype in refs:
            try:
                raid, slot, v = parse_ref(ref)
            except StudioError as e:
                errs.append(f"{sid}: {e.message}")
                continue
            if raid != aid:
                errs.append(f"{sid}: reference {ref} does not belong to {aid}")
                continue
            a = ep._asset(aid, atype, errs)
            if not a:
                continue
            try:
                r = ep.assets.resolve_ref(ref)
            except StudioError as e:
                errs.append(f"{sid}: {e.message}")
                continue
            if r["version"]["status"] != "approved":
                errs.append(f"{sid}: {ref} is not the currently approved version")
            if r["version"].get("identity_version", a["identity"]["version"]) != a["identity"]["version"]:
                errs.append(f"{sid}: {ref} predates the current identity of {aid}")
    target = ep.stage_data("brief", doc)["target_duration_seconds"]
    if abs(total - target) > 0.15 * target:
        warnings.append(f"shot durations total {total:.1f}s vs brief target {target}s")


def register_shots(ep, data: dict, version: int, doc: dict) -> dict:
    """Create/refresh shot records after shot list approval. Unchanged shots keep their approvals."""
    shots = Shots(ep)
    effects = {"new": [], "changed": [], "unchanged": [], "removed": []}
    current_ids = set()
    pins: dict = {}
    for card in data["shots"]:
        current_ids.add(card["id"])
        h = card_hash(card)
        path = shots.path(card["id"])
        if path.exists():
            sh = read_json(path)
            if sh["card_hash"] == h and sh["status"] == "active":
                effects["unchanged"].append(card["id"])
                sh.update(shot_list_version=version, card=card)
            else:
                effects["changed"].append(card["id"])
                sh["history"].append({"at": now(), "card_hash": sh["card_hash"], "shot_list_version": sh["shot_list_version"]})
                sh.update(card=card, card_hash=h, shot_list_version=version, status="active")
                for k in KINDS:
                    _stale_output(sh["outputs"][k], "shot card changed")
            ep.ws.save_doc(path, sh)
        else:
            effects["new"].append(card["id"])
            ep.ws.save_doc(path, {"id": card["id"], "episode_id": ep.id, "status": "active", "card": card,
                                  "card_hash": h, "shot_list_version": version, "history": [],
                                  "outputs": {k: {"status": "pending", "versions": [], "approved_version": None}
                                              for k in KINDS}}, new=True)
        for c in card["characters"]:
            for ref in [c["ref"], *c.get("extra_refs", [])]:
                pins.setdefault(c["id"], set()).add(ref)
        for ref in [card["environment"]["ref"], *card["environment"].get("extra_refs", [])]:
            pins.setdefault(card["environment"]["id"], set()).add(ref)
        for p in card["props"]:
            pins.setdefault(p["id"], set()).add(p["ref"])
    split_parents = {c.get("split_from") for c in data["shots"] if c.get("split_from")}
    for sh in shots.list():
        if sh["id"] not in current_ids and sh["status"] == "active":
            sh["status"] = "split" if sh["id"] in split_parents else "removed"
            effects["removed"].append(sh["id"])
            ep.ws.save_doc(shots.path(sh["id"]), sh)
    doc["asset_pins"] = {aid: {"identity_version": ep.assets.get(aid)["identity"]["version"], "refs": sorted(refs)}
                         for aid, refs in pins.items()}
    if effects["changed"] or effects["removed"]:
        for st in ("keyframes", "video"):
            if doc["stages"][st]["status"] in ("approved", "submitted"):
                doc["stages"][st]["status"] = "stale"
    return effects


def _stale_output(o: dict, reason: str) -> None:
    for v in o["versions"]:
        if v["status"] in ("approved", "candidate"):
            v["status"] = "stale"
            v["stale_reason"] = reason
    if o["status"] != "pending" or o["versions"]:
        o["status"] = "stale"
    o["approved_version"] = None


class Shots:
    def __init__(self, ep):
        self.ep = ep
        self.ws = ep.ws
        self.dir = ep.dir / "shots"

    def path(self, shot_id: str) -> pathlib.Path:
        from .util import check_id
        return self.dir / f"{check_id(shot_id, 'shot ID')}.json"

    def get(self, shot_id: str) -> dict:
        p = self.path(shot_id)
        if not p.exists():
            raise StudioError("NO_SHOT", f"Shot '{shot_id}' is not registered in episode {self.ep.id}.")
        return read_json(p)

    def list(self, active_only: bool = False) -> list[dict]:
        out = [read_json(p) for p in sorted(self.dir.glob("*.json"))] if self.dir.exists() else []
        out = [s for s in out if s["status"] == "active"] if active_only else out
        return sorted(out, key=lambda s: s["card"]["order"])

    # ---------------- outputs ----------------
    def add_output(self, shot_id: str, kind: str, file: str, actor: str, *, attempt_id: str | None = None,
                   origin: str = "generated", mock: bool = False) -> dict:
        actor = check_actor(actor, human=False)
        if kind not in KINDS:
            raise StudioError("INVALID_KIND", f"kind must be one of {KINDS}")
        if origin == "generated" and not attempt_id:
            raise StudioError("ATTEMPT_REQUIRED", "Generated outputs must reference their generation attempt.")
        stage = "keyframes" if kind == "keyframe" else "video"
        doc = self.ep.doc()
        if doc["stages"][stage]["status"] == "locked":
            raise StudioError("PREREQUISITE", f"Stage '{stage}' is not open yet.")
        sh = self.get(shot_id)
        if sh["status"] != "active":
            raise StudioError("INVALID_TRANSITION", f"Shot {shot_id} is {sh['status']}.")
        if kind == "video" and sh["outputs"]["keyframe"]["status"] != "approved":
            raise StudioError("KEYFRAME_FIRST", "Approve this shot's keyframe before adding video.")
        src = pathlib.Path(file).expanduser().resolve()
        qc = self._technical_qc(kind, src, sh["card"])
        with self.ws.lock(actor):
            sh = self.get(shot_id)
            o = sh["outputs"][kind]
            v = len(o["versions"]) + 1
            dest = self.ep.series.dir / "media" / "episodes" / self.ep.id / "shots" / shot_id / kind / \
                f"{self.ep.id}_{shot_id}_{kind}_v{v:02d}{src.suffix.lower()}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            make_readonly(dest)
            rec = {"version": v, "file": str(dest.relative_to(self.ws.root)), "sha256": qc.pop("sha256"),
                   "origin": origin, "attempt_id": attempt_id, "mock": mock, "card_hash": sh["card_hash"],
                   "technical_qc": qc, "ai_assessments": [],
                   "status": "candidate" if qc["status"] != "fail" else "rejected",
                   "added_by": actor, "added_at": now()}
            if kind == "video":
                kf = sh["outputs"]["keyframe"]
                rec["keyframe_version"] = kf["approved_version"]
            o["versions"].append(rec)
            if rec["status"] == "candidate":
                o["status"] = "candidate" if o["status"] != "approved" else o["status"]
            self.ws.save_doc(self.path(shot_id), sh)
            self.ws.audit(actor, "shot.add_output", f"{self.ep.series.id}/{self.ep.id}/{shot_id}/{kind}@v{v}",
                          {"qc": qc["status"], "attempt": attempt_id})
        return rec

    def _technical_qc(self, kind: str, src: pathlib.Path, card: dict) -> dict:
        cfg = self.ep.series.config(self.ep.doc()["config_version"])["sections"]
        errors, warnings = [], []
        w, h = (int(x) for x in cfg["cinematography"]["resolution"].split("x"))
        if kind == "keyframe":
            info = inspect_image(src)
            errors += info["problems"]
            if info["integrity"] != "pass":
                errors.append("image integrity check failed")
            elif info["width"] and abs(info["width"] / info["height"] - w / h) > 0.02:
                warnings.append(f"aspect {info['width']}x{info['height']} differs from {w}x{h}")
            return {"status": "fail" if errors else "pass", "errors": errors, "warnings": warnings,
                    "measured": {k: info.get(k) for k in ("format", "width", "height", "color_space")},
                    "sha256": info["sha256"], "checked_at": now()}
        if not src.exists():
            raise StudioError("FILE_MISSING", f"File does not exist: {src}")
        from .util import sha256_file
        if not tools()["ffprobe"]["available"]:
            return {"status": "unverified", "errors": [], "warnings": ["ffprobe unavailable; clip not technically verified"],
                    "sha256": sha256_file(src), "checked_at": now()}
        pr = probe(src)
        if pr["integrity"] != "pass" or "video" not in pr:
            errors.append("unreadable video or no video stream")
        else:
            tol = cfg["quality"].get("duration_tolerance_seconds", 0.5)
            if pr["duration"] < card["duration_seconds"] - tol:
                errors.append(f"clip {pr['duration']:.2f}s shorter than shot {card['duration_seconds']}s")
            elif pr["duration"] > card["duration_seconds"] + tol:
                warnings.append(f"clip {pr['duration']:.2f}s longer than shot {card['duration_seconds']}s; trim in edit")
            vw, vh = pr["video"]["width"], pr["video"]["height"]
            if vw and vh and abs(vw / vh - w / h) > 0.02:
                warnings.append(f"clip aspect {vw}x{vh} differs from {w}x{h}")
        return {"status": "fail" if errors else "pass", "errors": errors, "warnings": warnings,
                "measured": {k: pr.get(k) for k in ("duration", "video", "audio")}, "sha256": pr.get("sha256") or sha256_file(src),
                "checked_at": now()}

    def assess(self, shot_id: str, kind: str, version: int, assessor: str, result: str, notes: str,
               gates: list[str] | None = None) -> dict:
        if result not in ("pass", "concern", "fail"):
            raise StudioError("INVALID_VALUE", "result must be pass, concern or fail")
        with self.ws.lock(assessor):
            sh = self.get(shot_id)
            rec = self._ver(sh, kind, version)
            e = {"by": assessor, "result": result, "notes": notes, "gates": gates or [], "at": now(),
                 "kind": "ai" if assessor.lower().split(":")[0] in ("ai", "claude") else "human"}
            rec["ai_assessments"].append(e)
            self.ws.save_doc(self.path(shot_id), sh)
        return e

    def approve_output(self, shot_id: str, kind: str, version: int, actor: str, *, accept_unverified: bool = False) -> dict:
        actor = self.ws.require_role(actor, "approver")
        with self.ws.lock(actor):
            sh = self.get(shot_id)
            o = sh["outputs"][kind]
            rec = self._ver(sh, kind, version)
            if rec["status"] != "candidate":
                raise StudioError("INVALID_TRANSITION", f"{shot_id} {kind} v{version} is '{rec['status']}'.")
            if rec["card_hash"] != sh["card_hash"]:
                raise StudioError("STALE", "This output was made for an older version of the Shot Card.")
            q = rec["technical_qc"]["status"]
            if q == "fail" or (q == "unverified" and not accept_unverified):
                raise StudioError("QC_FAILED", f"Technical QC is '{q}'.", errors=rec["technical_qc"]["errors"])
            if kind == "video" and rec.get("keyframe_version") != sh["outputs"]["keyframe"]["approved_version"]:
                raise StudioError("STALE", "Clip was generated from a keyframe that is no longer approved.")
            if o["approved_version"]:
                o["versions"][o["approved_version"] - 1]["status"] = "superseded"
            rec.update(status="approved", approved_by=actor, approved_at=now(),
                       accepted_unverified=(q == "unverified"))
            o.update(status="approved", approved_version=version)
            self.ws.save_doc(self.path(shot_id), sh)
            self.ws.audit(actor, "shot.approve_output", f"{self.ep.series.id}/{self.ep.id}/{shot_id}/{kind}@v{version}")
        return rec

    def reject_output(self, shot_id: str, kind: str, version: int, actor: str, reason: str,
                      defects: list[str] | None = None) -> dict:
        actor = self.ws.require_role(actor, "approver")
        if not reason:
            raise StudioError("REASON_REQUIRED", "A rejection needs a reason (used to diagnose the retry).")
        with self.ws.lock(actor):
            sh = self.get(shot_id)
            rec = self._ver(sh, kind, version)
            if rec["status"] == "approved":
                raise StudioError("INVALID_TRANSITION", "Use 'revise' to reopen an approved output.")
            rec.update(status="rejected", rejection={"by": actor, "reason": reason, "defects": defects or [], "at": now()})
            o = sh["outputs"][kind]
            if not any(v["status"] == "candidate" for v in o["versions"]) and o["status"] == "candidate":
                o["status"] = "rejected"
            self.ws.save_doc(self.path(shot_id), sh)
            self.ws.audit(actor, "shot.reject_output", f"{self.ep.series.id}/{self.ep.id}/{shot_id}/{kind}@v{version}",
                          {"reason": reason})
        return rec

    def revise_output(self, shot_id: str, kind: str, actor: str, reason: str) -> dict:
        """Reopen one shot's approved output. Only this shot (and its own video) is invalidated."""
        actor = self.ws.require_role(actor, "producer")
        if not reason:
            raise StudioError("REASON_REQUIRED", "A revision needs a reason.")
        with self.ws.lock(actor):
            sh = self.get(shot_id)
            o = sh["outputs"][kind]
            if o["status"] != "approved":
                raise StudioError("INVALID_TRANSITION", f"{shot_id} {kind} is not approved.")
            o["versions"][o["approved_version"] - 1].update(status="superseded", revised_reason=reason)
            o.update(status="pending", approved_version=None)
            affected = [kind]
            if kind == "keyframe" and sh["outputs"]["video"]["status"] != "pending":
                _stale_output(sh["outputs"]["video"], "keyframe revised")
                affected.append("video")
            self.ws.save_doc(self.path(shot_id), sh)
            doc = self.ep.doc()
            stage = "keyframes" if kind == "keyframe" else "video"
            stale = []
            if doc["stages"][stage]["status"] in ("approved", "submitted"):
                doc["stages"][stage]["status"] = "stale"
                stale.append(stage)
            stale += self.ep._mark_downstream_stale(doc, stage, f"shot {shot_id} {kind} revised")
            self.ep.save(doc)
            self.ws.audit(actor, "shot.revise_output", f"{self.ep.series.id}/{self.ep.id}/{shot_id}/{kind}",
                          {"reason": reason, "stale_stages": stale})
        return {"shot": shot_id, "reopened": affected, "stale_stages": stale}

    def _ver(self, sh: dict, kind: str, version: int) -> dict:
        o = sh["outputs"][kind]
        if not 1 <= version <= len(o["versions"]):
            raise StudioError("NO_VERSION", f"{sh['id']} {kind} has no version {version}")
        return o["versions"][version - 1]

    # ---------------- prompts ----------------
    def prompt(self, shot_id: str, kind: str) -> dict:
        """Deterministic English generation prompt built only from the approved Shot Card and approved references."""
        sh = self.get(shot_id)
        if sh["status"] != "active":
            raise StudioError("INVALID_TRANSITION", f"Shot {shot_id} is {sh['status']}.")
        doc = self.ep.doc()
        if doc["stages"]["shot_list"]["status"] != "approved":
            raise StudioError("PREREQUISITE", "Prompts are generated from an approved shot list only.")
        cfg = self.ep.series.config(doc["config_version"])["sections"]
        card = sh["card"]
        reg = self.ep.assets
        refs, char_lines = [], []
        for c in card["characters"]:
            a = reg.get(c["id"])
            for r in [c["ref"], *c.get("extra_refs", [])]:
                refs.append({"ref": r, "path": reg.resolve_ref(r)["path"]})
            locks = ", ".join(a["identity"].get("attributes") or []) or "all visible design features"
            bits = [f"{a['name']} (reference image {c['ref']})"]
            if c.get("position"):
                bits.append(f"position: {c['position']}")
            if c.get("expression"):
                bits.append(f"expression: {c['expression']}")
            bits.append(f"keep identity exactly: {locks}")
            char_lines.append("; ".join(bits))
        env = reg.get(card["environment"]["id"])
        for r in [card["environment"]["ref"], *card["environment"].get("extra_refs", [])]:
            refs.append({"ref": r, "path": reg.resolve_ref(r)["path"]})
        props = []
        for p in card["props"]:
            refs.append({"ref": p["ref"], "path": reg.resolve_ref(p["ref"])["path"]})
            props.append(f"{reg.get(p['id'])['name']}" + (f" ({p['state']})" if p.get("state") else ""))
        style = cfg["visual_direction"].get("art_style", "")
        negative = ["no text", "no watermark", "no extra characters", "no redesign of characters",
                    "no change to character proportions or colours", "no cropped heads or feet"]
        if kind == "keyframe":
            parts = [f"Keyframe for an animated children's series. Art style: {style}.",
                     f"Aspect ratio {cfg['cinematography']['aspect_ratio']}.",
                     f"Location: {env['name']}" + (f", {card['environment']['area']}" if card["environment"].get("area") else "") + ".",
                     f"Lighting: {card['lighting']}.",
                     f"Camera: {card['camera']['framing']}, {card['camera']['angle']}.",
                     f"Screen direction: {card['screen_direction']}. Eyeline: {card['eyeline']}.",
                     "Characters: " + " | ".join(char_lines) + "." if char_lines else "No characters.",
                     ("Props: " + ", ".join(props) + ".") if props else "",
                     f"Moment shown: {card['initial_state']}."]
            mode = "reference_images"
        elif kind == "video":
            kf = sh["outputs"]["keyframe"]
            if kf["status"] != "approved":
                raise StudioError("KEYFRAME_FIRST", "Video prompts require an approved keyframe.")
            kv = kf["versions"][kf["approved_version"] - 1]
            refs.insert(0, {"ref": f"{shot_id}/keyframe@v{kv['version']}", "path": str(self.ws.root / kv["file"]),
                            "role": "start_frame"})
            beats = card.get("action_beats") or [card["action"]]
            parts = [f"Animate from the start frame. Action: {'; then '.join(beats)}.",
                     f"Camera: {card['camera']['movement']}; no cuts.",
                     f"End state: {card['final_state']}.",
                     "Keep every character's identity, proportions and colours exactly as in the start frame.",
                     f"Duration about {card['duration_seconds']} seconds."]
            mode = card.get("keyframe_mode", "start_only")
        else:
            raise StudioError("INVALID_KIND", f"kind must be one of {KINDS}")
        text = " ".join(p for p in parts if p)
        warnings = []
        if len(text.split()) > 140:
            warnings.append("prompt is long; consider splitting the shot or simplifying the action")
        return {"shot": shot_id, "kind": kind, "mode": mode, "prompt": text, "negative": negative,
                "references": refs, "card_hash": sh["card_hash"], "warnings": warnings,
                "language": "en"}


def split_shot(ep, shot_id: str, new_cards: list[dict], actor: str, reason: str) -> dict:
    """Replace one shot with 2+ shorter shots in a new shot-list submission. Other shots are untouched."""
    if len(new_cards) < 2:
        raise StudioError("INVALID_VALUE", "A split needs at least two replacement Shot Cards.")
    doc = ep.doc()
    data = ep.stage_data("shot_list", doc)
    if not data:
        raise StudioError("PREREQUISITE", "No approved shot list to split from.")
    shots = data["shots"]
    idx = next((i for i, s in enumerate(shots) if s["id"] == shot_id), None)
    if idx is None:
        raise StudioError("NO_SHOT", f"{shot_id} not in the approved shot list")
    for c in new_cards:
        if not c["id"].startswith(shot_id) or c["id"] == shot_id:
            raise StudioError("INVALID_ID", f"Split shot IDs must extend the original, e.g. {shot_id}A, {shot_id}B")
        c["split_from"] = shot_id
    base_order = shots[idx]["order"]
    new_list = copy.deepcopy(shots[:idx]) + copy.deepcopy(new_cards) + copy.deepcopy(shots[idx + 1:])
    # renumber orders preserving sequence
    for i, s in enumerate(new_list, 1):
        s["order"] = i
    if doc["stages"]["shot_list"]["status"] == "approved":
        ep.revise("shot_list", actor, f"split {shot_id}: {reason}")
    res = ep.submit("shot_list", {"shots": new_list}, actor)
    res["split"] = {"from": shot_id, "into": [c["id"] for c in new_cards], "original_order": base_order}
    return res
