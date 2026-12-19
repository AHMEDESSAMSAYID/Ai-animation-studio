"""Master Orchestrator: deterministic answer to "where are we and what next?".

Claude calls `next` before acting. The result names the phase, the Skill to
use, what is missing, what must NOT be asked again, pending approvals and
blockers. Claude only asks the employee for the listed missing items.
"""
from __future__ import annotations

import json
import os
import pathlib

from .assets import AssetRegistry
from .costs import Ledger
from .series import Series
from .util import StudioError, atomic_write_json, read_json
from .workspace import Workspace


def context_path() -> pathlib.Path:
    base = os.environ.get("STUDIO_CONTEXT_DIR") or os.environ.get("CLAUDE_PLUGIN_DATA") or str(pathlib.Path.home() / ".ma-ocean-studio")
    return pathlib.Path(base) / "context.json"


def load_context() -> dict:
    return read_json(context_path(), default={})


def save_context(**kw) -> dict:
    ctx = load_context()
    ctx.update({k: v for k, v in kw.items() if v is not None})
    atomic_write_json(context_path(), ctx)
    return ctx


def next_step(ctx: dict) -> dict:
    out: dict = {"context": ctx, "pending_approvals": [], "blockers": [], "parallel_tracks": []}
    if not ctx.get("workspace"):
        return {**out, "phase": "workspace", "skill": "studio",
                "missing": ["shared workspace folder path", "employee name"],
                "next_actions": ["workspace init (first time) or context set --workspace PATH --actor NAME"]}
    try:
        ws = Workspace.open(ctx["workspace"])
    except StudioError as e:
        return {**out, "phase": "workspace", "skill": "studio", "missing": ["valid workspace"], "error": e.to_dict(),
                "next_actions": ["workspace init or correct the path"]}
    if not ctx.get("actor") or ctx["actor"] not in ws.meta["members"]:
        out["blockers"].append("current employee is not identified or not a workspace member")
    conflicts = ws.sync_conflicts()
    if conflicts:
        out["blockers"].append({"sync_conflicts": conflicts[:20],
                                "action": "stop: resolve sync-conflict copies before editing (see docs/ar/operating-guide.md)"})
    sync_cfg = ws.meta.get("settings", {}).get("sync") or {}
    if sync_cfg.get("mode") == "git":
        from .sync import read_turn
        t = read_turn(ws)
        out["sync"] = {"mode": "git", "turn_holder": t.get("holder")}
        if t.get("holder") != ctx.get("actor"):
            out["blockers"].append({"sync_turn": t.get("holder"),
                                    "action": "run 'sync start' to get the latest copy and take the turn before any change"
                                    if not t.get("holder") else f"read-only: {t.get('holder')} holds the turn"})
    holder = ws.lock_holder()
    if holder:
        out["notes"] = [f"workspace write lock held by {holder.get('actor')} on {holder.get('host')}"]
    series_ids = ws.list_series()
    sid = ctx.get("series") or (series_ids[0] if len(series_ids) == 1 else None)
    if not sid:
        return {**out, "phase": "series_select" if series_ids else "series_create", "skill": "setup-wizard",
                "available_series": series_ids,
                "missing": ["series ID and name" if not series_ids else "which series to work on"],
                "next_actions": ["series create --series ID" if not series_ids else "context set --series ID"]}
    s = Series(ws, sid)
    if not s.exists:
        return {**out, "phase": "series_create", "skill": "setup-wizard", "missing": [f"series '{sid}' not created"],
                "next_actions": [f"series create --series {sid}"]}
    doc = s.doc()
    out["series"] = sid
    from .readiness import PHASES, Readiness
    rd = Readiness(s)
    cfgst = doc["config"]["status"]
    if cfgst in ("none", "amendment_in_progress", "pending_approval"):
        out["foundation"] = rd.phase() if doc["config"]["current_version"] is None else {"code": "A", **PHASES["A"],
                                                                                          "note": "amendment in progress"}
    if cfgst in ("none", "amendment_in_progress"):
        nx = s.setup_next()
        cur = nx["current_section"]
        if cur is None:
            return {**out, "phase": "config_compile", "skill": "setup-wizard", "missing": [],
                    "next_actions": ["setup compile", "show the compiled configuration", "setup approve-config --version N (human)"]}
        return {**out, "phase": "setup", "skill": "setup-wizard", "section": cur,
                "progress": nx["sections"],
                "missing": [f["field"] for f in cur["ask_user"]],
                "next_actions": _setup_actions(cur)}
    if cfgst == "pending_approval":
        out["pending_approvals"].append({"type": "series_config", "version": doc["config"]["candidate_version"]})
        return {**out, "phase": "config_approval", "skill": "setup-wizard",
                "missing": ["human approval of the compiled configuration"],
                "next_actions": [f"show config v{doc['config']['candidate_version']}", "setup approve-config (human)"]}
    # foundation phases B and C
    foundation = rd.phase()
    out["foundation"] = foundation
    ev = rd.evaluate() if foundation["code"] in ("B", "C") else None
    # assets track
    reg = AssetRegistry(s)
    asset_todo = []
    for a in reg.list():
        m = reg.missing(a["id"])
        if not m["complete"] or m["profile_missing"] or a["profile_status"] != "approved":
            asset_todo.append({"asset": a["id"], "type": a["type"], "profile_status": a["profile_status"],
                               "profile_missing": m["profile_missing"], "master_approved": m["master_approved"],
                               "open_slots": len(m["todo"])})
        for slot, sd in a["slots"].items():
            for v in sd["versions"]:
                if v["status"] in ("candidate", "needs_review"):
                    out["pending_approvals"].append({"type": "asset_version", "ref": f"{a['id']}/{slot}@v{v['version']}",
                                                     "status": v["status"]})
    if asset_todo:
        skill = {"character": "character-management", "environment": "environment-management", "prop": "prop-management"}
        first = asset_todo[0]
        out["parallel_tracks"].append({"track": "assets", "skill": skill[first["type"]], "items": asset_todo})
    # attempts awaiting authorization
    from . import files as filesmod
    out["project_folder"] = str(ws.root)
    for att in Ledger(s).list():
        if att["status"] in ("authorized", "executing") and att["provider"] != "mock":
            since = (att.get("authorization") or {}).get("at")
            outside = filesmod.strays(ws, since=since) if since else []
            if outside:
                out["blockers"].append({"files_outside_project": [x["path"] for x in outside[:10]], "attempt": att["id"],
                                        "action": f"files collect --attempt {att['id']} (move downloads into the project folder)"})
        if att["status"] == "requested":
            out["pending_approvals"].append({"type": "spend_authorization", "attempt": att["id"],
                                             "provider": att["provider"], "estimate": att["estimated_usage"],
                                             "unit": att["unit"]})
    # episodes track
    from .episodes import Episode
    eps = sorted(p.name for p in (s.dir / "episodes").iterdir() if (p / "episode.json").exists()) if (s.dir / "episodes").exists() else []
    epid = ctx.get("episode") if ctx.get("episode") in eps else None
    if not epid:
        active = [e for e in eps if read_json(s.dir / "episodes" / e / "episode.json")["status"] != "complete"]
        epid = active[-1] if active else None
    if not epid and foundation["code"] == "B":
        nxt = ev["next"] or {}
        out["blockers"].append({"production_locked": "Phase B incomplete: episode production stays locked until every "
                                                      "required output exists and is approved (or excepted by an admin)."})
        if foundation.get("regressed"):
            out["blockers"].append({"readiness_regressed": "the library was approved before but a required output is no "
                                                           "longer valid (e.g. identity change, changed file)"})
        return {**out, "phase": "asset_library", "skill": nxt.get("skill", "character-management"), "episodes": eps,
                "readiness": {"summary": ev["summary"], "next": nxt, "missing": ev["missing"][:40]},
                "missing": ev["missing"][:40],
                "next_actions": [f"{nxt.get('label_ar')}: {nxt.get('action')}" if nxt else "readiness plan",
                                 "readiness plan (full list of done/missing outputs)",
                                 "exceptions only with explicit admin approval: readiness except --check ID --reason R"]}
    if not epid and foundation["code"] == "C":
        out["pending_approvals"].append({"type": "production_readiness", "summary": ev["summary"],
                                         "exceptions": ev["exceptions"]})
        return {**out, "phase": "production_readiness", "skill": "production-management", "episodes": eps,
                "readiness": {"summary": ev["summary"], "exceptions": ev["exceptions"]},
                "missing": ["human approval of the Production Readiness Gate"],
                "next_actions": ["present readiness status --all (every output, exceptions and reasons)",
                                 "readiness approve (human approver)"]}
    if not epid:
        return {**out, "phase": "assets" if asset_todo else "episode_create",
                "skill": out["parallel_tracks"][0]["skill"] if asset_todo else "creative-production",
                "episodes": eps, "missing": [] if asset_todo else ["new episode ID and title"],
                "next_actions": ["complete approved references (master first)"] * bool(asset_todo) + ["episode create --episode ID --title T"]}
    ep = Episode(s, epid)
    if foundation["code"] != "P":
        out.setdefault("warnings_foundation", []).append(
            "the Production Readiness Gate is not currently satisfied; existing episodes stay pinned, new episodes are locked")
    st = ep.status()
    for e in st["stages"]:
        if e.get("awaiting_approval_version"):
            out["pending_approvals"].append({"type": "stage", "episode": epid, "stage": e["stage"],
                                             "version": e["awaiting_approval_version"]})
    for sh in st["shots"]:
        for kind in ("keyframe", "video"):
            if sh[kind] == "candidate":
                out["pending_approvals"].append({"type": "shot_output", "episode": epid, "shot": sh["id"], "kind": kind})
    cur = st["current_stage"]
    out["blockers"] += [{"stage": cur["stage"], "blockers": cur["blockers"]}] if cur and cur["blockers"] else []
    return {**out, "phase": "episode", "episode": epid, "episodes": eps,
            "stage": cur, "skill": cur["skill"] if cur else "production-management",
            "warnings": st["warnings"], "missing": cur["blockers"] if cur else [],
            "next_actions": _stage_actions(cur) if cur else ["episode complete — export verified"]}


