"""Episode workflow engine.

Brief -> Story -> Script -> Scratch voice -> Scene breakdown -> Directing ->
Shot list -> Storyboard -> Animatic -> Keyframes* -> Video* -> Post ->
Final QC -> Export          (* = tracked per shot)

Stage states: locked -> ready -> submitted -> approved | rejected; any
approved/submitted stage becomes `stale` when an upstream stage is revised.
"""
from __future__ import annotations

import copy
import pathlib
import shutil

from .assets import AssetRegistry, parse_ref
from .media import inspect_image, probe, tools
from .schema import validate
from .util import (StudioError, atomic_write_json, check_actor, check_id, load_plugin_json, make_readonly, now,
                   read_json, sha256_file, sha256_json)

DONE = "approved"


def stage_defs() -> list[dict]:
    return load_plugin_json("config/workflow.json")["stages"]


def stage_def(sid: str) -> dict:
    for s in stage_defs():
        if s["id"] == sid:
            return s
    raise StudioError("UNKNOWN_STAGE", f"Unknown stage '{sid}'", valid=[s["id"] for s in stage_defs()])


def downstream(sid: str) -> list[str]:
    out, frontier = [], [sid]
    while frontier:
        cur = frontier.pop()
        for s in stage_defs():
            if cur in s["inputs"] and s["id"] not in out:
                out.append(s["id"])
                frontier.append(s["id"])
    order = [s["id"] for s in stage_defs()]
    return sorted(out, key=order.index)


