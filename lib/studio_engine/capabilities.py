"""Provider capability registry. Nothing is assumed: capabilities are recorded
from actual discovery in the user's Claude environment and verified by a person
with evidence before any connector-mode generation is allowed."""
from __future__ import annotations

from .media import tools
from .util import StudioError, check_actor, load_plugin_json, now, read_json


def templates() -> dict:
    return load_plugin_json("integrations/providers.json")["providers"]


def needs_live_test(provider: str, rec: dict) -> bool:
    """Generation providers (image, video, voice, unknown) must prove themselves with a real test before they
    count as verified. Local tools and manual-only editing tools do not generate anything."""
    if provider == "mock" or rec.get("mode") == "local_tool":
        return False
    return templates().get(provider, {}).get("kind", "other") not in ("edit", "media")


class Capabilities:
    def __init__(self, series):
        self.series = series
        self.ws = series.ws
        self.path = series.dir / "registries" / "capabilities.json"

    def doc(self) -> dict:
        return read_json(self.path, default={"providers": {}})

    def _save(self, d: dict) -> None:
        self.ws.save_doc(self.path, d, new=not self.path.exists())

    def get(self, provider: str) -> dict | None:
        return self.doc()["providers"].get(provider)

    def is_verified(self, provider: str) -> bool:
        p = self.get(provider)
        return bool(p and p.get("verified"))

    def record(self, provider: str, actor: str, *, mode: str, checks: dict, evidence: str,
               tool_name: str | None = None) -> dict:
        """Record discovered capabilities (unverified). `checks` maps check -> observed value (or null if unknown)."""
        actor = check_actor(actor, human=False)
        tpl = templates().get(provider)
        if tpl and mode not in tpl["allowed_modes"]:
            raise StudioError("MODE_NOT_ALLOWED", f"{provider} supports modes {tpl['allowed_modes']} only.")
        if mode == "browser":
            tool_name = tool_name or checks.get("browser_tool")
            if not tool_name or not checks.get("start_url"):
                raise StudioError("BROWSER_DETAILS_REQUIRED", "Browser mode needs the browser tool actually available in "
                                  "this session (e.g. claude-in-chrome) and the provider's start_url as observed.")
        if mode == "connector" and not tool_name:
            raise StudioError("TOOL_NAME_REQUIRED", "Connector mode needs the exact tool name discovered in this environment.")
        if not evidence:
            raise StudioError("EVIDENCE_REQUIRED", "Describe where these capabilities were observed.")
        with self.ws.lock(actor):
            d = self.doc()
            prev = d["providers"].get(provider)
            d["providers"][provider] = {"provider": provider, "kind": (tpl or {}).get("kind", "other"), "mode": mode,
                                        "tool_name": tool_name, "checks": checks, "evidence": evidence,
                                        "recorded_by": actor, "recorded_at": now(), "verified": False,
                                        "history": ((prev or {}).get("history", []) + ([{k: v for k, v in prev.items() if k != "history"}] if prev else []))}
            self._save(d)
            self.ws.audit(actor, "capability.record", f"{self.series.id}/{provider}", {"mode": mode})
        return d["providers"][provider]

    def verify(self, provider: str, actor: str, note: str) -> dict:
        actor = self.ws.require_role(actor, "admin")
        with self.ws.lock(actor):
            d = self.doc()
            p = d["providers"].get(provider)
            if not p:
                raise StudioError("NOT_RECORDED", f"No capabilities recorded for '{provider}'.")
            tpl = templates().get(provider, {"required_checks": []})
            if p["mode"] == "browser":
                needed = tpl.get("browser_checks", [])
            else:
                needed = tpl["required_checks"] if p["mode"] == "connector" else [c for c in tpl["required_checks"] if c != "tool_name"]
            missing = [c for c in needed if c not in p["checks"]]
            if p["mode"] in ("connector", "browser"):
                must = ("usage_unit", "download_method", "start_url") if p["mode"] == "browser" else ("usage_unit", "output_retrieval")
                missing += [c for c in must if p["checks"].get(c) in (None, "")]
            if missing:
                raise StudioError("INCOMPLETE", f"Verification needs observed values for {sorted(set(missing))}",
                                  missing=sorted(set(missing)))
            evidence = None
            if needs_live_test(provider, p):
                from .costs import Ledger
                tests = [a for a in Ledger(self.series).list()
                         if a["provider"] == provider and a["purpose"] == "capability_test" and a["status"] == "succeeded"
                         and (a.get("output") or {}).get("file") and a.get("mode") == p["mode"]]
                if not tests:
                    raise StudioError("TEST_REQUIRED",
                                      f"'{provider}' can only be verified after a real, authorised capability test in "
                                      f"{p['mode']} mode returned a file (attempt request --purpose capability_test).")
                evidence = {"attempt": tests[-1]["id"], "file": tests[-1]["output"]["file"],
                            "sha256": tests[-1]["output"].get("sha256")}
            p.update(verified=True, verified_by=actor, verified_at=now(), verification_note=note, test_evidence=evidence)
            self._save(d)
            self.ws.audit(actor, "capability.verify", f"{self.series.id}/{provider}", {"note": note})
        return p

    def detect_local(self, actor: str) -> dict:
        t = tools()
        checks = {k: v["available"] for k, v in t.items()}
        rec = self.record("ffmpeg", actor, mode="local_tool", checks=checks,
                          evidence="automatic PATH probe: " + "; ".join(f"{k}={v['version']}" for k, v in t.items()))
        if all(checks.values()):
            with self.ws.lock(actor):
                d = self.doc()
                d["providers"]["ffmpeg"].update(verified=True, verified_by="probe", verified_at=now())
                self._save(d)
                rec = d["providers"]["ffmpeg"]
        return rec
