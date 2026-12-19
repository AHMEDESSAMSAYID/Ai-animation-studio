"""Command-line interface used by the plugin Skills. Output is always JSON:
{"ok": true, "result": ...} or {"ok": false, "error": {"code", "message", ...}}."""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

from . import __version__
from .util import StudioError, read_json


def _json_arg(s: str):
    if s is None:
        return None
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return s  # plain string value


def _csv(s):
    return [x.strip() for x in s.split(",") if x.strip()] if s else []


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="studio", description="MA Ocean Animation Studio engine")
    p.add_argument("--workspace")
    p.add_argument("--series")
    p.add_argument("--episode")
    p.add_argument("--actor")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd_group", required=True)

    def grp(name, actions):
        g = sub.add_parser(name)
        gs = g.add_subparsers(dest="action", required=True)
        out = {}
        for a, args in actions.items():
            ap = gs.add_parser(a)
            for spec in args:
                flag, kw = spec if isinstance(spec, tuple) else (spec, {})
                ap.add_argument(flag, **kw)
            out[a] = ap
        return out

    REQ = {"required": True}
    FLAG = {"action": "store_true"}
    INT_REQ = {"required": True, "type": int}
    sub.add_parser("next").add_argument("--text", action="store_true")
    grp("context", {"show": [], "set": []})
    grp("workspace", {"init": [("--name", REQ)], "member-add": [("--name", REQ), ("--roles", REQ)],
                      "check-storage": [], "unlock": [("--force", FLAG)], "audit": [("--limit", {"type": int, "default": 50})],
                      "conflicts": [], "show": []})
    grp("sync", {"enable": ["--remote"], "join": [("--remote", REQ), ("--to", REQ)], "status": [("--offline", FLAG)],
                 "start": [], "save": ["--message"], "finish": ["--message"], "release": [("--reason", REQ)],
                 "enable-lfs": []})
    grp("files", {"where": [], "strays": [("--hours", {"type": float, "default": 24})],
                  "collect": ["--attempt", ("--files", {}), ("--hours", {"type": float})]})
    grp("series", {"create": [], "list": [], "show": []})
    grp("setup", {"next": [], "answer": [("--section", REQ), ("--field", REQ), ("--value", REQ),
                                          ("--status", {"default": "confirmed"}), ("--source", {"default": "user"}), "--reason"],
                  "answer-file": [("--file", REQ)], "confirm": [("--section", REQ), ("--fields", REQ)],
                  "approve-section": [("--section", REQ)], "reopen": [("--section", REQ), ("--reason", REQ)],
                  "reapprove": [("--section", REQ)], "autodetect": [], "compile": [],
                  "approve-config": [("--config-version", INT_REQ)], "show-config": [("--config-version", {"type": int})],
                  "answers": [("--section", {})]})
    grp("asset", {"list": [("--type", {})], "show": [("--asset", REQ)],
                  "create": [("--asset", REQ), ("--type", REQ), ("--name", REQ), ("--reference-set", {"default": "standard"})],
                  "profile": [("--asset", REQ), ("--file", REQ), ("--identity-change", FLAG), "--reason"],
                  "approve-profile": [("--asset", REQ)], "import-source": [("--asset", REQ), ("--file", REQ), "--note"],
                  "add-slot": [("--asset", REQ), ("--slot", REQ), ("--optional", FLAG)],
                  "waive-slot": [("--asset", REQ), ("--slot", REQ), ("--reason", REQ)],
                  "add-version": [("--asset", REQ), ("--slot", REQ), ("--file", REQ), ("--origin", {"default": "manual"}),
                                  "--attempt", "--upscaled-from", ("--change-kind", {"default": "initial"}), "--sources"],
                  "assess": [("--asset", REQ), ("--slot", REQ), ("--ver", INT_REQ), ("--result", REQ), ("--notes", REQ), "--gates"],
                  "approve": [("--asset", REQ), ("--slot", REQ), ("--ver", INT_REQ), ("--identity-change", FLAG), "--note"],
                  "reject": [("--asset", REQ), ("--slot", REQ), ("--ver", INT_REQ), ("--reason", REQ), "--defects"],
                  "missing": [("--asset", {})], "verify": [("--asset", {})], "sheet": [("--asset", REQ), "--group"],
                  "swatches": [("--asset", REQ), ("--slot", {"default": "master"})]})
    grp("scale", {"measure": [("--asset", REQ), ("--slot", {"default": "view.front"}), ("--anatomical-top", {"type": int}),
                              ("--eye-level", {"type": int}), ("--chin", {"type": int}),
                              ("--shoulder-left", {"type": int}), ("--shoulder-right", {"type": int})],
                  "set": [("--asset", REQ), ("--units", {"required": True, "type": float})],
                  "approve": [("--asset", REQ)], "chart": [("--include", {}), ("--no-grid", FLAG)],
                  "lineup": [("--slot", {"default": "view.front_3q"}), ("--include", {}), ("--no-grid", FLAG)],
                  "approve-chart": [("--ver", INT_REQ)], "show": []})
    grp("registry", {"build": [], "approve": [("--ver", INT_REQ)], "show": []})
    grp("readiness", {"status": [("--all", FLAG)], "plan": [], "phase": [],
                      "except": [("--check", REQ), ("--reason", REQ)], "revoke": [("--check", REQ), ("--reason", REQ)],
                      "approve": ["--note"], "exceptions": []})
    grp("capability", {"record": [("--provider", REQ), ("--mode", REQ), ("--checks", REQ), ("--evidence", REQ), "--tool-name"],
                       "verify": [("--provider", REQ), ("--note", REQ)], "show": [], "detect-local": [],
                       "templates": []})
    grp("episode", {"create": [("--title", REQ), "--owner"], "list": [], "status": [],
                    "claim": [("--stage", REQ), ("--takeover", FLAG)], "release": [("--stage", REQ)],
                    "submit": [("--stage", REQ), ("--file", {})], "approve": [("--stage", REQ), ("--ver", INT_REQ), "--note"],
                    "reject": [("--stage", REQ), ("--ver", INT_REQ), ("--reason", REQ), "--defects"],
                    "revise": [("--stage", REQ), ("--reason", REQ)], "carry-forward": [("--stage", REQ)],
                    "data": [("--stage", REQ), ("--latest", FLAG)]})
    grp("shot", {"list": [], "show": [("--shot", REQ)], "prompt": [("--shot", REQ), ("--kind", REQ)],
                 "add-output": [("--shot", REQ), ("--kind", REQ), ("--file", REQ), "--attempt", ("--origin", {"default": "generated"})],
                 "assess": [("--shot", REQ), ("--kind", REQ), ("--ver", INT_REQ), ("--result", REQ), ("--notes", REQ), "--gates"],
                 "approve": [("--shot", REQ), ("--kind", REQ), ("--ver", INT_REQ), ("--accept-unverified", FLAG)],
                 "reject": [("--shot", REQ), ("--kind", REQ), ("--ver", INT_REQ), ("--reason", REQ), "--defects"],
                 "revise": [("--shot", REQ), ("--kind", REQ), ("--reason", REQ)],
                 "split": [("--shot", REQ), ("--file", REQ), ("--reason", REQ)]})
    grp("attempt", {"request": [("--provider", REQ), "--model", ("--purpose", REQ), ("--unit", REQ),
                                ("--estimate", {"type": float}), "--asset", "--slot", "--shot", "--prompt-file", "--prompt",
                                "--refs", "--diagnosis", "--change", "--replace-approved-reason", "--change-kind"],
                    "authorize": [("--attempt", REQ), ("--accept-unknown-cost", FLAG), "--override-retry-reason"],
                    "prepare": [("--attempt", REQ)],
                    "result": [("--attempt", REQ), ("--result", REQ), "--output", ("--actual", {"type": float}), "--unit",
                               "--failure-reason", "--failure-category", "--job-id"],
                    "cancel": [("--attempt", REQ), ("--reason", REQ)], "list": [("--status", {})], "show": [("--attempt", REQ)],
                    "reset-retries": [("--target-key", REQ), ("--reason", REQ)]})
    grp("cost", {"report": [("--month", {})]})
    grp("qc", {"gates": [], "defect": [("--target", REQ), ("--gate", REQ), ("--severity", REQ), ("--evidence", REQ), "--fix"],
               "defects": [("--target", {})], "check-video": [("--file", REQ), ("--duration", {"type": float})],
               "advice": [("--category", {})]})
    grp("post", {"manifest": [("--preview", FLAG)]})
    grp("backup", {"create": [("--include-media", FLAG), "--label"], "verify": [("--file", REQ)],
                   "restore": [("--file", REQ), ("--to", REQ)]})
    grp("media", {"inspect": [("--file", REQ)], "probe": [("--file", REQ)], "tools": []})
    return p


