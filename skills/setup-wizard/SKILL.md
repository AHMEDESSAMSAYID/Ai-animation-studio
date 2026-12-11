---
name: setup-wizard
description: "First-run Initial Setup Wizard: collects and approves the 12 series configuration sections (identity, audience/education, visual direction, characters, environments, props, voices, cinematography, animation, quality, budget, tool/storage verification), persisting every answer immediately and resuming where it stopped."
---
# معالج الإعداد الأولي — Initial Setup Wizard

Never collect series information during plugin development; only when an employee starts a real series.

## Loop (resumable at any point)
1. `setup next`. Work on `current_section` only (respect `blocked_by`).
2. **Inspect files first.** For `derive_from_files_first`, look at files the employee supplied (images, documents,
   folders). Record what you can observe with `--status derived --source "<file path>"`. Label inferences as
   inferences.
3. **Proposals.** For `confirm_proposals` (plugin technical defaults or your AI proposals saved with
   `--status proposed --actor ai:claude`), show them as a short list and ask the employee to confirm or change them.
   Confirm with `setup confirm --fields …` (employee as actor).
4. **Ask only `ask_user`** fields, a few at a time, in simple Arabic with examples. Never ask anything in
   `already_confirmed_do_not_ask`. Do not ask for technical values you can propose (resolution, formats, retry limit).
5. Save each answer immediately (`setup answer`), so interruption loses nothing.
6. When `ready_for_approval`, show a clear Arabic summary of the section and ask for approval. Then
   `setup approve-section` with the approver's name.
7. Section 12: run `setup autodetect`; discover real provider tools with the tool-integration skill. Unverified
   connectors must be set to `manual` mode.
8. After all 12 sections: `setup compile`, present the configuration, then `setup approve-config --config-version N`
   only on explicit approval.

## Field classifications (setup/sections.json)
required_input · optional_input · derived_from_files · ai_proposed_default · human_approval · technical_config.

## Changes after approval
Use `setup reopen --section S --reason R`; dependants need `setup reapprove`. A new configuration version is
compiled; existing episodes stay pinned to their version.

## Characters / environments / props sections
Only the roster (IDs, names, roles) is needed here; approving the section registers each as an asset. Approving the
section does **not** mean the library exists: profiles, masters, all reference images, scale, chart, lineup and
registries are produced in **Phase B** right after the configuration is approved, and episode production stays locked
until the Production Readiness Gate (Phase C) passes. Tell the employee this when the section is approved.

## After the configuration is approved
`setup approve-config` returns `next_phase` (Phase B). Do not stop: hand over to the studio orchestrator and start
the first item of `readiness plan`.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
