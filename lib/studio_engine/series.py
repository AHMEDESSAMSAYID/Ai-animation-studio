"""Series lifecycle and the persistent, resumable Initial Setup Wizard."""
from __future__ import annotations

import copy
import pathlib

from .schema import require_valid, validate
from .util import (StudioError, check_actor, check_id, is_empty, load_plugin_json,
                   make_readonly, now, read_json, sha256_json, atomic_write_json)
from .workspace import Workspace

SATISFIED = {"confirmed", "derived"}


def sections_def() -> list[dict]:
    return sorted(load_plugin_json("setup/sections.json")["sections"], key=lambda s: s["order"])


def _section(sid: str) -> dict:
    for s in sections_def():
        if s["id"] == sid:
            return s
    raise StudioError("UNKNOWN_SECTION", f"Unknown setup section '{sid}'",
                      valid=[s["id"] for s in sections_def()])


def _field(section: dict, fid: str) -> dict:
    for f in section["fields"]:
        if f["id"] == fid:
            return f
    raise StudioError("UNKNOWN_FIELD", f"Unknown field '{fid}' in section '{section['id']}'",
                      valid=[f["id"] for f in section["fields"]])


class Series:
    def __init__(self, ws: Workspace, series_id: str):
        self.ws = ws
        self.id = check_id(series_id, "series ID")
        self.dir = ws.series_dir(self.id)
        self.path = self.dir / "series.json"
        self.setup_path = self.dir / "setup" / "state.json"

    # ---------------- basic docs ----------------
    @property
    def exists(self) -> bool:
        return self.path.exists()

    def doc(self) -> dict:
        if not self.exists:
            raise StudioError("NO_SERIES", f"Series '{self.id}' does not exist. Start the setup wizard first.")
        return read_json(self.path)

    def setup(self) -> dict:
        return read_json(self.setup_path)

    @classmethod
    def create(cls, ws: Workspace, series_id: str, actor: str) -> "Series":
        actor = ws.require_role(actor, "producer")
        s = cls(ws, series_id)
        with ws.lock(actor):
            if s.exists:
                raise StudioError("ALREADY_EXISTS", f"Series '{s.id}' already exists; resume its setup instead.")
            ws.save_doc(s.path, {"id": s.id, "created_at": now(), "created_by": actor, "status": "setup",
                                 "config": {"status": "none", "current_version": None, "candidate_version": None,
                                            "versions": []}}, new=True)
            state = {"series_id": s.id, "sections": {}, "answers": {}}
            for sec in sections_def():
                state["sections"][sec["id"]] = {"status": "not_started"}
                state["answers"][sec["id"]] = {}
                for f in sec["fields"]:
                    if "default" in f:
                        state["answers"][sec["id"]][f["id"]] = {
                            "value": copy.deepcopy(f["default"]), "status": "proposed", "source": "plugin_default",
                            "by": "system", "at": now(), "history": []}
            ws.save_doc(s.setup_path, state, new=True)
            for d in ["assets", "episodes", "config", "registries", "ledger", "media"]:
                (s.dir / d).mkdir(parents=True, exist_ok=True)
            ws.audit(actor, "series.create", s.id)
        return s

    # ---------------- wizard: read ----------------
    def setup_next(self) -> dict:
        state = self.setup()
        out_sections = []
        current = None
        for sec in sections_def():
            sstate = state["sections"][sec["id"]]
            ans = state["answers"][sec["id"]]
            ask, confirm, derive, done, optional = [], [], [], [], []
            for f in sec["fields"]:
                a = ans.get(f["id"])
                item = {"field": f["id"], "label_ar": f["label_ar"], "classification": f["classification"]}
                if f.get("hint"):
                    item["hint"] = f["hint"]
                if a and a["status"] in SATISFIED:
                    done.append(f["id"])
                elif a and a["status"] == "proposed":
                    confirm.append({**item, "proposed_value": a["value"], "source": a["source"]})
                elif f["classification"] == "derived_from_files":
                    derive.append(item)
                elif f["classification"] == "optional_input":
                    optional.append(item)
                else:
                    ask.append(item)
            blocked_by = [d for d in sec["depends_on"] if state["sections"][d]["status"] != "approved"]
            entry = {"section": sec["id"], "order": sec["order"], "label_ar": sec["label_ar"],
                     "status": sstate["status"], "blocked_by": blocked_by,
                     "ask_user": ask, "optional": optional, "derive_from_files_first": derive,
                     "confirm_proposals": confirm, "already_confirmed_do_not_ask": done,
                     "ready_for_approval": sstate["status"] != "approved" and not ask and not confirm and not derive_required(sec, ans)}
            out_sections.append(entry)
            if current is None and sstate["status"] != "approved":
                current = entry
        doc = self.doc()
        return {"series_id": self.id, "series_status": doc["status"], "config": doc["config"],
                "current_section": current, "all_sections_approved": current is None,
                "sections": [{k: e[k] for k in ("section", "label_ar", "status", "blocked_by", "ready_for_approval")}
                             for e in out_sections]}

    # ---------------- wizard: write ----------------
    def answer(self, section: str, field: str, value, actor: str, *, status: str = "confirmed",
               source: str = "user", reason: str | None = None) -> dict:
        sec = _section(section)
        f = _field(sec, field)
        if status not in {"confirmed", "proposed", "derived"}:
            raise StudioError("INVALID_STATUS", "status must be confirmed, proposed or derived")
        actor = check_actor(actor, human=(status == "confirmed"))
        if status == "confirmed":
            self.ws.require_role(actor, "producer")
        if status == "derived" and (not source or source == "user"):
            raise StudioError("SOURCE_REQUIRED", "Derived values must name their source (file path or probe).")
        if not (f["classification"] == "optional_input" and value is None):
            errs = validate(value, f["schema"])
            if errs:
                raise StudioError("SCHEMA_INVALID", f"Invalid value for {section}.{field}", errors=errs)
        with self.ws.lock(actor):
            state = self.setup()
            sst = state["sections"][section]
            if sst["status"] == "approved":
                raise StudioError("SECTION_APPROVED", f"Section '{section}' is approved. Reopen it with an amendment reason first.")
            cur = state["answers"][section].get(field)
            if cur and cur["status"] == "confirmed" and cur["value"] != value:
                if not reason:
                    raise StudioError("ALREADY_CONFIRMED",
                                      f"{section}.{field} was already confirmed; changing it requires a reason.",
                                      confirmed_value=cur["value"])
                if status != "confirmed":
                    raise StudioError("ALREADY_CONFIRMED", "A confirmed value can only be replaced by another confirmed value.")
            if cur and cur["status"] == "confirmed" and cur["value"] == value:
                return {"unchanged": True, "field": f"{section}.{field}"}
            history = (cur or {}).get("history", [])
            if cur:
                history.append({k: cur[k] for k in ("value", "status", "source", "by", "at")} | ({"change_reason": reason} if reason else {}))
            state["answers"][section][field] = {"value": value, "status": status, "source": source, "by": actor,
                                                "at": now(), "history": history}
            if sst["status"] == "not_started":
                sst["status"] = "in_progress"
            self.ws.save_doc(self.setup_path, state)
            self.ws.audit(actor, "setup.answer", f"{self.id}/{section}.{field}", {"status": status, "source": source})
        return {"saved": f"{section}.{field}", "status": status}

    def confirm(self, section: str, fields: list[str], actor: str) -> dict:
        actor = self.ws.require_role(actor, "producer")
        sec = _section(section)
        with self.ws.lock(actor):
            state = self.setup()
            if state["sections"][section]["status"] == "approved":
                raise StudioError("SECTION_APPROVED", f"Section '{section}' is already approved.")
            done = []
            for fid in fields:
                _field(sec, fid)
                a = state["answers"][section].get(fid)
                if not a:
                    raise StudioError("NO_VALUE", f"{section}.{fid} has no value to confirm.")
                if a["status"] == "proposed":
                    a["history"].append({k: a[k] for k in ("value", "status", "source", "by", "at")})
                    a.update(status="confirmed", by=actor, at=now(), confirmed_from=a["source"])
                    done.append(fid)
            state["sections"][section]["status"] = "in_progress" if state["sections"][section]["status"] == "not_started" else state["sections"][section]["status"]
            self.ws.save_doc(self.setup_path, state)
            self.ws.audit(actor, "setup.confirm", f"{self.id}/{section}", {"fields": done})
        return {"confirmed": done}

    def approve_section(self, section: str, actor: str) -> dict:
        actor = self.ws.require_role(actor, "approver")
        sec = _section(section)
        with self.ws.lock(actor):
            state = self.setup()
            sst = state["sections"][section]
            if sst["status"] == "approved":
                raise StudioError("SECTION_APPROVED", f"Section '{section}' is already approved.")
            blocked = [d for d in sec["depends_on"] if state["sections"][d]["status"] != "approved"]
            if blocked:
                raise StudioError("PREREQUISITE", f"Approve {blocked} before '{section}'.", blocked_by=blocked)
            ans = state["answers"][section]
            problems = []
            for f in sec["fields"]:
                a = ans.get(f["id"])
                if f["classification"] == "optional_input":
                    if a and a["status"] == "proposed":
                        problems.append(f"{f['id']}: proposed value not confirmed")
                    continue
                if not a:
                    problems.append(f"{f['id']}: missing")
                elif a["status"] not in SATISFIED:
                    problems.append(f"{f['id']}: proposed value not confirmed")
            if problems:
                raise StudioError("INCOMPLETE", f"Section '{section}' is not ready.", problems=problems)
            values = {k: v["value"] for k, v in ans.items() if v["status"] in SATISFIED}
            self._cross_check(section, values, state, actor)
            sst.update(status="approved", approved_by=actor, approved_at=now(), approved_hash=sha256_json(values))
            self.ws.save_doc(self.setup_path, state)
            self.ws.audit(actor, "setup.approve_section", f"{self.id}/{section}", {"hash": sst["approved_hash"]})
        return {"approved": section, "hash": sst["approved_hash"]}

    def reopen_section(self, section: str, actor: str, reason: str) -> dict:
        actor = self.ws.require_role(actor, "approver")
        _section(section)
        if not reason:
            raise StudioError("REASON_REQUIRED", "Reopening an approved section requires a reason.")
        with self.ws.lock(actor):
            state = self.setup()
            sst = state["sections"][section]
            if sst["status"] != "approved":
                raise StudioError("NOT_APPROVED", f"Section '{section}' is not approved.")
            sst.setdefault("history", []).append({k: v for k, v in sst.items() if k != "history"})
            sst.update(status="in_progress", reopened_by=actor, reopened_at=now(), reopen_reason=reason)
            # dependants become unapproved too
            invalidated = []
            for other in sections_def():
                if section in _transitive_deps(other["id"]) and state["sections"][other["id"]]["status"] == "approved":
                    o = state["sections"][other["id"]]
                    o.setdefault("history", []).append({k: v for k, v in o.items() if k != "history"})
                    o.update(status="needs_reapproval", reopened_reason=f"upstream '{section}' reopened")
                    invalidated.append(other["id"])
            self.ws.save_doc(self.setup_path, state)
            doc = self.doc()
            if doc["config"]["status"] in ("approved", "pending_approval"):
                doc["config"]["status"] = "amendment_in_progress" if doc["config"]["current_version"] else "none"
                doc["config"]["candidate_version"] = None
                self.ws.save_doc(self.path, doc)
            self.ws.audit(actor, "setup.reopen_section", f"{self.id}/{section}", {"reason": reason, "invalidated": invalidated})
        return {"reopened": section, "needs_reapproval": invalidated}

    def reapprove_section(self, section: str, actor: str) -> dict:
        """Sections invalidated by an upstream change go back through approval."""
        with self.ws.lock(actor):
            state = self.setup()
            if state["sections"][section]["status"] == "needs_reapproval":
                state["sections"][section]["status"] = "in_progress"
                self.ws.save_doc(self.setup_path, state)
        return self.approve_section(section, actor)

    # ---------------- cross checks ----------------
    def _cross_check(self, section: str, v: dict, state: dict, actor: str) -> None:
        members = self.ws.meta["members"]
        def approved_vals(sid):
            return {k: a["value"] for k, a in state["answers"][sid].items() if a["status"] in SATISFIED}
        def need_role(names, role, label):
            bad = [n for n in names if n not in members or (role not in members[n]["roles"] and "admin" not in members[n]["roles"])]
            if bad:
                raise StudioError("CROSS_CHECK", f"{label}: {bad} must be workspace members with the '{role}' role.")
        if section == "audience_education":
            if v["age_min"] > v["age_max"]:
                raise StudioError("CROSS_CHECK", "age_min must be <= age_max")
            need_role([v["educational_reviewer"]], "approver", "educational_reviewer")
        if section in ("characters", "environments", "props"):
            key = {"characters": "roster", "environments": "recurring_environments", "props": "recurring_props"}[section]
            ids = [e["id"] for e in v[key]]
            if len(ids) != len(set(ids)):
                raise StudioError("CROSS_CHECK", f"Duplicate IDs in {key}")
            if section == "characters" and v["anchor_character_id"] not in ids:
                raise StudioError("CROSS_CHECK", "anchor_character_id must be one of the roster IDs")
            from .assets import AssetRegistry
            reg = AssetRegistry(self)
            atype = {"characters": "character", "environments": "environment", "props": "prop"}[section]
            for e in v[key]:
                if not reg.exists(e["id"]):
                    reg.create(e["id"], atype, e["name"], actor, profile={k: x for k, x in e.items() if k not in ("id", "name")},
                               reference_set=v.get("required_reference_set", "standard"))
        if section == "voices":
            roster = {e["id"] for e in approved_vals("characters")["roster"]}
            bad = [p["character_id"] for p in v["voice_profiles"] if p["character_id"] not in roster]
            if bad:
                raise StudioError("CROSS_CHECK", f"Voice profiles reference unknown characters {bad}")
        if section == "animation" and v["preferred_shot_seconds"] > v["max_shot_seconds"]:
            raise StudioError("CROSS_CHECK", "preferred_shot_seconds must be <= max_shot_seconds")
        if section == "quality":
            need_role(v["approvers"], "approver", "approvers")
        if section == "budget":
            need_role(v["spend_authorizers"], "spender", "spend_authorizers")
            units = {u["unit"] for u in v["usage_units"]}
            for lim in v["monthly_limits"] + v.get("episode_limits", []) + v.get("shot_limits", []):
                if lim["unit"] not in units:
                    raise StudioError("CROSS_CHECK", f"Limit uses unit '{lim['unit']}' not declared in usage_units")
        if section == "integration":
            from .capabilities import Capabilities
            providers = {p["provider"] for p in approved_vals("budget")["usage_units"]}
            listed = {p["provider"]: p for p in v["providers"]}
            missing = sorted(providers - set(listed))
            if missing:
                raise StudioError("CROSS_CHECK", f"No integration mode recorded for providers {missing}")
            caps = Capabilities(self)
            for p in listed.values():
                if p["mode"] == "connector" and not caps.is_verified(p["provider"]):
                    raise StudioError("CROSS_CHECK", f"Provider '{p['provider']}' is set to connector mode but its "
                                                     "capabilities are not verified. Verify them or use manual mode.")

    # ---------------- series configuration ----------------
    def compile_config(self, actor: str) -> dict:
        actor = self.ws.require_role(actor, "producer")
        with self.ws.lock(actor):
            state = self.setup()
            pending = [k for k, s in state["sections"].items() if s["status"] != "approved"]
            if pending:
                raise StudioError("INCOMPLETE", "All setup sections must be approved first.", pending=pending)
            doc = self.doc()
            version = len(doc["config"]["versions"]) + 1
            cfg = {"series_id": self.id, "version": version, "compiled_at": now(), "compiled_by": actor,
                   "status": "pending_approval",
                   "setup_hashes": {k: s["approved_hash"] for k, s in state["sections"].items()},
                   "sections": {sid: {k: a["value"] for k, a in ans.items() if a["status"] in SATISFIED}
                                for sid, ans in state["answers"].items()}}
            require_valid(cfg, "series-config", "Series configuration")
            path = self.config_path(version)
            atomic_write_json(path, cfg)
            doc["config"].update(status="pending_approval", candidate_version=version)
            self.ws.save_doc(self.path, doc)
            self.ws.audit(actor, "config.compile", self.id, {"version": version})
        return {"candidate_version": version, "path": str(path), "config": cfg}

    def approve_config(self, actor: str, version: int) -> dict:
        actor = self.ws.require_role(actor, "approver")
        with self.ws.lock(actor):
            doc = self.doc()
            if doc["config"]["status"] != "pending_approval" or doc["config"]["candidate_version"] != version:
                raise StudioError("NOT_PENDING", f"Configuration v{version} is not awaiting approval.",
                                  config=doc["config"])
            path = self.config_path(version)
            cfg = read_json(path)
            cfg.update(status="approved", approved_by=actor, approved_at=now())
            cfg["content_hash"] = sha256_json(cfg["sections"])
            atomic_write_json(path, cfg)
            make_readonly(path)
            doc["config"]["versions"].append({"version": version, "approved_by": actor, "approved_at": cfg["approved_at"],
                                              "content_hash": cfg["content_hash"]})
            doc["config"].update(status="approved", current_version=version, candidate_version=None)
            doc["status"] = "active"
            self.ws.save_doc(self.path, doc)
            self.ws.audit(actor, "config.approve", self.id, {"version": version, "hash": cfg["content_hash"]})
        return {"approved_version": version, "content_hash": cfg["content_hash"]}

    def config_path(self, version: int) -> pathlib.Path:
        return self.dir / "config" / f"series-config.v{version:03d}.json"

    def config(self, version: int | None = None) -> dict:
        doc = self.doc()
        v = version or doc["config"]["current_version"]
        if not v:
            raise StudioError("NO_CONFIG", "No approved series configuration yet; finish the setup wizard.")
        cfg = read_json(self.config_path(v))
        if cfg.get("status") != "approved":
            raise StudioError("NO_CONFIG", f"Configuration v{v} is not approved.")
        if sha256_json(cfg["sections"]) != cfg.get("content_hash"):
            raise StudioError("TAMPERED", f"Configuration v{v} content hash mismatch; restore from backup.")
        return cfg

    def setting(self, section: str, field: str, default=None, version: int | None = None):
        try:
            return self.config(version)["sections"].get(section, {}).get(field, default)
        except StudioError:
            a = self.setup()["answers"].get(section, {}).get(field)
            return a["value"] if a and a["status"] in SATISFIED else default


def derive_required(sec: dict, ans: dict) -> bool:
    return any(f["classification"] == "derived_from_files" and not ans.get(f["id"]) for f in sec["fields"])


def _transitive_deps(sid: str) -> set[str]:
    by = {s["id"]: s for s in sections_def()}
    out, stack = set(), list(by[sid]["depends_on"])
    while stack:
        d = stack.pop()
        if d not in out:
            out.add(d)
            stack.extend(by[d]["depends_on"])
    return out
