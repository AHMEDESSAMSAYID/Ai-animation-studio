---
name: data-management
description: "Persistent Data Management: shared workspace setup (shared folder, or turn-based sync through a private GitHub repository for teams in different places), storage verification, backups, recovery, audit log, sync-conflict handling."
---
# إدارة البيانات — Data Management

- Workspace = shared folder outside the plugin (and outside Git). Initialise once (`workspace init`), add teammates
  (`workspace member-add`), verify with `workspace check-storage` (write, read, atomic rename, exclusive create).
- Do not use a sync folder that creates "conflicted copy" files for simultaneous editing; `next` reports such files
  as blockers — stop and resolve with the team (docs/ar/operating-guide.md).
- **Team in different places — shared sync through a private GitHub repository** (turn-based, one writer at a time):
  1. Admin creates an EMPTY **private** repository (GitHub → New repository → Private, no README) and invites the
     colleague as collaborator. Git (and Git LFS for media; included in Git for Windows) must be installed and the
     employee signed in to GitHub on their computer (Git asks once in the browser).
  2. Admin: `sync enable --remote https://github.com/OWNER/REPO.git` (commits and uploads the workspace, holds the turn),
     then `workspace member-add` for the colleague, then `sync finish`.
  3. Colleague: `--actor "NAME" sync join --remote URL --to EMPTY_FOLDER` (downloads it and saves the context).
  4. Daily: `sync status` → `sync start` → work → `sync finish`. Changes are refused (`NOT_YOUR_TURN`) without the turn.
  - Errors: `TURN_TAKEN` (colleague working: wait), `PUSH_REJECTED` (no internet / no access: work stays on this
    computer; retry), `DIVERGED` (both copies changed after a forced release: nothing was merged or lost; stop and
    have the admin reconcile — never delete either copy), `FILE_TOO_LARGE` (install Git LFS, `sync enable-lfs`).
  - Do not use a separate repository for anything else; never put API keys in the workspace. This repository is the
    production data repository, NOT the plugin source repository.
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
