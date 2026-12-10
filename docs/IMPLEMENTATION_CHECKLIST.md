# Repository audit and implementation checklist

## Audit of the inherited repository (commit ca6ba70)
| Finding | Severity | Resolution |
|---|---|---|
| Only executable code was a 30-line CLI (`scripts/studio.py`) with one aggregate setup stage and field-presence checks | Critical | Replaced by `lib/studio_engine` (≈4 000 lines) + 78 tests |
| 25 Skills: 13 stage Skills duplicated 12 module Skills (qc/quality-control, video/video-production, post/post-production, setup/series-foundation …), all one-paragraph contracts | High | Consolidated into 19 Skills mapped to the architecture; duplicates removed |
| `architecture/*.json`, `workflows/production.md`, `setup/questions.json` described features as "contract-defined" with no implementation | High | Implemented; contracts now live in `config/`, `setup/sections.json`, `schemas/`; obsolete spec files removed |
| Setup questions were free-text lists without classification or persistence | High | 12 sections / 68 fields with classification, schema, defaults, incremental persistence |
| Only one schema (shot card) and it lacked most required fields | High | Full Shot Card schema + 14 stage schemas + series config schema, validated, parity-tested |
| No asset registry, hashing, identity lock, versions, scale chart | High | Implemented (`assets`, `scale`, `sheets`) |
| No cost ledger, budgets or authorisation gate; integrations "unverified" | High | Implemented (`costs`, `capabilities`, `adapters`); real connectors still blocked (none available) |
| Single writer, no locking, no backup | High | Lock + rev conflicts + claims + sync-conflict detection + backup/restore |
| No tests | High | pytest suite |
| README mentioned a specific series by name | Low | Removed; a test forbids series-specific content |
| plugin.json lacked author; marketplace minimal | Low | Updated; `claude plugin validate` passes |

## Checklist
- [x] Plugin structure and manifest validation (`claude plugin validate` passes)
- [x] Master Orchestrator (`next`, `studio` Skill)
- [x] Persistent setup engine (12 sections, classifications, resume, amendments, versioned config)
- [x] Typed data schemas and validators
- [x] Asset management (characters, environments, props; identity lock; scale chart; registries; contact sheets)
- [x] Episode and shot workflow engine (14 stages, per-shot keyframes/video, split)
- [x] Approval and revision system (human-only, exact-version, downstream invalidation)
- [x] Generation adapter architecture (verified connector plan, manual handoff, mock)
- [x] Quality control (gate catalogue, technical checks, AI assessment records, defects, retry advice)
- [x] Cost ledger and authorisation gates
- [x] Team collaboration (locking, conflicts, claims, roles, audit, backups)
- [x] Automated tests for critical transitions
- [x] Installation and operating documentation (Arabic), technical docs, limitations, release notes, package builder
- [ ] Live connector discovery & verification — blocked (production environment)
- [ ] Two-machine pilot on the real shared storage — blocked
- [ ] Live Skill conversation pilot in Arabic — pending
