"""Foundation phases and the Production Readiness Gate.

The foundation of a series has three phases:

* Phase A - Series Configuration: the 12 setup sections, compiled and approved.
* Phase B - Asset Library Production: every recurring character, environment
  and prop gets real, approved visual outputs (master, full reference set,
  contact sheet), characters get approved relative heights, and the scale
  chart, character lineup and registries (colour bible, material, lighting and
  proportion guides) are built from approved data and approved by a person.
  Production tools must be verified by a real test.
* Phase C - Production Readiness Gate: the engine re-checks that every
  required output actually exists, is approved and is still current (hashes,
  identity versions, fingerprints). A named approver signs the gate. Episodes
  cannot be created before that, nor while any check has regressed.

Recorded text or an approved configuration never satisfies a visual check:
each check looks at approved files, versions and fingerprints.

Exceptions are explicit: an admin records an exception for one check with a
reason. Some checks can never be excepted (approved configuration, file
integrity, approved profile, approved master).
"""
from __future__ import annotations

from .assets import AssetRegistry, requirements
from .util import StudioError, now, read_json, sha256_file, sha256_json

PHASES = {
    "A": {"id": "series_configuration", "label_ar": "المرحلة A — إعداد المسلسل",
          "label_en": "Phase A - Series Configuration"},
    "B": {"id": "asset_library", "label_ar": "المرحلة B — إنتاج مكتبة الأصول",
          "label_en": "Phase B - Asset Library Production"},
    "C": {"id": "production_readiness", "label_ar": "المرحلة C — بوابة الجاهزية للإنتاج",
          "label_en": "Phase C - Production Readiness Gate"},
    "P": {"id": "production", "label_ar": "إنتاج الحلقات", "label_en": "Episode production"},
}

NON_EXCEPTABLE_SUFFIXES = (":integrity", ":profile", ":master", ":registered")
NON_EXCEPTABLE = {"config.approved"}
GENERATION_KINDS = ("image", "video", "audio", "voice", "other")
ROSTERS = (("characters", "roster", "character"),
           ("environments", "recurring_environments", "environment"),
           ("props", "recurring_props", "prop"))
SKILL = {"character": "character-management", "environment": "environment-management", "prop": "prop-management"}


def exceptable(check_id: str) -> bool:
    return check_id not in NON_EXCEPTABLE and not check_id.endswith(NON_EXCEPTABLE_SUFFIXES)


# ---------------------------------------------------------------- fingerprints
def scale_fingerprint(scale_doc: dict, ids: list[str]) -> str:
    entries = scale_doc.get("entries", {})
    return sha256_json({i: {k: entries.get(i, {}).get(k) for k in ("status", "relative_height_units", "derived_units")}
                        | {"ref": (entries.get(i, {}).get("measurement") or {}).get("ref")} for i in sorted(ids)})


def registry_fingerprint(series) -> str:
    """Everything the registries are built from. A change makes the approved registries stale."""
    from .scale import ScaleRegistry
    reg = AssetRegistry(series)
    assets = {}
    for a in reg.list():
        assets[a["id"]] = {"master": a["slots"].get("master", {}).get("approved_version"),
                           "identity": a["identity"]["version"], "profile_status": a["profile_status"],
                           "profile": {k: a["profile"].get(k) for k in
                                       ("primary_colors", "secondary_colors", "colors", "materials", "lighting_conditions")}}
    sc = ScaleRegistry(series).doc()
    return sha256_json({"assets": assets, "scale": scale_fingerprint(sc, sorted(sc.get("entries", {}))),
                        "rendering": series.setting("visual_direction", "rendering_conventions")})


def approved_items(a: dict) -> list[str]:
    return sorted(f"{a['id']}/{n}@v{s['approved_version']}" for n, s in a["slots"].items() if s["approved_version"])


