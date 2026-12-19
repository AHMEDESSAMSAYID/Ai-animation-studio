# Release notes

## 1.2.0-rc.1 — 2026-12-19
### Added
- **Browser mode**: Claude operates the provider websites itself (Google Flow, Nano Banana / Gemini, Dreamina) in the
  employee's Chrome through Claude in Chrome. `attempt prepare` returns a step-by-step browser plan; capability
  records for browser mode need the observed start URL, download method and usage unit. New provider template
  `google_flow`. The studio Skill checks for Claude Desktop + Claude in Chrome and gives the employee the exact
  install steps in Arabic; the employee only signs in to sites and gives approvals in chat.
- **One project folder**: every media file the engine uses from outside the workspace is moved into
  `inbox/collected/DATE/` (hash checked, logged in `.studio/files.jsonl`, original removed). `files where|strays|
  collect` move browser downloads from Downloads/Desktop into `inbox/ATTEMPT/`; `next` blocks while downloads of an
  open attempt are still outside the project.
- 6 tests (103 total).

## 1.1.0-rc.1 — 2026-12-11
### Added
- Foundation reorganised into three phases managed by the Master Orchestrator: **A** Series Configuration →
  **B** Asset Library Production (starts automatically when the configuration is approved) → **C** Production
  Readiness Gate. `next` reports the phase, completed outputs, missing outputs and the next step (`summary_ar`).
- `readiness` engine module and commands (`phase`, `plan`, `status`, `except`, `revoke`, `exceptions`, `approve`).
  Checks look at real approved files: profile, master, every reference slot, current contact sheet, approved heights,
  approved and current scale chart and Character Lineup, approved and current registries (colour bible, material,
  lighting, proportion), file integrity, verified production tools.
- `episode create` is refused (`NOT_READY`) until the gate is signed and still satisfied; regressions relock it.
- Exceptions only by an admin with a written reason; masters, profiles, integrity and the configuration can never be
  excepted. Reference-slot exceptions are recorded as slot waivers.
- Character Lineup (`scale lineup --slot …`), chart approval (`scale approve-chart`), versioned and hash-checked
  registries with approval (`registry approve`), contact-sheet index.
- Real provider verification: `capability_test` attempts (allowed during the integration section), `capability verify`
  refuses generation providers without a returned test file (`TEST_REQUIRED`); every production generation requires a
  verified provider (`provider_verified` gate).
- 11 new automated tests (97 in total).

### Compatibility
- Existing workspaces and setup answers are kept as they are; no migration step. New files are created on first use.

## 1.0.0-rc.2 — 2026-12-11
### Added
- Turn-based shared sync through a private Git/GitHub repository for teams in different places (`sync enable|join|
  status|start|save|finish|release|enable-lfs`). Engine writes are refused without the turn; fast-forward only, no
  automatic merges; Git LFS for media; local-only files (locks, backups) are never shared.
- 8 automated tests (two clones and a bare remote); 86 tests in total.

## 1.0.0-rc.1 — 2026-12-10
Release candidate. **Not production-ready** until the pilot in docs/acceptance.md passes.

### Added
- Deterministic engine `lib/studio_engine` (Python stdlib) with JSON CLI `scripts/studio.py`.
- Master Orchestrator `next` command and `studio` Skill: state → phase → Skill → missing information → next actions.
- Initial Setup Wizard: 12 sections, 68 classified fields, incremental persistence, resume without re-asking,
  section approvals with dependencies and cross-checks, amendments, immutable hash-checked configuration versions.
- Asset management for characters, environments and props: immutable hashed sources, versioned slots, technical QC,
  master-first rule, identity lock with identity versions, waivers, verification, contact sheets.
- Scale registry and programmatic scale chart (uniform scaling, common ground line, anatomical vs silhouette height),
  proportion registry, colour bible (estimated swatches), material and lighting guides.
- 14-stage episode workflow with schemas, cross-validation, media ingestion, exact-version human approval, rejection,
  revision with downstream invalidation, carry-forward, stage claims.
- Shot Cards, shot registration with content hashes (unchanged shots keep approvals), per-shot keyframe/video outputs,
  deterministic English prompts, shot splitting.
- Generation attempts, cost ledger, budgets per unit and scope, unknown-cost handling, retry limit with diagnosis,
  named spend authorisation; manual handoff and verified-connector adapters; mock adapter for tests.
- QC gate catalogue, video/audio technical checks, defect log, retry advice.
- CapCut Desktop handoff (edit manifest, CSV, SRT, numbered media, Arabic instructions, FFmpeg rough preview).
- Workspace locking, revision conflicts, sync-conflict detection, roles, audit log, backup/verify/restore.
- PreToolUse guard hook blocking direct edits to workspace data.
- 19 Skills, 3 advisory agents, knowledge files, templates, Arabic installation and operating guides, technical
  documentation, known limitations, acceptance matrix, package builder.
- 78 automated tests.

### Removed
- Duplicated stage Skills, specification-only architecture files and the v0.1 CLI.