class Episode:
    def __init__(self, series, episode_id: str):
        self.series = series
        self.ws = series.ws
        self.id = check_id(episode_id, "episode ID")
        self.dir = series.dir / "episodes" / self.id
        self.path = self.dir / "episode.json"
        self.assets = AssetRegistry(series)

    # ---------------- lifecycle ----------------
    @classmethod
    def create(cls, series, episode_id: str, title: str, actor: str, owner: str | None = None) -> "Episode":
        actor = series.ws.require_role(actor, "producer")
        ep = cls(series, episode_id)
        cfg_doc = series.doc()["config"]
        if not cfg_doc["current_version"]:
            raise StudioError("PREREQUISITE", "The series configuration must be approved before creating episodes.")
        series.config()  # hash check
        from .readiness import Readiness
        Readiness(series).require_ready()  # Phase C gate: real, approved library + verified tools
        with series.ws.lock(actor):
            if ep.path.exists():
                raise StudioError("ALREADY_EXISTS", f"Episode '{ep.id}' already exists; resume it instead.")
            doc = {"id": ep.id, "series_id": series.id, "title": title, "owner": owner or actor,
                   "created_by": actor, "created_at": now(), "config_version": cfg_doc["current_version"],
                   "status": "in_production", "asset_pins": {}, "stages": {}}
            for s in stage_defs():
                doc["stages"][s["id"]] = {"status": "locked", "versions": [], "approved_version": None, "claimed_by": None}
            ep._refresh(doc)
            series.ws.save_doc(ep.path, doc, new=True)
            (ep.dir / "shots").mkdir(parents=True, exist_ok=True)
            series.ws.audit(actor, "episode.create", f"{series.id}/{ep.id}", {"config_version": doc["config_version"]})
        return ep

    def doc(self) -> dict:
        if not self.path.exists():
            raise StudioError("NO_EPISODE", f"Episode '{self.id}' does not exist.")
        return read_json(self.path)

    def save(self, doc: dict) -> None:
        self._refresh(doc)
        self.ws.save_doc(self.path, doc)

    # ---------------- readiness ----------------
    def _prereq_problems(self, sdef: dict, doc: dict) -> list[str]:
        out = []
        for p in sdef["prerequisites"]:
            if p == "series_config_approved":
                if not self.series.doc()["config"]["current_version"]:
                    out.append("series configuration not approved")
            elif p == "assets_for_shots_approved":
                sb = self.stage_data("scene_breakdown", doc)
                if sb:
                    need = set()
                    for sc in sb["scenes"]:
                        need.update(sc["characters"]); need.add(sc["environment_id"]); need.update(sc["props"])
                    for aid in sorted(need):
                        try:
                            a = self.assets.get(aid)
                        except StudioError:
                            out.append(f"asset {aid} not registered")
                            continue
                        if not a["slots"]["master"]["approved_version"]:
                            out.append(f"asset {aid} has no approved master reference")
            elif p == "shots_registered":
                if not list((self.dir / "shots").glob("*.json")):
                    out.append("no shots registered (approve the shot list)")
        return out

    def _refresh(self, doc: dict) -> None:
        for sdef in stage_defs():
            st = doc["stages"][sdef["id"]]
            inputs_ok = all(doc["stages"][i]["status"] == DONE for i in sdef["inputs"])
            if st["status"] == "locked" and inputs_ok and not self._prereq_problems(sdef, doc):
                st["status"] = "ready"
            elif st["status"] == "ready" and not inputs_ok:
                st["status"] = "locked"
        if doc["stages"]["export"]["status"] == DONE:
            doc["status"] = "complete"
        elif doc["status"] == "complete":
            doc["status"] = "in_production"

    def stage_data(self, sid: str, doc: dict | None = None, approved_only: bool = True) -> dict | None:
        doc = doc or self.doc()
        st = doc["stages"][sid]
        v = st["approved_version"] if approved_only else (st["versions"][-1]["version"] if st["versions"] else None)
        if not v:
            return None
        rec = read_json(self.dir / "stages" / f"{sid}.v{v:03d}.json")
        return rec["data"]

    def status(self) -> dict:
        doc = self.doc()
        stages, current = [], None
        for sdef in stage_defs():
            st = doc["stages"][sdef["id"]]
            blockers = []
            if st["status"] == "locked":
                blockers = [f"stage '{i}' not approved" for i in sdef["inputs"] if doc["stages"][i]["status"] != DONE]
                blockers += self._prereq_problems(sdef, doc)
            e = {"stage": sdef["id"], "label_ar": sdef["label_ar"], "status": st["status"], "skill": sdef["skill"],
                 "approved_version": st["approved_version"], "latest_version": st["versions"][-1]["version"] if st["versions"] else None,
                 "claimed_by": st.get("claimed_by"), "blockers": blockers}
            if st["versions"] and st["versions"][-1]["status"] == "submitted":
                e["awaiting_approval_version"] = st["versions"][-1]["version"]
                e["validation"] = st["versions"][-1]["validation"]
            stages.append(e)
            if current is None and st["status"] != DONE:
                current = e
        shots = []
        if sdirs := sorted((self.dir / "shots").glob("*.json")):
            for p in sdirs:
                sh = read_json(p)
                if sh["status"] == "active":
                    shots.append({"id": sh["id"], "keyframe": sh["outputs"]["keyframe"]["status"],
                                  "video": sh["outputs"]["video"]["status"]})
        warnings = []
        cur_cfg = self.series.doc()["config"]["current_version"]
        if cur_cfg and cur_cfg != doc["config_version"]:
            warnings.append(f"episode pinned to series config v{doc['config_version']}; v{cur_cfg} is current")
        for aid, pin in doc.get("asset_pins", {}).items():
            try:
                a = self.assets.get(aid)
            except StudioError:
                warnings.append(f"pinned asset {aid} missing")
                continue
            if a["identity"]["version"] != pin["identity_version"]:
                warnings.append(f"asset {aid} identity changed since this episode pinned it (pinned v{pin['identity_version']})")
        return {"episode": self.id, "title": doc["title"], "status": doc["status"], "owner": doc["owner"],
                "config_version": doc["config_version"], "current_stage": current, "stages": stages,
                "shots": shots, "warnings": warnings, "rev": doc["rev"]}

    # ---------------- claims (team collaboration) ----------------
    def claim(self, sid: str, actor: str, takeover: bool = False) -> dict:
        actor = self.ws.require_role(actor, "producer")
        with self.ws.lock(actor):
            doc = self.doc()
            st = doc["stages"][stage_def(sid)["id"]]
            if st.get("claimed_by") and st["claimed_by"] != actor and not takeover:
                raise StudioError("CLAIMED", f"Stage '{sid}' is being worked on by {st['claimed_by']}.",
                                  claimed_by=st["claimed_by"])
            prev = st.get("claimed_by")
            st.update(claimed_by=actor, claimed_at=now())
            self.save(doc)
            self.ws.audit(actor, "episode.claim", f"{self.series.id}/{self.id}/{sid}", {"previous": prev, "takeover": takeover})
        return {"stage": sid, "claimed_by": actor, "previous": prev}

    def release(self, sid: str, actor: str) -> None:
        with self.ws.lock(actor):
            doc = self.doc()
            st = doc["stages"][sid]
            if st.get("claimed_by") == actor:
                st["claimed_by"] = None
                self.save(doc)

    # ---------------- submit / approve / reject / revise ----------------
    def submit(self, sid: str, data: dict | None, actor: str, *, base_dir: str | None = None,
               carried_forward: bool = False) -> dict:
        actor = check_actor(actor, human=False)
        self.ws.actor = actor
        sdef = stage_def(sid)
        with self.ws.lock(actor):
            doc = self.doc()
            st = doc["stages"][sid]
            if st.get("claimed_by") and st["claimed_by"] != actor:
                raise StudioError("CLAIMED", f"Stage '{sid}' is claimed by {st['claimed_by']}; ask them or take it over.",
                                  claimed_by=st["claimed_by"])
            if st["status"] not in ("ready", "rejected", "stale", "submitted"):
                raise StudioError("INVALID_TRANSITION", f"Stage '{sid}' is '{st['status']}' and cannot accept a submission.",
                                  blockers=self.status()["stages"][[s['id'] for s in stage_defs()].index(sid)]["blockers"])
            if sdef["per_shot"]:
                data = self._per_shot_summary(sid)
            if not isinstance(data, dict):
                raise StudioError("INVALID_VALUE", "Stage output must be a JSON object.")
            errs = validate(data, sdef["output_schema"])
            if errs:
                raise StudioError("SCHEMA_INVALID", f"'{sid}' output failed schema validation", errors=errs[:50])
            warnings: list[str] = []
            data = copy.deepcopy(data)
            self._cross_validate(sid, data, doc, warnings, pathlib.Path(base_dir) if base_dir else None)
            v = len(st["versions"]) + 1
            data = self._ingest_files(sid, v, data, pathlib.Path(base_dir) if base_dir else None)
            for old in st["versions"]:
                if old["status"] == "submitted":
                    old["status"] = "superseded"
            rec = {"stage": sid, "version": v, "data": data, "submitted_by": actor, "submitted_at": now(),
                   "validation": {"errors": [], "warnings": warnings}, "carried_forward": carried_forward}
            path = self.dir / "stages" / f"{sid}.v{v:03d}.json"
            atomic_write_json(path, rec)
            st["versions"].append({"version": v, "status": "submitted", "sha256": sha256_json(data),
                                   "submitted_by": actor, "submitted_at": rec["submitted_at"],
                                   "validation": rec["validation"], "carried_forward": carried_forward})
            st["status"] = "submitted"
            self.save(doc)
            self.ws.audit(actor, "stage.submit", f"{self.series.id}/{self.id}/{sid}@v{v}", {"warnings": len(warnings)})
        return {"stage": sid, "version": v, "status": "submitted", "warnings": warnings}

    def approve(self, sid: str, version: int, actor: str, note: str | None = None) -> dict:
        actor = self.ws.require_role(actor, "approver")
        stage_def(sid)
        with self.ws.lock(actor):
            doc = self.doc()
            st = doc["stages"][sid]
            if st["status"] != "submitted" or not st["versions"] or st["versions"][-1]["version"] != version:
                raise StudioError("NOT_PENDING", f"Version {version} of '{sid}' is not the submission awaiting approval.",
                                  stage_status=st["status"],
                                  latest=st["versions"][-1]["version"] if st["versions"] else None)
            vrec = st["versions"][-1]
            path = self.dir / "stages" / f"{sid}.v{version:03d}.json"
            if sha256_json(read_json(path)["data"]) != vrec["sha256"]:
                raise StudioError("TAMPERED", "Submitted draft changed after submission; resubmit it.")
            if sid in ("keyframes", "video"):
                self._per_shot_summary(sid)  # re-check nothing changed since submission
            prev = st["approved_version"]
            if prev:
                st["versions"][prev - 1]["status"] = "superseded"
            vrec.update(status="approved", approved_by=actor, approved_at=now(), note=note)
            st.update(status=DONE, approved_version=version, claimed_by=None)
            make_readonly(path)
            effects = {}
            if sid == "shot_list":
                from .shots import register_shots
                effects = register_shots(self, read_json(path)["data"], version, doc)
            self.save(doc)
            self.ws.audit(actor, "stage.approve", f"{self.series.id}/{self.id}/{sid}@v{version}", effects)
        return {"stage": sid, "approved_version": version, "effects": effects, "next": self.status()["current_stage"]}

    def reject(self, sid: str, version: int, actor: str, reason: str, defects: list[str] | None = None) -> dict:
        actor = self.ws.require_role(actor, "approver")
        if not reason:
            raise StudioError("REASON_REQUIRED", "A rejection needs a reason.")
        with self.ws.lock(actor):
            doc = self.doc()
            st = doc["stages"][stage_def(sid)["id"]]
            if st["status"] != "submitted" or st["versions"][-1]["version"] != version:
                raise StudioError("NOT_PENDING", f"Version {version} of '{sid}' is not awaiting approval.")
            st["versions"][-1].update(status="rejected", rejected_by=actor, rejected_at=now(), reason=reason,
                                      defects=defects or [])
            st["status"] = "rejected"
            self.save(doc)
            self.ws.audit(actor, "stage.reject", f"{self.series.id}/{self.id}/{sid}@v{version}", {"reason": reason})
        return {"stage": sid, "rejected_version": version, "reason": reason}

    def revise(self, sid: str, actor: str, reason: str) -> dict:
        actor = self.ws.require_role(actor, "producer")
        if not reason:
            raise StudioError("REASON_REQUIRED", "A revision needs a reason.")
        with self.ws.lock(actor):
            doc = self.doc()
            st = doc["stages"][stage_def(sid)["id"]]
            if st["status"] not in (DONE, "submitted", "stale", "rejected"):
                raise StudioError("INVALID_TRANSITION", f"Stage '{sid}' is '{st['status']}'; nothing to revise.")
            st["status"] = "ready"
            st.setdefault("revisions", []).append({"by": actor, "at": now(), "reason": reason,
                                                   "previous_approved": st["approved_version"]})
            stale = self._mark_downstream_stale(doc, sid, reason)
            self.save(doc)
            self.ws.audit(actor, "stage.revise", f"{self.series.id}/{self.id}/{sid}", {"reason": reason, "stale": stale})
        return {"stage": sid, "status": "ready", "stale_downstream": stale,
                "note": "Previously approved versions remain on record; downstream stages need re-approval."}

    def _mark_downstream_stale(self, doc: dict, sid: str, reason: str) -> list[str]:
        stale = []
        for d in downstream(sid):
            dst = doc["stages"][d]
            if dst["status"] in (DONE, "submitted", "rejected"):
                dst["status"] = "stale"
                dst.setdefault("revisions", []).append({"at": now(), "reason": f"upstream '{sid}' revised: {reason}",
                                                        "previous_approved": dst["approved_version"]})
                stale.append(d)
            elif dst["status"] == "ready":
                dst["status"] = "locked"
        return stale

    def carry_forward(self, sid: str, actor: str) -> dict:
        """Resubmit the last approved content of a stale stage for re-approval (nothing is auto-approved)."""
        doc = self.doc()
        st = doc["stages"][sid]
        if st["status"] != "stale" or not st["approved_version"]:
            raise StudioError("INVALID_TRANSITION", "Only stale stages with a previous approval can be carried forward.")
        inputs_ok = all(doc["stages"][i]["status"] == DONE for i in stage_def(sid)["inputs"])
        if not inputs_ok:
            raise StudioError("PREREQUISITE", "Re-approve the upstream stages first.")
        data = None if stage_def(sid)["per_shot"] else self.stage_data(sid, doc)
        return self.submit(sid, data, actor, carried_forward=True)

    # ---------------- per-shot aggregation ----------------
    def _per_shot_summary(self, sid: str) -> dict:
        from .shots import Shots
        kind = "keyframe" if sid == "keyframes" else "video"
        out, missing = {}, []
        for sh in Shots(self).list(active_only=True):
            o = sh["outputs"][kind]
            if o["status"] != DONE:
                missing.append(sh["id"])
            else:
                v = o["versions"][o["approved_version"] - 1]
                out[sh["id"]] = {"file": v["file"], "sha256": v["sha256"], "version": v["version"]}
        if missing:
            raise StudioError("INCOMPLETE", f"Shots without an approved {kind}: {missing}", shots=missing)
        if not out:
            raise StudioError("INCOMPLETE", "No active shots.")
        return {"shots": out}

    # ---------------- validation ----------------
    def _asset(self, aid: str, atype: str, errs: list[str]) -> dict | None:
        try:
            a = self.assets.get(aid)
        except StudioError:
            errs.append(f"unknown {atype} '{aid}'")
            return None
        if a["type"] != atype:
            errs.append(f"'{aid}' is a {a['type']}, not a {atype}")
        return a

    def _resolve_file(self, f: str, base: pathlib.Path | None) -> pathlib.Path:
        p = pathlib.Path(f).expanduser()
        if not p.is_absolute():
            p = (base or self.ws.root) / p
        p = p.resolve()
        from .files import bring_in, is_media
        if is_media(p):
            p = pathlib.Path(bring_in(self.ws, p, getattr(self.ws, "actor", None), reason=f"{self.id} stage media"))
        return p

    def _cross_validate(self, sid: str, d: dict, doc: dict, warnings: list[str], base) -> None:
        errs: list[str] = []
        cfg = self.series.config(doc["config_version"])["sections"]
        if sid == "brief":
            for c in d["characters"]:
                self._asset(c, "character", errs)
            for e in d["environments"]:
                self._asset(e, "environment", errs)
            target = cfg["identity"]["episode_duration_seconds"]
            if abs(d["target_duration_seconds"] - target) > 0.3 * target:
                warnings.append(f"target duration {d['target_duration_seconds']}s differs >30% from series {target}s")
        elif sid == "script":
            scene_ids, line_ids = set(), set()
            for sc in d["scenes"]:
                if sc["id"] in scene_ids:
                    errs.append(f"duplicate scene id {sc['id']}")
                scene_ids.add(sc["id"])
                self._asset(sc["environment_id"], "environment", errs)
                for c in sc["characters"]:
                    self._asset(c, "character", errs)
                for ln in sc["lines"]:
                    if ln["id"] in line_ids:
                        errs.append(f"duplicate line id {ln['id']}")
                    line_ids.add(ln["id"])
                    if ln["character_id"] is not None and ln["character_id"] not in sc["characters"]:
                        errs.append(f"line {ln['id']}: speaker {ln['character_id']} not listed in scene {sc['id']}")
        elif sid == "scratch_voice":
            script = self.stage_data("script", doc)
            lines = {ln["id"] for sc in script["scenes"] for ln in sc["lines"]}
            got = {t["line_id"] for t in d["tracks"]}
            if lines - got:
                errs.append(f"lines without a voice track: {sorted(lines - got)}")
            if got - lines:
                errs.append(f"tracks for unknown lines: {sorted(got - lines)}")
            have_probe = tools()["ffprobe"]["available"]
            for t in d["tracks"]:
                p = self._resolve_file(t["file"], base)
                if not p.exists():
                    errs.append(f"missing audio file {t['file']}")
                elif have_probe:
                    pr = probe(p)
                    if pr["integrity"] != "pass" or "audio" not in pr:
                        errs.append(f"unreadable audio {t['file']}")
                    elif abs(pr["duration"] - t["duration_seconds"]) > 0.25:
                        warnings.append(f"{t['line_id']}: declared {t['duration_seconds']}s, measured {pr['duration']:.2f}s")
            if not have_probe:
                warnings.append("ffprobe unavailable: audio files checked for existence only")
        elif sid == "scene_breakdown":
            script = self.stage_data("script", doc)
            if {s["id"] for s in d["scenes"]} != {s["id"] for s in script["scenes"]}:
                errs.append("scene IDs must match the approved script")
            for sc in d["scenes"]:
                self._asset(sc["environment_id"], "environment", errs)
                for c in sc["characters"]:
                    self._asset(c, "character", errs)
                for p in sc["props"]:
                    self._asset(p, "prop", errs)
        elif sid == "directing":
            sb = self.stage_data("scene_breakdown", doc)
            if {s["scene_id"] for s in d["scenes"]} != {s["id"] for s in sb["scenes"]}:
                errs.append("directing must cover exactly the scenes in the scene breakdown")
        elif sid == "shot_list":
            from .shots import validate_shot_list
            validate_shot_list(self, d, doc, cfg, errs, warnings)
        elif sid == "storyboard":
            shots = {s["id"] for s in self.stage_data("shot_list", doc)["shots"]}
            got = {p["shot_id"] for p in d["panels"]}
            if shots - got:
                errs.append(f"shots without a storyboard panel: {sorted(shots - got)}")
            for p in d["panels"]:
                f = self._resolve_file(p["file"], base)
                if not f.exists():
                    errs.append(f"missing panel file {p['file']}")
                elif inspect_image(f)["integrity"] != "pass":
                    errs.append(f"corrupt panel image {p['file']}")
        elif sid == "animatic":
            shots = [s["id"] for s in sorted(self.stage_data("shot_list", doc)["shots"], key=lambda s: s["order"])]
            timings = sorted(d["shot_timings"], key=lambda t: t["start"])
            if {t["shot_id"] for t in timings} != set(shots):
                errs.append("animatic timings must cover every shot exactly once")
            for a, b in zip(timings, timings[1:]):
                if b["start"] < a["end"] - 1e-6:
                    errs.append(f"timings overlap: {a['shot_id']} / {b['shot_id']}")
            for t in timings:
                if t["end"] <= t["start"]:
                    errs.append(f"{t['shot_id']}: end must be after start")
            f = self._resolve_file(d["file"], base)
            if not f.exists():
                errs.append(f"missing animatic file {d['file']}")
            elif tools()["ffprobe"]["available"]:
                pr = probe(f)
                if pr["integrity"] != "pass":
                    errs.append("animatic file unreadable")
                elif timings and abs(pr["duration"] - timings[-1]["end"]) > 1.0:
                    warnings.append(f"animatic duration {pr['duration']:.2f}s vs timings end {timings[-1]['end']}s")
        elif sid == "post":
            for k in ("edit_manifest", "audio_mix", "draft_file"):
                if not self._resolve_file(d[k], base).exists():
                    errs.append(f"missing {k} file {d[k]}")
        elif sid == "final_qc":
            from .qc import final_gate_ids
            got = {g["gate"]: g for g in d["gates"]}
            missing = [g for g in final_gate_ids() if g not in got]
            if missing:
                errs.append(f"final QC gates not recorded: {missing}")
            failing = [g["gate"] for g in d["gates"] if g["result"] == "fail"]
            if failing:
                errs.append(f"failing gates: {failing}")
            if not self._resolve_file(d["final_file"], base).exists():
                errs.append(f"missing final file {d['final_file']}")
        elif sid == "export":
            f = self._resolve_file(d["file"], base)
            if not f.exists():
                errs.append(f"missing export file {d['file']}")
            else:
                from .qc import check_video_spec
                res = check_video_spec(f, cfg, expected_duration=None)
                d["spec_check"] = res
                errs += res["errors"]
                warnings += res["warnings"]
        if errs:
            raise StudioError("VALIDATION_FAILED", f"'{sid}' failed validation ({len(errs)} problems)", errors=errs,
                              warnings=warnings)

    FILE_FIELDS = {"scratch_voice": ("tracks", "file"), "storyboard": ("panels", "file"),
                   "animatic": (None, "file"), "post": (None, ("edit_manifest", "audio_mix", "draft_file")),
                   "final_qc": (None, "final_file"), "export": (None, "file")}

    def _ingest_files(self, sid: str, v: int, d: dict, base) -> dict:
        """Copy referenced media into the workspace so approved versions cannot change underneath."""
        spec = self.FILE_FIELDS.get(sid)
        if not spec:
            return d
        listkey, keys = spec
        keys = keys if isinstance(keys, tuple) else (keys,)
        dest_dir = self.series.dir / "media" / "episodes" / self.id / sid / f"v{v:03d}"
        items = d[listkey] if listkey else [d]
        for item in items:
            for k in keys:
                src = self._resolve_file(item[k], base)
                try:
                    src.relative_to(dest_dir)
                    continue
                except ValueError:
                    pass
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / src.name
                n = 1
                while dest.exists():
                    dest = dest_dir / f"{src.stem}_{n}{src.suffix}"
                    n += 1
                shutil.copy2(src, dest)
                make_readonly(dest)
                item[k] = str(dest.relative_to(self.ws.root))
                item[f"{k}_sha256" if k != "file" else "sha256"] = sha256_file(dest)
        return d
