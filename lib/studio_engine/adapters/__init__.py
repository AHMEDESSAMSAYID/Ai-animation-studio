"""Provider adapters.

The engine never calls paid services itself. An adapter turns an *authorised*
attempt into an execution package:

* ConnectorAdapter – a call plan for Claude to execute with the exact tool name
  recorded and verified in the capability registry (MCP connector in the user's
  Claude environment). Argument names are not invented: if the verified record
  has an `argument_map`, it is applied; otherwise Claude must map fields to the
  verified tool schema it can see.
* ManualHandoffAdapter – a folder with prompt, negative prompt, reference files
  and Arabic instructions for an employee to run in the provider's own UI.
* MockAdapter – deterministic fake outputs for tests (test mode only).
"""
from __future__ import annotations

import os
import pathlib
import shutil

from ..capabilities import Capabilities, templates
from ..media import write_png
from ..util import StudioError, atomic_write_json, atomic_write_text, now


class BaseAdapter:
    mode = "base"

    def __init__(self, series):
        self.series = series

    def prepare(self, att: dict, references: list[dict], negative: list[str]) -> dict:
        raise NotImplementedError


class ManualHandoffAdapter(BaseAdapter):
    mode = "manual"

    def prepare(self, att, references, negative):
        out = self.series.dir / "media" / "handoff" / "attempts" / att["id"]
        (out / "references").mkdir(parents=True, exist_ok=True)
        copied = []
        for i, r in enumerate(references, 1):
            src = pathlib.Path(r["path"])
            if not src.exists():
                raise StudioError("FILE_MISSING", f"Reference file missing: {src}")
            dest = out / "references" / f"{i:02d}_{r['ref'].replace('/', '_').replace('@', '_')}{src.suffix}"
            shutil.copy2(src, dest)
            copied.append(str(dest))
        atomic_write_text(out / "prompt.txt", att["prompt"] or "")
        atomic_write_text(out / "negative.txt", "\n".join(negative))
        tpl = templates().get(att["provider"], {})
        lines = ["# تسليم يدوي لمحاولة توليد", "",
                 f"- رقم المحاولة: {att['id']}", f"- المزود: {tpl.get('label_ar', att['provider'])}",
                 f"- النموذج: {att.get('model') or 'كما هو مسجل في سجل القدرات'}",
                 f"- الوحدة والتقدير: {att['estimated_usage'] if att['estimated_usage'] is not None else 'غير معروف'} {att['unit']}",
                 "", "## الخطوات",
                 "1. افتح أداة المزود بحسابك المعتمد.",
                 "2. ارفع ملفات المراجع من مجلد references بالترتيب المرقّم.",
                 "3. انسخ النص من prompt.txt كما هو، وأضف القيود من negative.txt إن كانت الأداة تدعمها.",
                 "4. لا تغيّر الإعدادات المسجلة (المدة، الدقة، النموذج).",
                 "5. نزّل الناتج الأصلي دون ضغط وأعطه لـ Claude مع الاستهلاك الفعلي الظاهر في الأداة.",
                 "6. إذا فشلت العملية، انسخ رسالة الخطأ كما هي.", "",
                 "لا تعِد المحاولة قبل أن يسجّل Claude النتيجة ويشخّص السبب."]
        atomic_write_text(out / "README_ar.md", "\n".join(lines) + "\n")
        atomic_write_json(out / "attempt.json", {k: att[k] for k in ("id", "provider", "model", "purpose", "target", "unit",
                                                                     "estimated_usage", "prompt_hash")})
        return {"mode": "manual", "handoff_dir": str(out), "references": copied,
                "instructions_file": str(out / "README_ar.md")}


class ConnectorAdapter(BaseAdapter):
    mode = "connector"

    def prepare(self, att, references, negative):
        cap = Capabilities(self.series).get(att["provider"])
        if not cap or cap["mode"] != "connector" or not cap.get("verified") or not cap.get("tool_name"):
            raise StudioError("NOT_VERIFIED", f"No verified connector for '{att['provider']}'. Use manual handoff.")
        fields = {"prompt": att["prompt"], "negative_prompt": "; ".join(negative), "model": att.get("model"),
                  "reference_files": [r["path"] for r in references]}
        amap = cap["checks"].get("argument_map")
        plan = {"mode": "connector", "tool_name": cap["tool_name"], "fields": fields,
                "argument_map": amap,
                "instructions": ("Call exactly this verified tool. " +
                                 ("Use argument_map to name parameters. " if amap else
                                  "Map the fields to the tool's own parameter schema as shown in this environment; "
                                  "do not invent parameters. ") +
                                 "Download the output to a local file, then record the result with the attempt ID, "
                                 "the actual usage reported by the provider (or leave it unknown) and any error text."),
                "reference_input_supported": cap["checks"].get("reference_image_input")}
        if plan["reference_input_supported"] is False and references:
            plan["warning"] = "Verified capability says reference images are NOT supported: identity cannot be anchored."
        return plan


class MockAdapter(BaseAdapter):
    mode = "mock"

    def prepare(self, att, references, negative):
        if os.environ.get("STUDIO_TEST_MODE") != "1" and not self.series.setting("integration", "test_mode"):
            raise StudioError("FORBIDDEN", "Mock adapter is available in test mode only.")
        out = self.series.dir / "media" / "mock" / f"{att['id']}.png"
        size = int(os.environ.get("STUDIO_MOCK_SIZE", "64"))
        write_png(out, size, size, lambda x, y: (40, 120 + (x % 50), 200, 255))
        return {"mode": "mock", "output_file": str(out), "note": "synthetic test output, not a real generation"}


def adapter_for(series, att: dict) -> BaseAdapter:
    if att["provider"] == "mock":
        return MockAdapter(series)
    cap = Capabilities(series).get(att["provider"])
    if cap and cap["mode"] == "connector" and cap.get("verified"):
        return ConnectorAdapter(series)
    return ManualHandoffAdapter(series)
