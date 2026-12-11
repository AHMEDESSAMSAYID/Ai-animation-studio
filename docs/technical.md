# Technical documentation

## 1. Design principles
- **Deterministic engine, AI for creative work.** File operations, validation, versioning, state transitions,
  budgets, approvals, locking and audit are Python code (`lib/studio_engine`). Claude (Skills/agents) does dialogue,
  creative writing, visual analysis, prompt refinement and contextual QC — and acts only through engine commands.
- **Stored state is the source of truth**, never conversation memory. Every command re-reads the workspace.
- **Nothing is assumed about external tools.** Capabilities are recorded from discovery and verified with evidence;
  otherwise manual handoff.
- **Generic.** No series data ships with the plugin; a test (`test_no_series_specific_content_in_plugin`) guards this.
- **Standard library only** at runtime (Python ≥ 3.10). Pillow is used opportunistically (PNG scale charts, JPEG
  pixel measurement); FFmpeg/FFprobe for media checks.

## 2. Repository layout
```
.claude-plugin/        plugin.json, marketplace.json
skills/<name>/SKILL.md 19 Skills (studio = Master Orchestrator)
agents/                qc-reviewer, continuity-checker, script-reviewer
hooks/                 PreToolUse guard (deny direct edits to workspace data)
lib/studio_engine/     engine package
scripts/studio.py      engine entry point; scripts/build_package.py
config/                workflow.json (14 stages), asset-requirements.json, qc-gates.json
setup/sections.json    12 wizard sections, 68 classified fields
schemas/               series-config, shot-card, common, stages/*.schema.json
integrations/          providers.json (capability templates, unverified)
knowledge/ references/ templates/   standards, policy, identity lock, profile & shot-card templates
tests/                 pytest suite (synthetic fixtures, mock provider)
docs/                  Arabic guides, technical docs, limitations, acceptance
```

## 3. Engine modules
| Module | Responsibility |
|---|---|
| `util` | `StudioError` codes, ID/actor validation (reserved AI names cannot approve), atomic JSON writes (fsync + rename), hashing |
| `schema` | JSON Schema 2020-12 subset validator; parity-tested against `jsonschema` |
| `workspace` | workspace marker, members/roles (`producer`, `approver`, `spender`, `admin`), exclusive write lock (O_EXCL lockfile, stale-lock breaking for dead local PIDs or age > 600 s), `rev`-checked writes (CONFLICT on out-of-band edits), audit log, sync-conflict detection, storage probe |
| `series` | series lifecycle, setup wizard (incremental answers with status `proposed/confirmed/derived`, history, reasons for changes), section approvals with dependency order and cross-checks, reopen/reapprove, config compile → approve (immutable, hash-checked versions) |
| `assets` | asset registry for characters/environments/props: immutable hashed sources, slot versions, technical QC on ingest, master-first, identity lock and identity versions, waivers, verification |
| `scale` | measurements from approved images (bbox, anatomical vs silhouette top, eye level, head ratio, shoulders), approved relative heights (anchor = 100), programmatic SVG/PNG chart with uniform scale and common ground line, registries (colour bible, material, lighting, proportions) |
| `sheets` | contact sheets from approved slot images |
| `media` | image parsing (PNG CRC/IEND, JPEG SOI/EOI/SOF, WebP RIFF), colour-space tags, stdlib PNG decoder, foreground bbox, swatches, ffprobe/loudness wrappers, PNG writer |
| `episodes` | 14-stage workflow, prerequisites, schema + cross-validation per stage, ingest of referenced media (copied, hashed, read-only), submit/approve(version-exact)/reject/revise/carry-forward, downstream invalidation, claims |
| `shots` | shot-list validation (limits, refs approved & current identity, dialogue IDs), shot registration with content hash (order excluded), per-shot keyframe/video outputs with technical QC, approval rules (keyframe before video, stale-card detection), per-shot revision, deterministic English prompts, shot split |
| `costs` | attempts ledger, gate (capability, unit declared, inputs approved, retry limit, diagnosis, budgets per scope/unit, unknown-cost policy), authorisation by named spend authorisers, results only for authorised attempts, reports per provider/unit |
| `adapters` | manual handoff package, verified-connector call plan, mock (test mode only) |
| `capabilities` | provider capability records, verification requirements, FFmpeg detection |
| `qc` | gate catalogue, video/audio spec checks, defect log, retry advice |
| `handoff` | CapCut edit manifest (JSON + CSV + SRT + Arabic README), numbered media, optional FFmpeg preview |
| `backup` | zip backups with hash manifest, verification, restore into empty folder only |
| `readiness` | foundation phases A/B/C, Production Readiness Gate: per-asset/per-slot checks against approved files, hashes, identity versions and fingerprints (contact sheets, scale chart, lineup, registries), verified tools, admin exceptions with reasons, gate approval over a signed state hash; `episode create` calls `require_ready()` |
| `orchestrator` | local context (`${CLAUDE_PLUGIN_DATA}/context.json`), `next` decision procedure, Arabic summary |
| `cli` | argparse front end; JSON output; exit code 2 on refusal |

