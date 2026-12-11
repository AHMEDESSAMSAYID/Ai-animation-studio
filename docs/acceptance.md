# Acceptance status

Legend: **Tested** = automated test passes in CI-like environment (Linux, Python 3.13, FFmpeg present, synthetic
fixtures, mock provider). **Untested** = implemented but not exercised automatically. **Blocked** = needs the real
Claude environment, real connectors or explicit authorisation.

Run: `python3 -m pytest tests -q` → 78 passed (this release).

| Requirement | Status | Evidence |
|---|---|---|
| Clean installation (stdlib only, fresh process) | Tested | `test_cli_subprocess_clean_install` (`python -S`) |
| Plugin manifest / marketplace / skills / agents / hooks structure | Tested | `test_manifest_and_marketplace`, `test_every_workflow_skill_exists_and_has_frontmatter`, `test_claude_plugin_validate` (`claude plugin validate` passed) |
| Install from GitHub marketplace in Claude Code / Desktop | Blocked | must be done by the team on their machines (private repo access) |
| First-run initialisation | Tested | `test_first_run_detects_missing_configuration` |
| Partial setup persistence & resumption | Tested | `test_partial_setup_is_persisted_and_resumable` |
| No repeated confirmed questions | Tested | `already_confirmed_do_not_ask`, `test_confirmed_answer_cannot_be_silently_overwritten`, `test_config_is_reused_not_reasked` |
| Approved configuration reuse, versioning, amendment | Tested | `test_full_setup_generates_versioned_config_and_registers_assets`, `test_amendment_creates_new_version_and_reopens_dependants`, `test_config_tamper_detected` |
| Missing or corrupt references | Tested | `test_corrupt_and_missing_references`, `test_source_reference_immutable_and_hashed` |
| Invalid state transitions | Tested | `test_invalid_transitions_and_approval_rules`, `test_shot_list_blocked_until_masters_approved` |
| Approval requirements (human, exact version) | Tested | `test_ai_actor_cannot_confirm_or_approve`, `test_invalid_transitions_and_approval_rules` |
| Revision & dependency invalidation | Tested | `test_revision_invalidates_downstream_only`, `test_per_shot_revision_and_split` |
| Character identity protection | Tested | `test_identity_lock`, `test_master_first_rule` |
| Scale chart assembly | Tested | `test_scale_chart_programmatic` (uniform scale, ground line, anatomical vs silhouette) |
| Budget rejection | Tested | `test_budget_rejection_and_units` |
| Unknown cost handling | Tested | `test_unknown_cost_stays_unknown` |
| Retry policy & diagnosis | Tested | `test_retry_needs_diagnosis_and_limit`, `test_do_not_regenerate_approved_reference` |
| Provider adapter failure / manual handoff | Tested (mock + manual) | `test_provider_adapter_failure_and_manual_handoff`, `test_connector_requires_verified_capability` |
| Shared workspace concurrency | Tested (single host, 4 processes) | `test_concurrent_writers_serialised`, `test_lock_held_and_stale_lock`, `test_out_of_band_edit_detected`, `test_team_claims`, `test_sync_conflict_copies_block` |
| Concurrency across two machines on the real shared folder | Blocked | needs the team's storage; run `workspace check-storage` on both machines and a two-person pilot |
| Backup & recovery | Tested | `test_backup_and_recovery` |
| Episode workflow completion (brief → export) | Tested | `test_full_episode_to_export` |
| Media handoff (CapCut manifest, SRT, numbered media, preview) | Tested | `test_full_episode_to_export` |
| Workspace guard hook | Tested (script level) | `test_guard_hook_blocks_direct_workspace_edits`; live hook firing inside Claude: Untested |
| Schema validator correctness | Tested | parity with `jsonschema` (`test_mini_validator_agrees_with_jsonschema`) |
| Skills load in Claude Code | Tested (live) | `claude -p --plugin-dir .` listed all 19 Skills |
| Orchestrator + setup wizard start in a live Arabic conversation | Partially tested (live, one session) | Headless Claude Code session: created workspace and series, stored 4 given answers as `confirmed` by the employee, asked only the missing identity fields, approved nothing |
| Full conversational flow (all sections, approvals, episodes, natural-language routing) | Untested | follow the pilot script below |
| Agents (qc-reviewer, continuity-checker, script-reviewer) | Untested | advisory prompts; verify in pilot |
| Nano Banana / Dreamina connector discovery and verification | Blocked | no such connectors in the development environment; never assumed |
| Real paid generation (small approved test) | Blocked | requires explicit authorisation in the production environment |
| CapCut import of the handoff folder | Blocked | manual step on the editing workstation |
| Windows / macOS engine run | Untested | engine is OS-independent stdlib Python; only Linux was exercised |

## Pilot script (production environment, with authorisation)
1. Install the plugin on both machines; create the workspace on the shared folder; `workspace check-storage` on both.
2. Run the setup wizard for the real series; confirm no question is repeated after interrupting and resuming.
3. Discover the real image/video tools; record capabilities; run ONE small authorised generation per provider;
   verify capabilities with evidence.
4. Build one character's full reference set and the scale chart; review identity lock behaviour.
4b. Complete Phase B for the real roster (or record admin exceptions with reasons); confirm `episode create` is
    refused before `readiness approve` and allowed after; change a master identity and confirm production relocks.
5. Produce a 60–90 second pilot episode end to end; both employees work on different stages simultaneously.
6. Import the handoff into CapCut; export; pass final QC and export verification.
7. Restore a backup into an empty folder and open it.

Only after these steps pass may the release be labelled production-ready.
