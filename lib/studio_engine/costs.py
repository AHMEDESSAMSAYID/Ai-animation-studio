"""Generation attempts, cost ledger, budgets and the paid-execution gate.

No paid generation may be executed unless an attempt was requested, passed
every gate (verified capability, approved inputs, retry policy, budget) and was
authorised by a named spend authoriser. Results can only be recorded against an
authorised attempt. Unknown usage stays `null` and is never summed as zero;
different units are never combined.
"""
from __future__ import annotations

import os
import pathlib

from .assets import AssetRegistry
from .capabilities import Capabilities
from .util import (StudioError, append_jsonl, atomic_write_json, check_actor, make_readonly, month_key, now,
                   read_json, read_jsonl, sha256_file, sha256_json)

PURPOSES = ("asset_reference", "keyframe", "video", "audio", "capability_test")
OPEN = ("requested", "authorized", "executing")
FAILURE_CATEGORIES = ("provider_error", "timeout", "content_policy", "invalid_output", "quality_reject",
                      "identity_drift", "motion_defect", "continuity_defect", "other")


class Ledger:
    def __init__(self, series):
        self.series = series
        self.ws = series.ws
        self.dir = series.dir / "ledger"
        self.att_dir = self.dir / "attempts"
        self.events = self.dir / "events.jsonl"

    # ---------------- storage ----------------
    def get(self, att_id: str) -> dict:
        p = self.att_dir / f"{att_id}.json"
        if not p.exists():
            raise StudioError("NO_ATTEMPT", f"Attempt {att_id} not found.")
        return read_json(p)

    def list(self, **flt) -> list[dict]:
        out = [read_json(p) for p in sorted(self.att_dir.glob("*.json"))] if self.att_dir.exists() else []
        for k, v in flt.items():
            if v is not None:
                out = [a for a in out if a.get(k) == v]
        return out

    def _save(self, a: dict, new: bool = False) -> None:
        self.ws.save_doc(self.att_dir / f"{a['id']}.json", a, new=new)

    def _event(self, actor: str, kind: str, a: dict, **extra) -> None:
        append_jsonl(self.events, {"at": now(), "actor": actor, "event": kind, "attempt": a["id"],
                                   "provider": a["provider"], "unit": a["unit"], **extra})

    def _new_id(self) -> str:
        n = len(list(self.att_dir.glob("*.json"))) + 1 if self.att_dir.exists() else 1
        return f"ATT-{now()[:10].replace('-', '')}-{n:05d}"

    # ---------------- request ----------------
    def request(self, actor: str, *, provider: str, model: str | None, purpose: str, target: dict,
                prompt: str | None, input_refs: list[str] | None, estimated_usage: float | None, unit: str,
                diagnosis: str | None = None, change: str | None = None, replace_approved_reason: str | None = None) -> dict:
        actor = self.ws.require_role(actor, "producer")
        if purpose not in PURPOSES:
            raise StudioError("INVALID_VALUE", f"purpose must be one of {PURPOSES}")
        with self.ws.lock(actor):
            att = {"id": self._new_id(), "provider": provider, "model": model, "purpose": purpose, "target": target,
                   "episode": target.get("episode"), "scene": target.get("scene"), "shot": target.get("shot"),
                   "input_refs": input_refs or [], "prompt": prompt, "prompt_hash": sha256_json(prompt) if prompt else None,
                   "estimated_usage": estimated_usage, "actual_usage": None, "unit": unit,
                   "diagnosis": diagnosis, "change_from_previous": change, "replace_approved_reason": replace_approved_reason,
                   "requested_by": actor, "requested_at": now(), "month": month_key(), "result": None,
                   "failure_reason": None, "failure_category": None, "output": None, "approval_status": None}
            checks = self._gate(att)
            att["gate"] = {"checks": checks, "evaluated_at": now()}
            blocking = [c for c in checks if not c["ok"]]
            att["status"] = "blocked" if blocking else "requested"
            self.att_dir.mkdir(parents=True, exist_ok=True)
            self._save(att, new=True)
            self._event(actor, "request", att, status=att["status"], estimated=estimated_usage)
            self.ws.audit(actor, "attempt.request", att["id"], {"status": att["status"]})
        if blocking:
            raise StudioError("GATE_BLOCKED", "Generation request blocked: " + "; ".join(c["detail"] for c in blocking),
                              attempt=att["id"], checks=checks)
        return att

    def _gate(self, att: dict, *, accept_unknown: bool = False, retry_override: bool = False,
              authorizing: bool = False) -> list[dict]:
        checks: list[dict] = []
        def add(name, ok, detail):
            checks.append({"check": name, "ok": bool(ok), "detail": detail})
        series = self.series
        cfg = self._cfg(att["purpose"])
        test_mode = bool(cfg["integration"].get("test_mode")) or os.environ.get("STUDIO_TEST_MODE") == "1"
        # 1. capability
        caps = Capabilities(series).get(att["provider"])
        if att["provider"] == "mock":
            add("capability", test_mode, "mock provider allowed only in test mode")
        elif not caps:
            add("capability", False, f"no capabilities recorded for provider '{att['provider']}'")
        elif caps["mode"] == "connector" and not caps.get("verified"):
            add("capability", False, f"connector for '{att['provider']}' not verified")
        else:
            add("capability", True, f"{caps['mode']} mode" + (" (verified)" if caps.get("verified") else " (manual handoff)" if caps["mode"] == "manual" else " (not verified yet)"))
            cu = caps["checks"].get("usage_unit")
            if cu and cu != att["unit"]:
                add("unit", False, f"unit '{att['unit']}' differs from provider unit '{cu}'")
        att["mode"] = "mock" if att["provider"] == "mock" else (caps or {}).get("mode", "unknown")
        # 1b. real generation needs a provider proven by a real, authorised test (capability_test)
        if att["provider"] != "mock" and att["purpose"] != "capability_test" and caps:
            from .readiness import Readiness
            excepted = f"tool:{att['provider']}" in Readiness(series).doc()["exceptions"]
            add("provider_verified", caps.get("verified") or excepted,
                f"'{att['provider']}' verified by a real test" if caps.get("verified") else
                f"'{att['provider']}' used under a recorded exception" if excepted else
                f"'{att['provider']}' has not been verified by a real test: run a capability_test attempt, then "
                "capability verify (prepared prompts alone are not generated outputs)")
        # 2. unit declared in budget
        declared = {(u["provider"], u["unit"]) for u in cfg["budget"]["usage_units"]}
        if att["provider"] != "mock":
            add("unit_declared", (att["provider"], att["unit"]) in declared,
                f"unit '{att['unit']}' for '{att['provider']}' declared in budget" if (att["provider"], att["unit"]) in declared
                else f"unit '{att['unit']}' for '{att['provider']}' is not declared in the approved budget")
        # 3. inputs approved
        ok, detail, target_key = self._inputs_ok(att)
        add("inputs_approved", ok, detail)
        att["target_key"] = target_key
        # 4. retry policy
        limit = int(cfg["quality"].get("retry_limit", 3))
        prior = [a for a in self.list() if a.get("target_key") == target_key and a["id"] != att["id"]
                 and a["status"] in ("succeeded", "failed") and not a.get("retry_reset")]
        att["attempt_number"] = len(prior) + 1
        if len(prior) >= limit and not retry_override:
            add("retry_limit", False, f"{len(prior)} attempts already made (limit {limit}): escalate, simplify or split the shot")
        else:
            add("retry_limit", True, f"attempt {len(prior) + 1} of {limit}")
        last = prior[-1] if prior else None
        if last and (last["status"] == "failed" or last.get("approval_status") == "rejected"):
            add("diagnosis", bool(att.get("diagnosis") and att.get("change_from_previous")),
                "previous attempt failed: diagnosis and planned change recorded" if att.get("diagnosis") and att.get("change_from_previous")
                else "previous attempt failed or was rejected: record a diagnosis and what will change before retrying")
        # 5. budget
        for b in self.budgets_for(att, cfg):
            st = self.budget_state(b)
            if att["estimated_usage"] is None:
                policy = cfg["budget"].get("unknown_cost_policy", "require_explicit_acceptance")
                add(f"budget:{b['scope']}", policy != "block" and (accept_unknown or not authorizing),
                    "estimated cost unknown: blocked by policy" if policy == "block" else
                    ("unknown cost explicitly accepted" if accept_unknown else "estimated cost unknown: needs explicit acceptance at authorisation"))
            else:
                after = st["committed"] + att["estimated_usage"]
                add(f"budget:{b['scope']}", after <= b["limit"],
                    f"{b['scope']}: {after:g}/{b['limit']:g} {b['unit']}" + ("" if after <= b["limit"] else " exceeds limit"))
        if att["provider"] != "mock" and not any(c["check"].startswith("budget:monthly") for c in checks):
            add("budget:monthly", False, f"no approved monthly budget for unit '{att['unit']}'")
        return checks

    def _cfg(self, purpose: str) -> dict:
        """Approved configuration. A capability test may run before the configuration is approved (during the
        integration section), using the already-approved budget and quality sections."""
        try:
            return self.series.config()["sections"]
        except StudioError as e:
            if e.code != "NO_CONFIG" or purpose != "capability_test":
                raise
        state = self.series.setup()
        need = [k for k in ("budget", "quality") if state["sections"][k]["status"] != "approved"]
        if need:
            raise StudioError("PREREQUISITE", f"Approve setup sections {need} before running a capability test.")
        from .series import SATISFIED
        sec = lambda k: {f: a["value"] for f, a in state["answers"][k].items() if a["status"] in SATISFIED}
        return {"budget": sec("budget"), "quality": sec("quality"), "integration": sec("integration")}

    def _inputs_ok(self, att: dict) -> tuple[bool, str, str]:
        t = att["target"]
        if att["purpose"] == "capability_test":
            for r in att["input_refs"]:
                AssetRegistry(self.series).resolve_ref(r, require_approved=False)
            return True, "capability test (no production target)", f"captest:{att['provider']}"
        reg = AssetRegistry(self.series)
        try:
            for r in att["input_refs"]:
                if "/keyframe@v" in r:
                    continue
                reg.resolve_ref(r)
            if att["purpose"] == "asset_reference":
                a = reg.get(t["asset"])
                slot = a["slots"].get(t["slot"])
                if slot is None:
                    return False, f"{t['asset']} has no slot {t['slot']}", ""
                key = f"asset:{t['asset']}/{t['slot']}"
                if t["slot"] != "master" and not a["slots"]["master"]["approved_version"]:
                    return False, "master reference must be approved before derivative references", key
                if a["profile_status"] != "approved" and t["slot"] == "master":
                    return False, "character profile must be approved before generating its master", key
                if slot["approved_version"] and not att.get("replace_approved_reason"):
                    return False, f"{t['asset']}/{t['slot']} already has an approved version; do not regenerate it", key
                return True, "asset inputs approved", key
            from .episodes import Episode
            from .shots import Shots
            ep = Episode(self.series, t["episode"])
            doc = ep.doc()
            sh = Shots(ep).get(t["shot"])
            key = f"shot:{t['episode']}/{t['shot']}/{att['purpose']}"
            if sh["status"] != "active" or doc["stages"]["shot_list"]["status"] != "approved":
                return False, "shot card must be active in an approved shot list", key
            if att["purpose"] == "keyframe":
                if doc["stages"]["keyframes"]["status"] == "locked":
                    return False, "keyframes stage not open (approve storyboard and animatic first)", key
                if sh["outputs"]["keyframe"]["status"] == "approved":
                    return False, "keyframe already approved; revise it first if a new one is needed", key
            if att["purpose"] == "video":
                if sh["outputs"]["keyframe"]["status"] != "approved":
                    return False, "keyframe must be approved before video generation", key
                if sh["outputs"]["video"]["status"] == "approved":
                    return False, "clip already approved; revise it first if a new one is needed", key
            return True, "shot inputs approved", key
        except StudioError as e:
            return False, e.message, ""

    # ---------------- budgets ----------------
    def budgets_for(self, att: dict, cfg: dict) -> list[dict]:
        b = cfg["budget"]
        out = []
        for lim in b["monthly_limits"]:
            if lim["unit"] == att["unit"] and lim.get("provider") in (None, att["provider"]):
                out.append({"scope": f"monthly:{att['month']}", "unit": lim["unit"], "limit": lim["limit"],
                            "provider": lim.get("provider"), "month": att["month"]})
        if att.get("episode"):
            for lim in b.get("episode_limits", []):
                if lim["unit"] == att["unit"]:
                    out.append({"scope": f"episode:{att['episode']}", "unit": lim["unit"], "limit": lim["limit"],
                                "episode": att["episode"]})
        if att.get("shot"):
            for lim in b.get("shot_limits", []):
                if lim["unit"] == att["unit"]:
                    out.append({"scope": f"shot:{att['episode']}/{att['shot']}", "unit": lim["unit"], "limit": lim["limit"],
                                "episode": att["episode"], "shot": att["shot"]})
        return out

    def budget_state(self, b: dict) -> dict:
        rows = [a for a in self.list() if a["unit"] == b["unit"] and a["status"] not in ("blocked", "cancelled", "requested")]
        if "month" in b:
            rows = [a for a in rows if a["month"] == b["month"] and (b.get("provider") in (None, a["provider"]))]
        if "episode" in b:
            rows = [a for a in rows if a.get("episode") == b["episode"]]
        if "shot" in b:
            rows = [a for a in rows if a.get("shot") == b["shot"]]
        actual = sum(a["actual_usage"] for a in rows if a["actual_usage"] is not None)
        reserved = sum(a["estimated_usage"] or 0 for a in rows if a["status"] in ("authorized", "executing"))
        unknown = [a["id"] for a in rows if (a["status"] in ("succeeded", "failed") and a["actual_usage"] is None)
                   or (a["status"] in ("authorized", "executing") and a["estimated_usage"] is None)]
        committed = actual + reserved
        return {"scope": b["scope"], "unit": b["unit"], "limit": b["limit"], "actual_known": actual, "reserved": reserved,
                "committed": committed, "remaining": b["limit"] - committed, "unknown_cost_attempts": unknown,
                "remaining_is_upper_bound": bool(unknown)}

    # ---------------- authorize / execute / record ----------------
    def authorize(self, att_id: str, actor: str, *, accept_unknown_cost: bool = False,
                  override_retry_limit_reason: str | None = None) -> dict:
        actor = self.ws.require_role(actor, "spender")
        cfg = self._cfg(self.get(att_id)["purpose"])
        if actor not in cfg["budget"]["spend_authorizers"]:
            raise StudioError("FORBIDDEN", f"'{actor}' is not an approved spend authoriser for this series.")
        with self.ws.lock(actor):
            att = self.get(att_id)
            if att["status"] not in ("requested", "blocked"):
                raise StudioError("INVALID_TRANSITION", f"Attempt {att_id} is '{att['status']}'.")
            if override_retry_limit_reason:
                self.ws.require_role(actor, "approver")
            checks = self._gate(att, accept_unknown=accept_unknown_cost, retry_override=bool(override_retry_limit_reason),
                                authorizing=True)
            att["gate"] = {"checks": checks, "evaluated_at": now()}
            blocking = [c for c in checks if not c["ok"]]
            if blocking:
                att["status"] = "blocked"
                self._save(att)
                raise StudioError("GATE_BLOCKED", "Authorisation refused: " + "; ".join(c["detail"] for c in blocking),
                                  checks=checks)
            att.update(status="authorized", authorization={"by": actor, "at": now(),
                                                           "accept_unknown_cost": accept_unknown_cost,
                                                           "retry_override": override_retry_limit_reason})
            self._save(att)
            self._event(actor, "authorize", att, estimated=att["estimated_usage"])
            self.ws.audit(actor, "attempt.authorize", att_id)
        return att

    def record_result(self, att_id: str, actor: str, *, result: str, output_file: str | None = None,
                      actual_usage: float | None = None, unit: str | None = None, failure_reason: str | None = None,
                      failure_category: str | None = None, provider_job_id: str | None = None) -> dict:
        actor = check_actor(actor, human=False)
        if result not in ("succeeded", "failed"):
            raise StudioError("INVALID_VALUE", "result must be succeeded or failed")
        att = self.get(att_id)
        if att["status"] not in ("authorized", "executing"):
            raise StudioError("NOT_AUTHORIZED", f"Attempt {att_id} is '{att['status']}'. Results can only be recorded "
                                                "for authorised attempts; nothing may be generated without authorisation.")
        if unit and unit != att["unit"]:
            raise StudioError("UNIT_MISMATCH", f"Usage reported in '{unit}' but attempt is in '{att['unit']}'. "
                                               "Units are never converted or combined.")
        if actual_usage is not None and actual_usage < 0:
            raise StudioError("INVALID_VALUE", "actual usage cannot be negative")
        if result == "failed" and not failure_reason:
            raise StudioError("REASON_REQUIRED", "Describe the failure so it can be diagnosed before any retry.")
        if failure_category and failure_category not in FAILURE_CATEGORIES:
            raise StudioError("INVALID_VALUE", f"failure_category must be one of {FAILURE_CATEGORIES}")
        output = None
        if result == "succeeded":
            if not output_file:
                raise StudioError("OUTPUT_REQUIRED", "A succeeded attempt must provide the generated file.")
            output = self._register_output(att, output_file, actor)
        with self.ws.lock(actor):
            att = self.get(att_id)
            att.update(status=result, result=result, actual_usage=actual_usage, failure_reason=failure_reason,
                       failure_category=failure_category, output=output, provider_job_id=provider_job_id,
                       completed_at=now(), recorded_by=actor,
                       usage_known=actual_usage is not None)
            self._save(att)
            self._event(actor, "result", att, result=result, actual=actual_usage)
            self.ws.audit(actor, "attempt.result", att_id, {"result": result, "actual": actual_usage})
        return att

    def _register_output(self, att: dict, file: str, actor: str) -> dict:
        t = att["target"]
        mock = att["provider"] == "mock"
        if att["purpose"] == "asset_reference":
            rec = AssetRegistry(self.series).add_version(t["asset"], t["slot"], file, actor, origin="generated",
                                                         attempt_id=att["id"], mock=mock,
                                                         change_kind=t.get("change_kind", "initial"))
            return {"kind": "asset", "ref": f"{t['asset']}/{t['slot']}@v{rec['version']}", "qc": rec["technical_qc"]["status"]}
        if att["purpose"] in ("keyframe", "video"):
            from .episodes import Episode
            from .shots import Shots
            rec = Shots(Episode(self.series, t["episode"])).add_output(t["shot"], att["purpose"], file, actor,
                                                                        attempt_id=att["id"], mock=mock)
            return {"kind": att["purpose"], "shot": t["shot"], "version": rec["version"], "qc": rec["technical_qc"]["status"]}
        if att["purpose"] == "capability_test":
            from .media import inspect_image
            src = pathlib.Path(file).expanduser().resolve()
            if not src.exists() or src.stat().st_size == 0:
                raise StudioError("OUTPUT_REQUIRED", "The capability test must return the real generated file.")
            dest = self.series.dir / "media" / "capability_tests" / f"{att['id']}{src.suffix.lower()}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            import shutil
            shutil.copy2(src, dest)
            make_readonly(dest)
            info = {}
            if src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                try:
                    ii = inspect_image(dest)
                    info = {k: ii.get(k) for k in ("format", "width", "height", "integrity")}
                except StudioError:
                    info = {"integrity": "unreadable"}
            return {"kind": "capability_test", "file": str(dest.relative_to(self.ws.root)), "sha256": sha256_file(dest),
                    **info}
        return {"kind": "file", "path": str(pathlib.Path(file).resolve())}

    def mark_output_decision(self, att_id: str, decision: str, actor: str) -> dict:
        with self.ws.lock(actor):
            att = self.get(att_id)
            att["approval_status"] = decision
            self._save(att)
        return att

    def cancel(self, att_id: str, actor: str, reason: str) -> dict:
        actor = self.ws.require_role(actor, "producer")
        with self.ws.lock(actor):
            att = self.get(att_id)
            if att["status"] not in ("requested", "blocked", "authorized"):
                raise StudioError("INVALID_TRANSITION", f"Attempt {att_id} is '{att['status']}' and cannot be cancelled.")
            att.update(status="cancelled", cancel_reason=reason, cancelled_by=actor, cancelled_at=now())
            self._save(att)
            self._event(actor, "cancel", att)
        return att

    def reset_retries(self, target_key: str, actor: str, reason: str) -> int:
        """After an escalation decision (simplify/split), start a fresh retry budget for a target."""
        actor = self.ws.require_role(actor, "approver")
        n = 0
        with self.ws.lock(actor):
            for a in self.list():
                if a.get("target_key") == target_key and not a.get("retry_reset"):
                    a["retry_reset"] = {"by": actor, "at": now(), "reason": reason}
                    self._save(a)
                    n += 1
        return n

    # ---------------- reports ----------------
    def report(self, episode: str | None = None, month: str | None = None) -> dict:
        rows = [a for a in self.list() if a["status"] not in ("blocked", "cancelled", "requested")]
        if episode:
            rows = [a for a in rows if a.get("episode") == episode]
        if month:
            rows = [a for a in rows if a["month"] == month]
        groups: dict = {}
        for a in rows:
            g = groups.setdefault(f"{a['provider']}|{a['unit']}", {"provider": a["provider"], "unit": a["unit"],
                                                                   "attempts": 0, "succeeded": 0, "failed": 0,
                                                                   "estimated_known": 0.0, "estimated_unknown": 0,
                                                                   "actual_known": 0.0, "actual_unknown": 0})
            g["attempts"] += 1
            g["succeeded"] += a["status"] == "succeeded"
            g["failed"] += a["status"] == "failed"
            if a["estimated_usage"] is None:
                g["estimated_unknown"] += 1
            else:
                g["estimated_known"] += a["estimated_usage"]
            if a["status"] in ("succeeded", "failed"):
                if a["actual_usage"] is None:
                    g["actual_unknown"] += 1
                else:
                    g["actual_known"] += a["actual_usage"]
        for g in groups.values():
            g["actual_total"] = g["actual_known"] if g["actual_unknown"] == 0 else None
            g["note"] = "complete" if g["actual_unknown"] == 0 else f"{g['actual_unknown']} attempts with unknown usage — total unknown"
        cfg = self.series.config()["sections"]
        m = month or month_key()
        budgets = []
        for lim in cfg["budget"]["monthly_limits"]:
            budgets.append(self.budget_state({"scope": f"monthly:{m}", "unit": lim["unit"], "limit": lim["limit"],
                                              "provider": lim.get("provider"), "month": m}))
        if episode:
            for lim in cfg["budget"].get("episode_limits", []):
                budgets.append(self.budget_state({"scope": f"episode:{episode}", "unit": lim["unit"],
                                                  "limit": lim["limit"], "episode": episode}))
        return {"by_provider_unit": list(groups.values()), "budgets": budgets,
                "note": "Totals are per unit; different units are never combined. Unknown usage is not counted as zero."}