# ---------------------------------------------------------------- readiness
class Readiness:
    def __init__(self, series):
        self.series = series
        self.ws = series.ws
        self.path = series.dir / "readiness.json"

    def doc(self) -> dict:
        return read_json(self.path, default={"exceptions": {}, "history": [], "approval": None})

    def _save(self, d: dict) -> None:
        self.ws.save_doc(self.path, d, new=not self.path.exists())

    # ---------- evaluation ----------
    def roster(self) -> list[tuple[str, str, str]]:
        """(asset_id, name, type) for every recurring asset in the approved setup."""
        out = []
        for section, field, atype in ROSTERS:
            for e in self.series.setting(section, field) or []:
                out.append((e["id"], e.get("name", e["id"]), atype))
        return out

    def evaluate(self) -> dict:
        from .capabilities import Capabilities, templates
        from .scale import ScaleRegistry
        s = self.series
        d = self.doc()
        exc = d["exceptions"]
        checks: list[dict] = []

        def add(cid, group, label_ar, ok, detail, *, skill="studio", action=None, blocked_by=None, waived=None):
            c = {"id": cid, "group": group, "label_ar": label_ar, "ok": bool(ok), "detail": detail, "skill": skill,
                 "action": action, "blocked_by": [b for b in (blocked_by or []) if b]}
            if ok:
                c["status"] = "waived" if waived else "done"
                if waived:
                    c["exception"] = waived
            elif cid in exc:
                c.update(status="excepted", ok=True, exception=exc[cid])
            else:
                c["status"] = "missing"
            c["exceptable"] = exceptable(cid)
            checks.append(c)
            return c

        cfg_ok = bool(s.doc()["config"]["current_version"])
        add("config.approved", "config", "اعتماد إعدادات المسلسل (المرحلة A)", cfg_ok,
            "series configuration approved" if cfg_ok else "finish Phase A: approve all 12 sections and the configuration",
            skill="setup-wizard", action="setup next / setup compile / setup approve-config")

        # tools: every generation provider recorded for the series must be verified by a real test
        caps = Capabilities(s)
        tpl = templates()
        image_tool = None
        for p in s.setting("integration", "providers") or []:
            prov = p["provider"]
            if prov == "mock":
                continue
            kind = tpl.get(prov, {}).get("kind", "other")
            rec = caps.get(prov)
            ok = bool(rec and rec.get("verified"))
            detail = (f"{prov}: verified ({rec['mode']})" if ok else
                      f"{prov}: not recorded" if not rec else f"{prov}: recorded in {rec['mode']} mode, not verified by a real test")
            c = add(f"tool:{prov}", "tools", f"التحقق الفعلي من أداة {tpl.get(prov, {}).get('label_ar', prov)}", ok, detail,
                    skill="tool-integration",
                    action=f"capability record → attempt request --purpose capability_test --provider {prov} → "
                           f"authorise → run → attempt result → capability verify --provider {prov}")
            if kind == "image" and image_tool is None:
                image_tool = c["id"]
        ff = caps.get("ffmpeg")
        add("tool:ffmpeg", "tools", "التحقق من FFmpeg/FFprobe", bool(ff and ff.get("verified")),
            "ffmpeg verified" if ff and ff.get("verified") else "run capability detect-local (install FFmpeg first)",
            skill="tool-integration", action="capability detect-local")

        reg = AssetRegistry(s)
        sheets = read_json(s.dir / "registries" / "sheets" / "index.json", default={"assets": {}})
        char_ids = []
        for aid, name, atype in self.roster():
            label = f"{name} ({aid})"
            skill = SKILL[atype]
            if not reg.exists(aid):
                add(f"asset:{aid}:registered", atype, f"{label}: تسجيل الأصل", False,
                    "not registered (approve its setup section)", skill="setup-wizard")
                continue
            a = reg.get(aid)
            if atype == "character":
                char_ids.append(aid)
            reg_id = add(f"asset:{aid}:registered", atype, f"{label}: تسجيل الأصل", True, "registered")["id"]
            probs = reg.verify(aid)
            add(f"asset:{aid}:integrity", atype, f"{label}: سلامة الملفات", not probs,
                "all files match their hashes" if not probs else f"{len(probs)} file(s) missing or modified: restore from backup",
                skill="data-management", action="asset verify / backup restore")
            add(f"asset:{aid}:sources", atype, f"{label}: استيراد الصور الأصلية الموجودة", bool(a["sources"]),
                f"{len(a['sources'])} source file(s) imported" if a["sources"] else
                "no existing image imported (import originals, or record an exception if none exist)",
                skill=skill, action=f"asset import-source --asset {aid} --file F", blocked_by=[reg_id])
            pm = reg.profile_missing(a)
            prof_ok = a["profile_status"] == "approved" and not pm
            prof = add(f"asset:{aid}:profile", atype, f"{label}: الملف التعريفي المعتمد", prof_ok,
                       "profile approved" if prof_ok else (f"profile missing {pm}" if pm else "profile not approved"),
                       skill=skill, action=f"asset profile --asset {aid} --file profile.json → asset approve-profile")
            m = a["slots"]["master"]
            master_ok = bool(m["approved_version"]) and m["status"] == "approved"
            master = add(f"asset:{aid}:master", atype, f"{label}: المرجع الرئيسي Master", master_ok,
                         f"master v{m['approved_version']} approved (identity v{a['identity']['version']})" if master_ok
                         else "master not approved", skill=skill,
                         action=f"asset add-version --asset {aid} --slot master (source_reference/cosmetic) → asset approve",
                         blocked_by=[prof["id"] if not prof_ok else None])
            for slot, sd in a["slots"].items():
                if slot == "master" or (not sd["required"] and sd["status"] != "waived"):
                    continue
                stale = any(v["status"] == "needs_review" for v in sd["versions"])
                ok = sd["status"] in ("approved", "waived") and not stale
                waived = ({"by": sd.get("waived_by"), "reason": sd.get("waived_reason"), "kind": "slot_waiver"}
                          if sd["status"] == "waived" else None)
                lab = requirements()["labels_ar"].get(slot, slot)
                detail = (f"approved v{sd['approved_version']}" if sd["status"] == "approved" and not stale else
                          "waived: " + str(sd.get("waived_reason")) if sd["status"] == "waived" else
                          "needs re-review after an identity change" if stale else
                          f"candidate(s) awaiting review: {[v['version'] for v in sd['versions'] if v['status'] == 'candidate']}"
                          if sd["status"] == "candidate" else "missing")
                add(f"asset:{aid}:ref:{slot}", atype, f"{label}: {lab}", ok, detail, skill="image-production",
                    action=f"attempt request --purpose asset_reference --asset {aid} --slot {slot} (from the approved master)",
                    blocked_by=[master["id"] if not master_ok else None, image_tool], waived=waived)
            cur = approved_items(a)
            latest = (sheets["assets"].get(aid) or [None])[-1]
            sheet_ok = bool(latest) and latest["items"] == cur and bool(cur) and self._files_ok(latest)
            add(f"asset:{aid}:sheet", atype, f"{label}: اللوحة المجمعة Contact Sheet", sheet_ok,
                "contact sheet matches the current approved references" if sheet_ok else
                ("contact sheet out of date" if latest else "no contact sheet yet"),
                skill=skill, action=f"asset sheet --asset {aid}", blocked_by=[master["id"] if not master_ok else None])

        # scale, chart, lineup, registries
        sreg = ScaleRegistry(s)
        sdoc = sreg.doc()
        for aid in char_ids:
            e = sdoc.get("entries", {}).get(aid, {})
            add(f"scale:{aid}", "scale", f"{aid}: الطول النسبي المعتمد", e.get("status") == "approved",
                f"{e.get('relative_height_units')} units approved" if e.get("status") == "approved" else
                f"scale entry {e.get('status', 'missing')}", skill="character-management",
                action=f"scale measure --asset {aid} → scale set → scale approve",
                blocked_by=[f"asset:{aid}:master"])
        if char_ids:
            fp = scale_fingerprint(sdoc, char_ids)
            for kind, cid, lab, act in (("chart", "scale.chart", "مخطط الأطوال Character Scale Chart", "scale chart"),
                                        ("lineup", "scale.lineup", "صف الشخصيات Character Lineup", "scale lineup --slot view.front_3q")):
                charts = [c for c in sdoc.get("charts", []) if c.get("kind", "chart") == kind]
                good = [c for c in charts if c.get("status") == "approved" and c.get("fingerprint") == fp
                        and sorted(c.get("includes", [])) == sorted(char_ids) and self._files_ok(c)]
                add(cid, "scale", lab, bool(good),
                    f"approved v{good[-1]['version']} is current" if good else
                    ("latest version is not approved or is out of date" if charts else "not created yet"),
                    skill="character-management", action=f"{act} → scale approve-chart --ver N",
                    blocked_by=[f"scale:{i}" for i in char_ids])
        rindex = read_json(s.dir / "registries" / "registries.json", default={"versions": []})
        rfp = registry_fingerprint(s)
        good = [v for v in rindex["versions"] if v.get("status") == "approved" and v.get("fingerprint") == rfp
                and self._files_ok(v)]
        add("registries", "registries", "Color Bible + Material Guide + Lighting Guide + Proportion Guide", bool(good),
            f"approved v{good[-1]['version']} is current" if good else
            ("built but not approved, or built from older data" if rindex["versions"] else "not built yet"),
            skill="character-management", action="registry build → registry approve --ver N",
            blocked_by=[f"scale:{i}" for i in char_ids] + [f"asset:{aid}:master" for aid, _, _ in self.roster()])

        ok_ids = {c["id"] for c in checks if c["ok"]}
        for c in checks:
            c["blocked_by"] = [b for b in c["blocked_by"] if b not in ok_ids]
        missing = [c for c in checks if not c["ok"]]
        excepted = [c for c in checks if c["status"] in ("excepted", "waived")]
        appr = d.get("approval")
        # the signed state: every check's status plus every exception/waiver (who, when, why)
        state = {"status": {c["id"]: c["status"] for c in checks},
                 "exceptions": {c["id"]: c["exception"] for c in excepted}}
        return {"checks": checks, "all_ok": not missing,
                "summary": {"total": len(checks), "done": sum(c["status"] == "done" for c in checks),
                            "excepted": len(excepted), "missing": len(missing)},
                "missing": [c["id"] for c in missing], "exceptions": [{"check": c["id"], **c["exception"]} for c in excepted],
                "next": self._next(missing), "approval": appr,
                "approval_current": bool(appr) and not missing and appr.get("state_hash") == sha256_json(state),
                "state_hash": sha256_json(state)}

    def _files_ok(self, rec: dict) -> bool:
        for rel, sha in (rec.get("file_hashes") or {}).items():
            p = self.ws.root / rel
            if not p.exists() or sha256_file(p) != sha:
                return False
        return True

    @staticmethod
    def _next(missing: list[dict]) -> dict | None:
        for c in missing:
            if not c["blocked_by"]:
                return {k: c[k] for k in ("id", "label_ar", "detail", "skill", "action")}
        return {k: missing[0][k] for k in ("id", "label_ar", "detail", "skill", "action", "blocked_by")} if missing else None

    def phase(self) -> dict:
        """Current foundation phase with done/missing outputs."""
        s = self.series
        if not s.doc()["config"]["current_version"]:
            nx = s.setup_next()
            done = [x["section"] for x in nx["sections"] if x["status"] == "approved"]
            todo = [x["section"] for x in nx["sections"] if x["status"] != "approved"]
            cfg = s.doc()["config"]
            return {"code": "A", **PHASES["A"], "completed": done, "missing": todo or [f"config v{cfg.get('candidate_version')} approval"
                                                                                     if cfg["status"] == "pending_approval" else "setup compile"]}
        ev = self.evaluate()
        if not ev["all_ok"]:
            return {"code": "B", **PHASES["B"], "summary": ev["summary"], "missing": ev["missing"], "next": ev["next"],
                    "regressed": bool(ev["approval"])}
        if not ev["approval_current"]:
            return {"code": "C", **PHASES["C"], "summary": ev["summary"], "missing": ["production readiness approval"],
                    "exceptions": ev["exceptions"]}
        return {"code": "P", **PHASES["P"], "summary": ev["summary"], "missing": [], "exceptions": ev["exceptions"]}

    # ---------- decisions ----------
    def add_exception(self, check_id: str, actor: str, reason: str) -> dict:
        actor = self.ws.require_role(actor, "admin")
        if not reason or not reason.strip():
            raise StudioError("REASON_REQUIRED", "An exception needs a written reason.")
        if not exceptable(check_id):
            raise StudioError("FORBIDDEN", f"'{check_id}' can never be excepted (configuration, integrity, profile and "
                                           "master checks are mandatory).")
        ev = self.evaluate()
        known = {c["id"]: c for c in ev["checks"]}
        if check_id not in known:
            raise StudioError("NO_CHECK", f"Unknown readiness check '{check_id}'.", known=sorted(known))
        if ":ref:" in check_id:
            # a missing reference image is excepted through the asset's own waiver (same approver, same reason)
            _, aid, _, slot = check_id.split(":", 3)
            AssetRegistry(self.series).waive_slot(aid, slot, actor, reason)
            rec = {"by": actor, "at": now(), "reason": reason, "kind": "slot_waiver"}
        else:
            rec = {"by": actor, "at": now(), "reason": reason, "kind": "readiness_exception",
                   "status_when_excepted": known[check_id]["status"]}
            with self.ws.lock(actor):
                d = self.doc()
                d["exceptions"][check_id] = rec
                d["history"].append({"action": "exception", "check": check_id, **rec})
                self._save(d)
        self.ws.audit(actor, "readiness.exception", f"{self.series.id}/{check_id}", {"reason": reason})
        return {"check": check_id, **rec}

    def revoke_exception(self, check_id: str, actor: str, reason: str) -> dict:
        actor = self.ws.require_role(actor, "admin")
        with self.ws.lock(actor):
            d = self.doc()
            if check_id not in d["exceptions"]:
                raise StudioError("NO_EXCEPTION", f"No exception recorded for '{check_id}'.")
            old = d["exceptions"].pop(check_id)
            d["history"].append({"action": "revoke", "check": check_id, "by": actor, "at": now(), "reason": reason,
                                 "revoked": old})
            self._save(d)
            self.ws.audit(actor, "readiness.revoke", f"{self.series.id}/{check_id}", {"reason": reason})
        return {"revoked": check_id}

    def approve(self, actor: str, note: str | None = None) -> dict:
        actor = self.ws.require_role(actor, "approver")
        ev = self.evaluate()
        if not ev["all_ok"]:
            raise StudioError("NOT_READY", f"{len(ev['missing'])} required output(s) are missing or not approved.",
                              missing=ev["missing"][:50], next=ev["next"])
        rec = {"by": actor, "at": now(), "note": note, "state_hash": ev["state_hash"], "summary": ev["summary"],
               "exceptions": ev["exceptions"], "config_version": self.series.doc()["config"]["current_version"]}
        with self.ws.lock(actor):
            d = self.doc()
            d["approval"] = rec
            d["history"].append({"action": "approve", **rec})
            self._save(d)
            self.ws.audit(actor, "readiness.approve", self.series.id, {"state_hash": ev["state_hash"]})
        return rec

    def require_ready(self) -> None:
        """Called before an episode is created."""
        ev = self.evaluate()
        if not ev["all_ok"]:
            raise StudioError("NOT_READY", "Episode production is locked: the asset library and production tools are not "
                                           f"complete ({len(ev['missing'])} required output(s) missing).",
                              missing=ev["missing"][:50], next=ev["next"])
        if not ev["approval_current"]:
            raise StudioError("NOT_READY", "Episode production is locked: the Production Readiness Gate has not been "
                                           "approved for the current state of the library (readiness approve).",
                              approval=ev["approval"])