SECTION_IDS = {"identity", "audience_education", "visual_direction", "characters", "environments", "props", "voices",
               "cinematography", "animation", "quality", "budget", "integration"}


def _setup_actions(cur: dict) -> list[str]:
    acts = []
    if cur["blocked_by"]:
        acts.append(f"approve sections first: {cur['blocked_by']}")
    if cur["derive_from_files_first"]:
        acts.append("inspect supplied files and record derived values (setup answer --status derived --source FILE)")
    if cur["confirm_proposals"]:
        acts.append("show proposed defaults and ask the employee to confirm or change them (setup confirm)")
    if cur["ask_user"]:
        acts.append("ask the employee ONLY these fields: " + ", ".join(f["field"] for f in cur["ask_user"]))
    if cur["ready_for_approval"]:
        acts.append("present the section summary and request human approval (setup approve-section)")
    return acts


def _stage_actions(cur: dict) -> list[str]:
    s = cur["status"]
    if s == "locked":
        return ["resolve blockers listed for this stage"]
    if s in ("ready", "rejected"):
        return [f"draft '{cur['stage']}' with skill {cur['skill']}", "episode submit (engine validates)", "present for approval"]
    if s == "submitted":
        return [f"present version {cur.get('awaiting_approval_version')} with validation evidence", "episode approve/reject (human)"]
    if s == "stale":
        return ["upstream changed: review; either episode carry-forward (unchanged) or revise and resubmit"]
    return []


