"""Versioned asset registry for characters, environments and props.

Rules enforced here (not just described):
* Source references are copied once, hashed, made read-only and never edited.
* Each slot (master, view.front, expr.happy, ...) holds numbered versions;
  a version is never overwritten.
* Derivative slots cannot be approved before the master is approved.
* Approving a master locks the identity. An identity change needs an explicit,
  approver-signed flag, bumps the identity version and flags every approved
  derivative for re-review. Cosmetic cleanups do not.
* Approved files are read-only and verified by hash.
"""
from __future__ import annotations

import pathlib
import re
import shutil

from .media import inspect_image
from .util import (StudioError, check_actor, check_id, is_empty, load_plugin_json, make_readonly, now,
                   read_json, sha256_file)

REF_RE = re.compile(r"^(?P<asset>[A-Za-z0-9][A-Za-z0-9_-]{0,63})/(?P<slot>[a-z_]+(\.[a-z0-9_]+)?)@v(?P<v>\d+)$")
SLOT_RE = re.compile(r"^[a-z_]+(\.[a-z0-9_]+)?$")
TYPES = ("character", "environment", "prop")


def requirements() -> dict:
    return load_plugin_json("config/asset-requirements.json")


def parse_ref(ref: str) -> tuple[str, str, int]:
    m = REF_RE.match(ref or "")
    if not m:
        raise StudioError("INVALID_REF", f"Invalid asset reference '{ref}'. Use ASSET/slot@vN, e.g. CHAR01/master@v1.")
    return m["asset"], m["slot"], int(m["v"])