## 4. Workspace data layout
```
<workspace>/
  studio-workspace.json            members, roles, settings, rev
  .studio/audit.jsonl              append-only audit log; write.lock; lock-breaks.jsonl
  backups/backup-*.zip
  series/<SERIES>/
    series.json                    status, config versions
    setup/state.json               answers + history, section states
    config/series-config.vNNN.json immutable approved configurations (read-only, content hash)
    assets/<ASSET>.json            profile, identity, sources, slots/versions
    readiness.json                 exceptions (who/when/why), gate approval with signed state hash, history
    registries/                    scale.json (charts + lineups, fingerprints, approvals), capabilities.json,
                                   registries.json + versions/vNN/ (colour/material/lighting/proportion, hashed),
                                   charts/, sheets/ (+ sheets/index.json)
    media/capability_tests/        files returned by real capability tests (evidence for verification)
    episodes/<EP>/episode.json     stages, versions, approvals, asset pins, claims
    episodes/<EP>/stages/<stage>.vNNN.json   submitted drafts (read-only once approved)
    episodes/<EP>/shots/<SHOT>.json          card, card hash, keyframe/video versions
    ledger/attempts/ATT-*.json, ledger/events.jsonl, ledger/defects.jsonl
    media/                         sources, versions, episode media, handoff packages (never in the plugin repo; in Git-sync mode shared through Git LFS)
```

## 5. State machines
**Setup section:** not_started → in_progress → approved; approved → in_progress (reopen, reason) and dependants →
needs_reapproval. **Configuration:** none → pending_approval → approved (vN); amendment_in_progress → new version.

**Episode stage:** locked → ready (inputs approved + prerequisites) → submitted (schema + cross-validation) →
approved | rejected; revise(stage) → ready and every downstream approved/submitted/rejected stage → stale;
stale → submitted via carry-forward (same content, needs re-approval) or new draft.

**Asset slot version:** candidate | rejected (technical QC) → approved (approver; master first; current identity) →
superseded; identity change → approved derivatives become needs_review.

**Shot output:** pending → candidate → approved | rejected; card change → stale; revise → pending (video of that shot
→ stale). Video requires approved keyframe; clips generated from a superseded keyframe cannot be approved.

**Attempt:** requested | blocked → authorized → succeeded | failed; requested/blocked/authorized → cancelled.

**Foundation:** A (setup sections → configuration approved) → B (asset library: every check of `readiness status`
done or excepted) → C (gate signed by an approver over the current state hash) → production. Any regression
(identity change, modified file, new height, stale chart/registries, new exception) leaves production: new episodes
are refused (`NOT_READY`) until the library is complete again and the gate is re-signed. Existing episodes keep their
pinned versions.

## 6. Paid execution gate (all must pass)
1. Capability recorded; connector mode only if verified; mock only in test mode. Every non-mock production attempt
   needs the provider **verified by a real capability test** (`purpose=capability_test`, authorised, returned a file;
   `capability verify` refuses without it) or an admin exception `tool:PROVIDER`.
2. Unit declared for the provider in the approved budget; matches the provider's recorded unit.
3. Inputs approved (profile & master for references; approved shot list; keyframe before video; never regenerate an
   approved slot/output without an explicit revision).
4. Retry limit (configurable, proposed 3) — override only by an approver with a reason; diagnosis + planned change
   required after a failure or rejection.
5. Budgets: monthly (required), episode and shot (optional) per unit, counting actual usage + reservations of
   authorised attempts. Unknown estimates need explicit acceptance (or are blocked by policy).
6. Explicit authorisation by a member who is both `spender` and listed in `spend_authorizers`.
7. Results can be recorded only for authorised attempts; outputs are ingested and technically checked automatically.

## 7. Concurrency model (two-person team)
- One exclusive write lock per workspace, held only for the duration of a command; readers never block.
- Every document has `rev`; writes compare on-disk `rev` (CONFLICT if changed by anything else).
- Stage claims prevent two people drafting the same stage; takeover is explicit and audited.
- Approvals name the exact version reviewed; approving a different/newer version is refused.
- Requirements on storage: atomic rename and exclusive create (checked by `workspace check-storage`). Cloud sync
  folders do not provide these guarantees across machines; their conflict copies are detected and block work.

### Git sync mode (sync.py)
For members in different places. `settings.sync.mode = "git"` in `studio-workspace.json`; `.studio/turn.json` (committed)
names the single member allowed to write. `Workspace.lock()` refuses (`NOT_YOUR_TURN`) any engine write by anyone else,
so the two clones can never diverge in normal use. `sync start` fetches, fast-forwards, writes the claim and pushes;
a rejected push (someone claimed first) resets only the claim commit. Only `merge --ff-only` is ever used; divergence
(possible only after an admin's forced release) stops with `DIVERGED` and changes nothing. `.gitignore` excludes
locks, probes, temp files and `backups/`; Git LFS tracks media when installed; files over 50 MB without LFS are refused.

## 8. Extending
- New stage: add to `config/workflow.json`, add `schemas/stages/<id>.schema.json`, optional cross-checks in
  `Episode._cross_validate`, tests.
- New provider: add a template in `integrations/providers.json`; record/verify capabilities per series; adapters stay
  generic (connector plan / manual handoff).
- New setup field: `setup/sections.json` (classification + schema); config schema if required.
