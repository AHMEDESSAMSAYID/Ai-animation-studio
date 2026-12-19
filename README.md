# MA Ocean Animation Studio

إضافة (Plugin) خاصة لـ Claude لإدارة إنتاج مسلسلات الرسوم المتحركة بمساعدة الذكاء الاصطناعي، من إعداد المسلسل حتى تسليم
الحلقة، بواجهة عربية موجَّهة للموظفين غير التقنيين.

A private, reusable Claude plugin that runs AI-assisted cartoon production — from first-run series setup to final
episode delivery — through an Arabic-first, approval-gated workflow. It contains **no series-specific data**: every
series is configured by the employees through the first-run Setup Wizard.

**Status: release candidate `1.2.0-rc.1`. Not production-ready** until the live acceptance tests in
[docs/acceptance.md](docs/acceptance.md) pass in the real Claude environment.

## Install

In Claude Code (CLI or Desktop app, Code tab):

```
/plugin install ma-ocean-animation-studio --marketplace AHMEDESSAMSAYID/ai-enimation-studio
```

or in two steps: `/plugin marketplace add AHMEDESSAMSAYID/ai-enimation-studio` then
`/plugin install ma-ocean-animation-studio@ma-ocean-studio`. On claude.ai / Cowork: *Customize → Plugins → Add →
Add marketplace* (private repositories need the Claude GitHub App). Requires **Python 3.10+**; FFmpeg is recommended.
Full Arabic guide: [docs/ar/installation.md](docs/ar/installation.md).

## Use

Talk to Claude normally — e.g. «ابدأ مسلسلاً جديداً», «أكمل الإعداد», «أنشئ حلقة جديدة», «ما الوضع الحالي؟»,
«اعتمد هذه المرحلة», «كم تبقى من الميزانية؟». The `studio` Skill (Master Orchestrator) reads the stored state, asks only
for missing information and routes to the right specialised Skill. The foundation runs in three phases —
**A** Series Configuration, **B** Asset Library Production (starts automatically after the configuration is approved),
**C** Production Readiness Gate — and episode production stays locked until the engine has verified that every
required asset output really exists and is approved. Employee guide:
[docs/ar/operating-guide.md](docs/ar/operating-guide.md).

## How it works

| Layer | Where | Responsibility |
|---|---|---|
| Skills (19) | `skills/` | Arabic conversation, creative work, visual analysis, prompt writing — always through the engine |
| Agents (3) | `agents/` | Independent QC, continuity and script/child-suitability reviews (advisory) |
| Engine | `lib/studio_engine/`, `scripts/studio.py` | Deterministic state, validation, versioning, approvals, budgets, locking, audit (Python stdlib only) |
| Guard hook | `hooks/` | Blocks direct edits to workspace data so every change goes through the engine |
| Contracts | `config/`, `setup/`, `schemas/`, `integrations/` | Workflow stages, setup questions, JSON Schemas, provider capability templates |
| Knowledge | `knowledge/`, `references/`, `templates/` | Visual standards, cinematography, prompting, identity lock, policy, templates |

Production data lives in a **shared workspace folder outside the plugin and outside Git** (media, versions, ledger,
audit log, backups). See [docs/technical.md](docs/technical.md).

## Develop & test

```
python3 -m pytest tests -q
claude plugin validate .
python3 scripts/build_package.py
```

Tests use synthetic placeholder images and a mock provider — no real characters, no network, no credits.

## Documents

- [docs/ar/installation.md](docs/ar/installation.md) — دليل التثبيت
- [docs/ar/operating-guide.md](docs/ar/operating-guide.md) — دليل تشغيل الموظفين
- [docs/technical.md](docs/technical.md) — technical documentation
- [docs/limitations.md](docs/limitations.md) — known limitations
- [docs/acceptance.md](docs/acceptance.md) — acceptance status (tested / untested / blocked)
- [docs/IMPLEMENTATION_CHECKLIST.md](docs/IMPLEMENTATION_CHECKLIST.md) — audit findings and checklist
- [CHANGELOG.md](CHANGELOG.md) — release notes
