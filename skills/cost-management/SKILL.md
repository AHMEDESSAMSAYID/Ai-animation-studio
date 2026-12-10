---
name: cost-management
description: "Cost Management: generation ledger, monthly/episode/shot budgets per usage unit, remaining budget, unknown-cost handling and spend authorisation."
---
# إدارة التكاليف — Cost Management

- `cost report [--month YYYY-MM]` (with `--episode` for episode budgets). Present per provider and unit; never add
  different units together; show unknown usage as "غير معروف" — not zero — and say remaining budget is an upper bound
  when unknown costs exist.
- Every attempt (including blocked ones) is recorded: provider, model, episode/scene/shot, attempt ID, estimate,
  actual, unit, result, failure reason, approval status.
- Authorisation is given only by the named spend authorisers in the configuration, explicitly, per attempt.
- Budgets come from the approved configuration (budget section). Changing them is a configuration amendment.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