INBOUND = {("asset", "import-source"), ("asset", "add-version"), ("shot", "add-output"), ("attempt", "result")}


def run(argv: list[str]) -> dict:
    from . import backup, handoff, qc, scale as scalemod, sheets
    from .assets import AssetRegistry
    from .capabilities import Capabilities, templates
    from .costs import Ledger
    from .episodes import Episode
    from .media import dominant_colors, inspect_image, probe, tools
    from .orchestrator import load_context, next_step, save_context, summary_ar
    from .series import Series
    from .shots import Shots, split_shot
    from .workspace import Workspace

    a = build_parser().parse_args(argv)
    ctx = load_context()
    wsp = a.workspace or ctx.get("workspace")
    sid = a.series or ctx.get("series")
    eid = a.episode or ctx.get("episode")
    actor = a.actor or ctx.get("actor")
    g, act = a.cmd_group, getattr(a, "action", None)

    if g == "next":
        n = next_step({"workspace": wsp, "series": sid, "episode": eid, "actor": actor})
        if a.text:
            n["summary_ar"] = summary_ar(n)
        return n
    if g == "context":
        if act == "set":
            return save_context(workspace=str(pathlib.Path(wsp).resolve()) if wsp else None, series=sid, episode=eid, actor=actor)
        return ctx
    if g == "media":
        if act == "inspect":
            return inspect_image(a.file)
        if act == "probe":
            return probe(a.file)
        return tools()
    if g == "workspace" and act == "init":
        if not wsp:
            raise StudioError("WORKSPACE_REQUIRED", "Give --workspace PATH (a shared folder outside the plugin).")
        ws = Workspace.init(wsp, a.name, actor)
        save_context(workspace=str(ws.root), actor=actor)
        return {"workspace": str(ws.root), "admin": actor}
    if g == "sync" and act == "join":
        from . import sync
        r = sync.join(a.remote, a.to, actor)
        save_context(workspace=r["workspace"], actor=actor)
        return r
    if g == "backup" and act in ("verify", "restore"):
        return backup.verify(a.file) if act == "verify" else backup.restore(a.file, a.to)
    if g == "capability" and act == "templates":
        return templates()
    if g == "qc" and act in ("gates", "advice"):
        return qc.gates() if act == "gates" else {"advice": qc.retry_advice(a.category)}

    if not wsp:
        raise StudioError("WORKSPACE_REQUIRED", "No workspace selected. Run 'context set --workspace PATH --actor NAME'.")
    ws = Workspace.open(wsp)
    from . import files as filesmod
    # One location: media coming from outside the project folder is moved in before it is used.
    if (g, act) in INBOUND:
        for attr in ("file", "output"):
            v = getattr(a, attr, None)
            if v and filesmod.is_media(v):
                setattr(a, attr, filesmod.bring_in(ws, v, actor, reason=f"{g} {act}"))
    if g == "files":
        if act == "where":
            return filesmod.location(ws)
        if act == "strays":
            return {"project_folder": str(ws.root), "outside_project": filesmod.strays(ws, hours=a.hours)}
        if act == "collect":
            att = None
            if a.attempt:
                from .series import Series as _Series
                from .costs import Ledger as _Ledger
                att = _Ledger(_Series(ws, sid)).get(a.attempt)
            return filesmod.collect(ws, actor, attempt=att, files=_csv(a.files) or None, hours=a.hours)
    if g == "sync":
        from . import sync
        if act == "enable":
            return sync.enable(ws, actor, a.remote)
        if act == "status":
            return sync.status(ws, actor, fetch=not a.offline)
        if act == "start":
            return sync.start(ws, actor)
        if act == "save":
            return sync.save(ws, actor, a.message)
        if act == "finish":
            return sync.finish(ws, actor, a.message)
        if act == "release":
            return sync.force_release(ws, actor, a.reason)
        if act == "enable-lfs":
            return sync.enable_lfs(ws, actor)
    if g == "workspace":
        if act == "member-add":
            return ws.add_member(actor, a.name, _csv(a.roles))
        if act == "check-storage":
            return ws.check_storage()
        if act == "unlock":
            if not a.force:
                return {"holder": ws.lock_holder()}
            return {"removed": ws.force_unlock(actor)}
        if act == "audit":
            return ws.audit_log(a.limit)
        if act == "conflicts":
            return ws.sync_conflicts()
        return {k: v for k, v in ws.meta.items()}
    if g == "backup":
        return backup.create(ws, actor, a.include_media, a.label)
    if g == "series" and act == "list":
        return ws.list_series()
    if not sid:
        raise StudioError("SERIES_REQUIRED", "No series selected. Use --series ID or 'context set --series ID'.")
    if g == "series" and act == "create":
        s = Series.create(ws, sid, actor)
        save_context(series=sid)
        return {"series": sid, "next": s.setup_next()["current_section"]}
    s = Series(ws, sid)
    if g == "series":
        return s.doc()
    if g == "setup":
        if act == "next":
            return s.setup_next()
        if act == "answers":
            st = s.setup()["answers"]
            return st.get(a.section) if a.section else st
        if act == "answer":
            return s.answer(a.section, a.field, _json_arg(a.value), actor, status=a.status, source=a.source, reason=a.reason)
        if act == "answer-file":
            items = read_json(a.file)
            return [s.answer(i["section"], i["field"], i["value"], actor, status=i.get("status", "confirmed"),
                             source=i.get("source", "user"), reason=i.get("reason")) for i in items]
        if act == "confirm":
            return s.confirm(a.section, _csv(a.fields), actor)
        if act == "approve-section":
            return s.approve_section(a.section, actor)
        if act == "reopen":
            return s.reopen_section(a.section, actor, a.reason)
        if act == "reapprove":
            return s.reapprove_section(a.section, actor)
        if act == "autodetect":
            res = {"storage_check": ws.check_storage(), "ffmpeg_check": {k: v["available"] for k, v in tools().items()}}
            Capabilities(s).detect_local(actor)
            out = {}
            for f, v in res.items():
                try:
                    out[f] = s.answer("integration", f, v, actor, status="derived", source="automatic probe")
                except StudioError as e:
                    out[f] = e.to_dict()
            caps = Capabilities(s).doc()["providers"]
            provs = [{"provider": k, "mode": c["mode"], "verified": bool(c.get("verified"))} for k, c in caps.items()
                     if c["mode"] in ("connector", "manual")]
            if provs:
                try:
                    out["providers"] = s.answer("integration", "providers", provs, actor, status="derived",
                                                source="capability registry")
                except StudioError as e:
                    out["providers"] = e.to_dict()
            return {"probes": res, "saved": out}
        if act == "compile":
            return s.compile_config(actor)
        if act == "approve-config":
            from .readiness import Readiness
            res = s.approve_config(actor, a.config_version)
            # Phase A is done: Phase B (asset library production) starts now
            return {**res, "next_phase": Readiness(s).phase()}
        if act == "show-config":
            return s.config(a.config_version)
    reg = AssetRegistry(s)
    led = Ledger(s)
    if g == "asset":
        if act == "list":
            return [{"id": x["id"], "type": x["type"], "name": x["name"], "status": x["status"],
                     "profile_status": x["profile_status"], "identity_version": x["identity"]["version"]}
                    for x in reg.list(a.type)]
        if act == "show":
            return reg.get(a.asset)
        if act == "create":
            return reg.create(a.asset, a.type, a.name, actor, reference_set=a.reference_set)
        if act == "profile":
            return reg.update_profile(a.asset, read_json(a.file), actor, identity_change_approved=a.identity_change, reason=a.reason)
        if act == "approve-profile":
            return reg.approve_profile(a.asset, actor)
        if act == "import-source":
            return reg.import_source(a.asset, a.file, actor, a.note)
        if act == "add-slot":
            return reg.add_slot(a.asset, a.slot, actor, required=not a.optional)
        if act == "waive-slot":
            return reg.waive_slot(a.asset, a.slot, actor, a.reason)
        if act == "add-version":
            return reg.add_version(a.asset, a.slot, a.file, actor, origin=a.origin, attempt_id=a.attempt,
                                   upscaled_from=a.upscaled_from, change_kind=a.change_kind, source_ids=_csv(a.sources))
        if act == "assess":
            return reg.assess(a.asset, a.slot, a.ver, actor, a.result, a.notes, _csv(a.gates))
        if act in ("approve", "reject"):
            if act == "approve":
                rec = reg.approve_version(a.asset, a.slot, a.ver, actor, identity_change_approved=a.identity_change, note=a.note)
            else:
                rec = reg.reject_version(a.asset, a.slot, a.ver, actor, a.reason, _csv(a.defects))
            if rec.get("attempt_id"):
                led.mark_output_decision(rec["attempt_id"], "approved" if act == "approve" else "rejected", actor)
            return rec
        if act == "missing":
            return reg.missing(a.asset) if a.asset else [reg.missing(x["id"]) for x in reg.list()]
        if act == "verify":
            return {"problems": reg.verify(a.asset)}
        if act == "sheet":
            return sheets.contact_sheet(s, a.asset, actor, a.group)
        if act == "swatches":
            return dominant_colors(reg.resolve_ref(reg.approved_ref(a.asset, a.slot))["path"])
    if g == "scale":
        sc = scalemod.ScaleRegistry(s)
        if act == "measure":
            return sc.measure(a.asset, actor, slot=a.slot, anatomical_top=a.anatomical_top, eye_level=a.eye_level,
                              chin=a.chin, shoulder_left=a.shoulder_left, shoulder_right=a.shoulder_right)
        if act == "set":
            return sc.set_height(a.asset, a.units, actor)
        if act == "approve":
            return sc.approve(a.asset, actor)
        if act == "chart":
            return sc.chart(actor, include=_csv(a.include) or None, grid=not a.no_grid)
        if act == "lineup":
            return sc.chart(actor, include=_csv(a.include) or None, grid=not a.no_grid, kind="lineup", slot=a.slot)
        if act == "approve-chart":
            return sc.approve_chart(a.ver, actor)
        return sc.doc()
    if g == "registry":
        if act == "approve":
            return scalemod.approve_registries(s, a.ver, actor)
        if act == "show":
            return read_json(s.dir / "registries" / "registries.json", default={"versions": []})
        return scalemod.build_registries(s, actor)
    if g == "readiness":
        from .readiness import Readiness
        r = Readiness(s)
        if act == "except":
            return r.add_exception(a.check, actor, a.reason)
        if act == "revoke":
            return r.revoke_exception(a.check, actor, a.reason)
        if act == "approve":
            return r.approve(actor, a.note)
        if act == "phase":
            return r.phase()
        if act == "exceptions":
            return {"recorded": r.doc()["exceptions"], "in_effect": r.evaluate()["exceptions"]}
        ev = r.evaluate()
        if act == "plan":
            return _plan(ev)
        if not a.all:
            ev["checks"] = [c for c in ev["checks"] if c["status"] != "done"]
        return ev
    if g == "capability":
        c = Capabilities(s)
        if act == "record":
            return c.record(a.provider, actor, mode=a.mode, checks=_json_arg(a.checks), evidence=a.evidence, tool_name=a.tool_name)
        if act == "verify":
            return c.verify(a.provider, actor, a.note)
        if act == "detect-local":
            return c.detect_local(actor)
        return c.doc()
    if g == "cost":
        return led.report(episode=eid, month=a.month)
    if g == "qc":
        if act == "defect":
            return qc.Defects(s).add(actor, a.target, a.gate, a.severity, a.evidence, a.fix)
        if act == "defects":
            return qc.Defects(s).list(a.target)
        if act == "check-video":
            return qc.check_video_spec(a.file, s.config()["sections"], a.duration)
    if g == "attempt":
        if act == "request":
            target, refs, prompt = {}, _csv(a.refs), a.prompt
            if a.prompt_file:
                prompt = pathlib.Path(a.prompt_file).read_text(encoding="utf-8")
            if a.purpose == "asset_reference":
                if not (a.asset and a.slot):
                    raise StudioError("TARGET_REQUIRED", "asset_reference attempts need --asset and --slot")
                target = {"asset": a.asset, "slot": a.slot, "change_kind": a.change_kind or "initial"}
            elif a.purpose in ("keyframe", "video"):
                if not (eid and a.shot):
                    raise StudioError("TARGET_REQUIRED", "shot attempts need --episode and --shot")
                ep = Episode(s, eid)
                card = Shots(ep).get(a.shot)["card"]
                target = {"episode": eid, "shot": a.shot, "scene": card["scene_id"]}
                if not prompt or not refs:
                    pr = Shots(ep).prompt(a.shot, a.purpose)  # raises e.g. KEYFRAME_FIRST
                    prompt = prompt or pr["prompt"]
                    refs = refs or [r["ref"] for r in pr["references"]]
            elif a.purpose == "capability_test":
                target = {"provider": a.provider}
            else:
                target = {"episode": eid} if eid else {}
            if not prompt:
                raise StudioError("PROMPT_REQUIRED", "A generation prompt is required.")
            return led.request(actor, provider=a.provider, model=a.model, purpose=a.purpose, target=target, prompt=prompt,
                               input_refs=refs, estimated_usage=a.estimate, unit=a.unit, diagnosis=a.diagnosis,
                               change=a.change, replace_approved_reason=a.replace_approved_reason)
        if act == "authorize":
            return led.authorize(a.attempt, actor, accept_unknown_cost=a.accept_unknown_cost,
                                 override_retry_limit_reason=a.override_retry_reason)
        if act == "prepare":
            from .adapters import adapter_for
            att = led.get(a.attempt)
            if att["status"] != "authorized":
                raise StudioError("NOT_AUTHORIZED", "Only authorised attempts can be prepared for execution.")
            refs = []
            for r in att["input_refs"]:
                if "/keyframe@v" in r:
                    shot_id = r.split("/")[0]
                    ep = Episode(s, att["episode"])
                    sh = Shots(ep).get(shot_id)
                    kv = sh["outputs"]["keyframe"]
                    refs.append({"ref": r, "path": str(ws.root / kv["versions"][kv["approved_version"] - 1]["file"])})
                else:
                    refs.append({"ref": r, "path": reg.resolve_ref(r)["path"]})
            from .shots import Shots as _S  # noqa
            negative = ["no text", "no watermark", "no redesign of characters", "no change to proportions or colours"]
            return adapter_for(s, att).prepare(att, refs, negative)
        if act == "result":
            return led.record_result(a.attempt, actor, result=a.result, output_file=a.output, actual_usage=a.actual,
                                     unit=a.unit, failure_reason=a.failure_reason, failure_category=a.failure_category,
                                     provider_job_id=a.job_id)
        if act == "cancel":
            return led.cancel(a.attempt, actor, a.reason)
        if act == "list":
            return led.list(status=a.status)
        if act == "show":
            return led.get(a.attempt)
        if act == "reset-retries":
            return {"reset": led.reset_retries(a.target_key, actor, a.reason)}
    if g == "episode":
        if act == "list":
            d = s.dir / "episodes"
            return [read_json(p / "episode.json") | {"stages": None} for p in sorted(d.iterdir()) if (p / "episode.json").exists()] if d.exists() else []
        if not eid:
            raise StudioError("EPISODE_REQUIRED", "No episode selected. Use --episode ID.")
        if act == "create":
            ep = Episode.create(s, eid, a.title, actor, a.owner)
            save_context(episode=eid)
            return ep.status()
        ep = Episode(s, eid)
        if act == "status":
            return ep.status()
        if act == "claim":
            return ep.claim(a.stage, actor, a.takeover)
        if act == "release":
            ep.release(a.stage, actor)
            return {"released": a.stage}
        if act == "submit":
            data = read_json(a.file) if a.file else None
            return ep.submit(a.stage, data, actor, base_dir=str(pathlib.Path(a.file).resolve().parent) if a.file else None)
        if act == "approve":
            return ep.approve(a.stage, a.ver, actor, a.note)
        if act == "reject":
            return ep.reject(a.stage, a.ver, actor, a.reason, _csv(a.defects))
        if act == "revise":
            return ep.revise(a.stage, actor, a.reason)
        if act == "carry-forward":
            return ep.carry_forward(a.stage, actor)
        if act == "data":
            return ep.stage_data(a.stage, approved_only=not a.latest)
    if g in ("shot", "post"):
        if not eid:
            raise StudioError("EPISODE_REQUIRED", "No episode selected. Use --episode ID.")
        ep = Episode(s, eid)
        if g == "post":
            return handoff.build_manifest(ep, actor, preview=a.preview)
        sh = Shots(ep)
        if act == "list":
            return [{"id": x["id"], "status": x["status"], "order": x["card"]["order"], "scene": x["card"]["scene_id"],
                     "duration": x["card"]["duration_seconds"], "keyframe": x["outputs"]["keyframe"]["status"],
                     "video": x["outputs"]["video"]["status"]} for x in sh.list()]
        if act == "show":
            return sh.get(a.shot)
        if act == "prompt":
            return sh.prompt(a.shot, a.kind)
        if act == "add-output":
            return sh.add_output(a.shot, a.kind, a.file, actor, attempt_id=a.attempt, origin=a.origin)
        if act == "assess":
            return sh.assess(a.shot, a.kind, a.ver, actor, a.result, a.notes, _csv(a.gates))
        if act in ("approve", "reject"):
            rec = (sh.approve_output(a.shot, a.kind, a.ver, actor, accept_unverified=a.accept_unverified) if act == "approve"
                   else sh.reject_output(a.shot, a.kind, a.ver, actor, a.reason, _csv(a.defects)))
            if rec.get("attempt_id"):
                led.mark_output_decision(rec["attempt_id"], "approved" if act == "approve" else "rejected", actor)
            return rec
        if act == "revise":
            return sh.revise_output(a.shot, a.kind, actor, a.reason)
        if act == "split":
            return split_shot(ep, a.shot, read_json(a.file), actor, a.reason)
    raise StudioError("UNKNOWN_COMMAND", f"Unhandled command {g} {act}")


def _plan(ev: dict) -> dict:
    """Phase B work plan grouped for people: per group, what is done and what is still missing, in order."""
    groups: dict = {}
    for c in ev["checks"]:
        g = groups.setdefault(c["group"], {"group": c["group"], "done": 0, "excepted": 0, "missing": []})
        if c["status"] == "done":
            g["done"] += 1
        elif c["status"] in ("excepted", "waived"):
            g["excepted"] += 1
        else:
            g["missing"].append({k: c[k] for k in ("id", "label_ar", "detail", "skill", "action", "blocked_by")})
    return {"summary": ev["summary"], "next": ev["next"], "groups": list(groups.values()), "exceptions": ev["exceptions"]}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        result = run(argv)
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, indent=2, default=str))
        return 0
    except StudioError as e:
        print(json.dumps({"ok": False, "error": e.to_dict()}, ensure_ascii=False, indent=2, default=str))
        return 2
