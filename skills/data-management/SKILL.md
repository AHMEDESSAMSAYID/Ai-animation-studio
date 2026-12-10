---
name: data-management
description: "Persistent Data Management: shared workspace setup, storage verification, backups, verification and recovery, audit log, sync-conflict handling."
---
# إدارة البيانات — Data Management

- Workspace = shared folder outside the plugin (and outside Git). Initialise once (`workspace init`), add teammates
  (`workspace member-add`), verify with `workspace check-storage` (write, read, atomic rename, exclusive create).
- Do not use a sync folder that creates "conflicted copy" files for simultaneous editing; `next` reports such files
  as blockers — stop and resolve with the team (docs/ar/operating-guide.md).
- Backups: `backup create` (metadata; add `--include-media` when storage allows), `backup verify --file Z`,
  `backup restore --file Z --to EMPTY_DIR` (never over live data). Recommend daily backups.
- `asset verify` and config hash checks detect tampering; restore from backup.
- Audit trail: `workspace audit`. Secrets and API keys never go in the workspace or Git.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