class AssetRegistry:
    def __init__(self, series):
        self.series = series
        self.ws = series.ws
        self.dir = series.dir / "assets"
        self.media = series.dir / "media" / "assets"

    def path(self, aid: str) -> pathlib.Path:
        return self.dir / f"{check_id(aid, 'asset ID')}.json"

    def exists(self, aid: str) -> bool:
        return self.path(aid).exists()

    def get(self, aid: str) -> dict:
        if not self.exists(aid):
            raise StudioError("NO_ASSET", f"Asset '{aid}' is not registered.")
        return read_json(self.path(aid))

    def list(self, atype: str | None = None) -> list[dict]:
        out = []
        for p in sorted(self.dir.glob("*.json")):
            a = read_json(p)
            if atype is None or a["type"] == atype:
                out.append(a)
        return out

    def _save(self, a: dict, new: bool = False) -> None:
        a["status"] = self._status(a)
        self.ws.save_doc(self.path(a["id"]), a, new=new)

    # ---------------- creation & profile ----------------
    def create(self, aid: str, atype: str, name: str, actor: str, profile: dict | None = None,
               reference_set: str = "standard") -> dict:
        actor = self.ws.require_role(actor, "producer")
        if atype not in TYPES:
            raise StudioError("INVALID_TYPE", f"Asset type must be one of {TYPES}")
        req = requirements()[atype]
        if reference_set not in req["reference_sets"]:
            raise StudioError("INVALID_SET", f"Unknown reference set '{reference_set}'")
        a = {"id": check_id(aid, "asset ID"), "type": atype, "name": name, "created_by": actor, "created_at": now(),
             "profile": dict(profile or {}), "profile_status": "draft",
             "identity": {"version": 1, "locked": False, "attributes": []},
             "sources": [], "slots": {}, "history": []}
        for s in req["reference_sets"][reference_set]:
            a["slots"][s] = {"required": True, "status": "missing", "versions": [], "approved_version": None}
        with self.ws.lock(actor):
            self._save(a, new=True)
            self.ws.audit(actor, "asset.create", f"{self.series.id}/{aid}", {"type": atype})
        return a

    def update_profile(self, aid: str, fields: dict, actor: str, *, identity_change_approved: bool = False,
                       reason: str | None = None) -> dict:
        actor = self.ws.require_role(actor, "producer")
        with self.ws.lock(actor):
            a = self.get(aid)
            req = requirements()[a["type"]]
            touched_identity = [k for k in fields if k in req["identity_fields"] and a["profile"].get(k) != fields[k]]
            if a["identity"]["locked"] and touched_identity:
                if not identity_change_approved:
                    raise StudioError("IDENTITY_LOCKED",
                                      f"Fields {touched_identity} are part of the locked identity of '{aid}'. "
                                      "Identity changes need explicit approver sign-off.",
                                      fields=touched_identity)
                self.ws.require_role(actor, "approver")
                if not reason:
                    raise StudioError("REASON_REQUIRED", "An identity change needs a reason.")
                self._bump_identity(a, actor, reason, touched_identity)
            a["history"].append({"at": now(), "by": actor, "action": "profile.update", "fields": sorted(fields),
                                 "previous": {k: a["profile"].get(k) for k in fields}})
            a["profile"].update(fields)
            if a["profile_status"] == "approved":
                a["profile_status"] = "draft"
            self._save(a)
            self.ws.audit(actor, "asset.profile", f"{self.series.id}/{aid}", {"fields": sorted(fields)})
        return a

    def profile_missing(self, a: dict) -> list[str]:
        return [k for k in requirements()[a["type"]]["profile_required"] if is_empty(a["profile"].get(k))]

    def approve_profile(self, aid: str, actor: str) -> dict:
        actor = self.ws.require_role(actor, "approver")
        with self.ws.lock(actor):
            a = self.get(aid)
            missing = self.profile_missing(a)
            if missing:
                raise StudioError("INCOMPLETE", f"Profile of '{aid}' is missing {missing}", missing=missing)
            a.update(profile_status="approved", profile_approved_by=actor, profile_approved_at=now())
            self._save(a)
            self.ws.audit(actor, "asset.profile_approve", f"{self.series.id}/{aid}")
        return a

    # ---------------- sources ----------------
    def import_source(self, aid: str, file: str, actor: str, note: str | None = None) -> dict:
        actor = self.ws.require_role(actor, "producer")
        src = pathlib.Path(file).expanduser().resolve()
        info = inspect_image(src)
        with self.ws.lock(actor):
            a = self.get(aid)
            for s in a["sources"]:
                if s["sha256"] == info["sha256"]:
                    return {"duplicate": True, "source": s}
            dest = self.media / aid / "sources" / f"{info['sha256'][:16]}{src.suffix.lower()}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            if sha256_file(dest) != info["sha256"]:
                raise StudioError("COPY_FAILED", "Copied source hash differs from original.")
            make_readonly(dest)
            rec = {"id": f"SRC{len(a['sources']) + 1:03d}", "original_name": src.name, "original_path": str(src),
                   "file": self._rel(dest), "sha256": info["sha256"], "format": info["format"],
                   "width": info["width"], "height": info["height"], "integrity": info["integrity"],
                   "problems": info["problems"], "note": note, "imported_by": actor, "imported_at": now()}
            a["sources"].append(rec)
            self._save(a)
            self.ws.audit(actor, "asset.import_source", f"{self.series.id}/{aid}", {"sha256": info["sha256"]})
        return {"duplicate": False, "source": rec}

    # ---------------- slots & versions ----------------
    def add_slot(self, aid: str, slot: str, actor: str, required: bool = True) -> dict:
        actor = self.ws.require_role(actor, "producer")
        if not SLOT_RE.match(slot):
            raise StudioError("INVALID_SLOT", f"Invalid slot name '{slot}'")
        with self.ws.lock(actor):
            a = self.get(aid)
            if slot in a["slots"]:
                raise StudioError("ALREADY_EXISTS", f"Slot '{slot}' exists")
            a["slots"][slot] = {"required": required, "status": "missing", "versions": [], "approved_version": None}
            self._save(a)
            self.ws.audit(actor, "asset.add_slot", f"{self.series.id}/{aid}/{slot}")
        return a["slots"][slot]

    def waive_slot(self, aid: str, slot: str, actor: str, reason: str) -> dict:
        actor = self.ws.require_role(actor, "approver")
        if not reason:
            raise StudioError("REASON_REQUIRED", "Explain why this reference is not needed for this asset.")
        if slot == "master":
            raise StudioError("FORBIDDEN", "The master reference can never be waived.")
        with self.ws.lock(actor):
            a = self.get(aid)
            s = self._slot(a, slot)
            s.update(status="waived", waived_by=actor, waived_reason=reason, required=False)
            self._save(a)
            self.ws.audit(actor, "asset.waive_slot", f"{self.series.id}/{aid}/{slot}", {"reason": reason})
        return s

    def add_version(self, aid: str, slot: str, file: str, actor: str, *, origin: str = "manual",
                    attempt_id: str | None = None, upscaled_from: str | None = None,
                    change_kind: str = "initial", source_ids: list[str] | None = None, mock: bool = False) -> dict:
        actor = check_actor(actor, human=False)
        if origin not in ("source_reference", "generated", "manual", "assembled"):
            raise StudioError("INVALID_ORIGIN", "origin must be source_reference, generated, manual or assembled")
        if change_kind not in ("initial", "cosmetic", "identity"):
            raise StudioError("INVALID_KIND", "change_kind must be initial, cosmetic or identity")
        if origin == "generated" and not attempt_id:
            raise StudioError("ATTEMPT_REQUIRED", "Generated images must reference their generation attempt.")
        src = pathlib.Path(file).expanduser().resolve()
        info = inspect_image(src)
        std = self.series.setting("visual_direction", "image_standards", {}) or {}
        warnings, errors = [], list(info["problems"])
        if info["integrity"] != "pass":
            errors.append("integrity check failed")
        if slot == "master" or slot.startswith(("view.", "expr.", "pose.")):
            if info["format"] != std.get("master_format", "png"):
                errors.append(f"master references must be {std.get('master_format', 'png').upper()}")
        if info.get("long_edge") and info["long_edge"] < std.get("min_long_edge", 2048):
            warnings.append(f"long edge {info['long_edge']}px below target {std.get('min_long_edge', 2048)}px")
        if info["color_space"] not in ("sRGB", "unspecified") and not info["color_space"].lower().startswith("icc:srgb"):
            warnings.append(f"colour space '{info['color_space']}' is not tagged sRGB")
        if info["color_space"] == "unspecified":
            warnings.append("no colour-space tag; treated as sRGB")
        native = {"width": info["width"], "height": info["height"]}
        if upscaled_from:
            m = re.fullmatch(r"(\d+)x(\d+)", upscaled_from)
            if not m:
                raise StudioError("INVALID_VALUE", "upscaled_from must look like 1024x1024")
            native = {"width": int(m[1]), "height": int(m[2])}
            warnings.append(f"upscaled from native {upscaled_from}; no new detail generated")
        with self.ws.lock(actor):
            a = self.get(aid)
            s = self._slot(a, slot)
            if slot != "master" and change_kind == "identity":
                raise StudioError("FORBIDDEN", "Identity changes start from a new master version.")
            v = len(s["versions"]) + 1
            ext = info["format"] if info["format"] != "jpeg" else "jpg"
            dest = self.media / aid / slot / f"{aid}_v{v:02d}_{slot.replace('.', '_')}.{ext}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            make_readonly(dest)
            rec = {"version": v, "file": self._rel(dest), "original_name": src.name, "sha256": info["sha256"],
                   "format": info["format"], "width": info["width"], "height": info["height"],
                   "native_resolution": native, "upscaled": bool(upscaled_from), "alpha": info["alpha"],
                   "color_space": info["color_space"], "origin": origin, "attempt_id": attempt_id,
                   "source_ids": source_ids or [], "change_kind": change_kind,
                   "identity_version": a["identity"]["version"] + (1 if change_kind == "identity" else 0),
                   "technical_qc": {"status": "fail" if errors else "pass", "errors": errors, "warnings": warnings,
                                    "checked_at": now()},
                   "ai_assessments": [], "status": "candidate" if not errors else "rejected",
                   "mock": mock, "added_by": actor, "added_at": now()}
            if errors:
                rec["rejection"] = {"by": "technical_qc", "reason": "; ".join(errors), "at": now()}
            s["versions"].append(rec)
            if s["status"] in ("missing",):
                s["status"] = "candidate" if not errors else "missing"
            elif not errors and s["status"] != "approved":
                s["status"] = "candidate"
            self._save(a)
            self.ws.audit(actor, "asset.add_version", f"{self.series.id}/{aid}/{slot}@v{v}",
                          {"origin": origin, "qc": rec["technical_qc"]["status"]})
        return rec

    def assess(self, aid: str, slot: str, version: int, assessor: str, result: str, notes: str,
               gates: list[str] | None = None) -> dict:
        """Record an AI (or human) visual assessment. It never approves anything."""
        if result not in ("pass", "concern", "fail"):
            raise StudioError("INVALID_VALUE", "result must be pass, concern or fail")
        with self.ws.lock(assessor):
            a = self.get(aid)
            rec = self._version(a, slot, version)
            entry = {"by": assessor, "result": result, "notes": notes, "gates": gates or [], "at": now(),
                     "kind": "ai" if assessor.lower().split(":")[0] in ("ai", "claude") else "human"}
            rec["ai_assessments"].append(entry)
            self._save(a)
            self.ws.audit(assessor, "asset.assess", f"{self.series.id}/{aid}/{slot}@v{version}", {"result": result})
        return entry

    def approve_version(self, aid: str, slot: str, version: int, actor: str, *,
                        identity_change_approved: bool = False, note: str | None = None) -> dict:
        actor = self.ws.require_role(actor, "approver")
        with self.ws.lock(actor):
            a = self.get(aid)
            s = self._slot(a, slot)
            rec = self._version(a, slot, version)
            if rec["status"] not in ("candidate", "needs_review"):
                raise StudioError("INVALID_TRANSITION", f"{aid}/{slot}@v{version} is '{rec['status']}', not a candidate.")
            if rec["technical_qc"]["status"] != "pass":
                raise StudioError("QC_FAILED", "Technical QC failed; this file cannot be approved.",
                                  errors=rec["technical_qc"]["errors"])
            if not self._file_ok(rec):
                raise StudioError("TAMPERED", "File is missing or its hash changed since it was registered.")
            if slot != "master":
                m = a["slots"]["master"]
                if m["approved_version"] is None:
                    raise StudioError("MASTER_FIRST", "Approve the master reference before derivative references.")
                if rec["identity_version"] != a["identity"]["version"]:
                    if rec["status"] == "needs_review" and identity_change_approved:
                        rec["identity_version"] = a["identity"]["version"]
                        rec["identity_rereview"] = {"by": actor, "at": now()}
                    else:
                        raise StudioError("STALE_IDENTITY",
                                          "This version was made for an older identity version. Re-approve it only "
                                          "after confirming it still matches the new identity (identity flag).")
            else:
                if rec["change_kind"] == "identity" or (a["identity"]["locked"] and rec["change_kind"] == "initial"):
                    if not identity_change_approved:
                        raise StudioError("IDENTITY_LOCKED",
                                          "Approving this master changes the locked character identity. "
                                          "Explicit identity-change approval is required.")
                    if rec["change_kind"] != "identity":
                        rec["change_kind"] = "identity"
                    self._bump_identity(a, actor, note or "new identity master approved", ["master"])
                    rec["identity_version"] = a["identity"]["version"]
            prev = s["approved_version"]
            if prev:
                self._version(a, slot, prev)["status"] = "superseded"
            rec.update(status="approved", approved_by=actor, approved_at=now(), approval_note=note)
            s.update(status="approved", approved_version=version)
            if slot == "master" and not a["identity"]["locked"]:
                a["identity"].update(locked=True, locked_by=actor, locked_at=now(),
                                     master_sha256=rec["sha256"],
                                     attributes=list(a["profile"].get("immutable_identity_attributes") or []))
            elif slot == "master":
                a["identity"]["master_sha256"] = rec["sha256"]
            self._save(a)
            self.ws.audit(actor, "asset.approve_version", f"{self.series.id}/{aid}/{slot}@v{version}",
                          {"sha256": rec["sha256"]})
        return rec

    def reject_version(self, aid: str, slot: str, version: int, actor: str, reason: str,
                       defects: list[str] | None = None) -> dict:
        actor = self.ws.require_role(actor, "approver")
        if not reason:
            raise StudioError("REASON_REQUIRED", "Rejections need a reason so the defect can be diagnosed.")
        with self.ws.lock(actor):
            a = self.get(aid)
            rec = self._version(a, slot, version)
            if rec["status"] == "approved":
                raise StudioError("INVALID_TRANSITION", "Approved versions are immutable; add a new version instead.")
            rec.update(status="rejected", rejection={"by": actor, "reason": reason, "defects": defects or [], "at": now()})
            s = a["slots"][slot]
            if s["status"] == "candidate" and not any(v["status"] in ("candidate",) for v in s["versions"]):
                s["status"] = "missing" if s["approved_version"] is None else "approved"
            self._save(a)
            self.ws.audit(actor, "asset.reject_version", f"{self.series.id}/{aid}/{slot}@v{version}", {"reason": reason})
        return rec

    # ---------------- queries ----------------
    def missing(self, aid: str) -> dict:
        a = self.get(aid)
        master = a["slots"]["master"]
        todo = []
        for name, s in a["slots"].items():
            if s["status"] in ("approved", "waived") and not any(v["status"] == "needs_review" for v in s["versions"]):
                continue
            if not s["required"] and s["status"] == "missing":
                continue
            todo.append({"slot": name, "status": s["status"],
                         "label_ar": requirements()["labels_ar"].get(name, name),
                         "candidates": [v["version"] for v in s["versions"] if v["status"] == "candidate"],
                         "blocked_by_master": name != "master" and master["approved_version"] is None})
        return {"asset": aid, "type": a["type"], "profile_missing": self.profile_missing(a),
                "profile_status": a["profile_status"], "master_approved": master["approved_version"] is not None,
                "identity_version": a["identity"]["version"], "todo": todo, "complete": not todo}

    def approved_ref(self, aid: str, slot: str = "master") -> str:
        a = self.get(aid)
        s = self._slot(a, slot)
        if not s["approved_version"]:
            raise StudioError("NOT_APPROVED", f"{aid}/{slot} has no approved version.")
        return f"{aid}/{slot}@v{s['approved_version']}"

    def resolve_ref(self, ref: str, *, require_approved: bool = True) -> dict:
        aid, slot, v = parse_ref(ref)
        a = self.get(aid)
        rec = self._version(a, slot, v)
        if require_approved and rec["status"] not in ("approved", "superseded"):
            raise StudioError("NOT_APPROVED", f"Reference {ref} is '{rec['status']}', not approved.")
        return {"asset": a, "version": rec, "path": str(self.ws.root / rec["file"])}

    def verify(self, aid: str | None = None) -> list[dict]:
        problems = []
        for a in ([self.get(aid)] if aid else self.list()):
            for s in a["sources"]:
                if not self._file_ok(s):
                    problems.append({"asset": a["id"], "item": s["id"], "file": s["file"], "problem": "source missing or modified"})
            for name, slot in a["slots"].items():
                for v in slot["versions"]:
                    if v["status"] in ("approved", "candidate", "needs_review") and not self._file_ok(v):
                        problems.append({"asset": a["id"], "item": f"{name}@v{v['version']}", "file": v["file"],
                                         "problem": "file missing or modified"})
        return problems

    # ---------------- internals ----------------
    def _bump_identity(self, a: dict, actor: str, reason: str, what: list[str]) -> None:
        old = a["identity"]["version"]
        a["identity"].setdefault("history", []).append({"version": old, "changed_by": actor, "at": now(),
                                                        "reason": reason, "changed": what})
        a["identity"]["version"] = old + 1
        for name, s in a["slots"].items():
            if name == "master":
                continue
            for v in s["versions"]:
                if v["status"] == "approved":
                    v["status"] = "needs_review"
                    v["review_reason"] = f"identity changed v{old} -> v{old + 1}"
            if s["approved_version"]:
                s["status"] = "needs_review"
                s["approved_version"] = None

    def _slot(self, a: dict, slot: str) -> dict:
        if slot not in a["slots"]:
            raise StudioError("NO_SLOT", f"Asset '{a['id']}' has no slot '{slot}'", slots=sorted(a["slots"]))
        return a["slots"][slot]

    def _version(self, a: dict, slot: str, version: int) -> dict:
        s = self._slot(a, slot)
        if not 1 <= version <= len(s["versions"]):
            raise StudioError("NO_VERSION", f"{a['id']}/{slot} has no version {version}")
        return s["versions"][version - 1]

    def _rel(self, p: pathlib.Path) -> str:
        return str(p.resolve().relative_to(self.ws.root))

    def _file_ok(self, rec: dict) -> bool:
        p = self.ws.root / rec["file"]
        return p.exists() and sha256_file(p) == rec["sha256"]

    @staticmethod
    def _status(a: dict) -> str:
        req = [s for s in a["slots"].values() if s["required"]]
        if a["slots"].get("master", {}).get("approved_version") is None:
            return "awaiting_master"
        if all(s["status"] in ("approved", "waived") for s in req):
            return "complete"
        return "in_progress"
