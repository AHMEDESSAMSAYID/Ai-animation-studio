---
name: production-management
description: "Production Management: status, blockers, next actions, approvals queue, revision impact, team assignments and claims for the two-person team."
---
# إدارة الإنتاج — Production Management

- Foundation: `readiness phase` / `readiness plan` — report phase (A/B/C/production), completed outputs, missing
  outputs, exceptions and the next step. The Production Readiness Gate (`readiness approve`) is a human decision
  after showing `readiness status --all`.
- `next --text` and `episode status`: summarise in Arabic — current stage, waiting approvals, blockers, warnings
  (pinned config/asset versions), shot progress (keyframe/video per shot).
- Before revising, explain the impact: `episode revise` marks downstream stages stale; per-shot revision affects only
  that shot (and its video). Ask for confirmation, then act.
- Team: claim a stage before drafting (`episode claim --stage S`); if someone else holds it, tell the employee who,
  and take over only if they ask (`--takeover`). Release when done.
- The engine serialises writes with a workspace lock; on `LOCKED` wait and retry; on `CONFLICT` reload and redo.
- Never treat the conversation as state; always re-read.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