def summary_ar(n: dict) -> str:
    phase_ar = {"workspace": "تهيئة مساحة العمل", "series_create": "إنشاء مسلسل جديد", "series_select": "اختيار المسلسل",
                "setup": "معالج الإعداد الأولي", "config_compile": "توليد إعدادات المسلسل", "config_approval": "اعتماد إعدادات المسلسل",
                "assets": "مراجع الشخصيات والأماكن", "asset_library": "إنتاج مكتبة الأصول",
                "production_readiness": "بوابة الجاهزية للإنتاج", "episode_create": "إنشاء حلقة", "episode": "إنتاج الحلقة"}
    lines = []
    f = n.get("foundation")
    if f:
        lines.append(f"مرحلة التأسيس: {f['label_ar']}")
        if f["code"] == "A":
            lines.append(f"الأقسام المعتمدة: {len(f.get('completed', []))} من {len(f.get('completed', [])) + len([m for m in f.get('missing', []) if m in SECTION_IDS])}")
        elif f.get("summary"):
            sm = f["summary"]
            lines.append(f"المخرجات المكتملة: {sm['done']} · المستثناة: {sm['excepted']} · الناقصة: {sm['missing']} (من {sm['total']})")
    lines.append(f"الخطوة الحالية: {phase_ar.get(n.get('phase'), n.get('phase'))}")
    rd = n.get("readiness") or {}
    if rd.get("next"):
        lines.append(f"الخطوة التالية: {rd['next'].get('label_ar')} — {rd['next'].get('detail')}")
    if n.get("missing") and n.get("phase") == "asset_library":
        lines.append("أول الناقص: " + "، ".join(n["missing"][:5]))
    if n.get("section"):
        lines.append(f"القسم الحالي: {n['section']['label_ar']}")
    if n.get("stage"):
        lines.append(f"المرحلة الحالية للحلقة {n.get('episode')}: {n['stage']['label_ar']} ({n['stage']['status']})")
    if n.get("pending_approvals"):
        lines.append(f"بانتظار الاعتماد: {len(n['pending_approvals'])}")
    if any(isinstance(b, dict) and b.get("files_outside_project") for b in n.get("blockers", [])):
        lines.append("في ملفات اتنزلت برّه مجلد المشروع، لازم تتنقل جوّه المشروع الأول")
    if (n.get("sync") or {}).get("mode") == "git":
        h = n["sync"].get("turn_holder")
        lines.append(f"الدور الآن مع: {h}" if h else "لا أحد يعمل الآن؛ ابدأ دورك قبل أي تعديل")
    if n.get("blockers"):
        lines.append(f"عوائق: {len(n['blockers'])}")
    return "\n".join(lines)
