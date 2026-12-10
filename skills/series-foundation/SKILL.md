---
name: series-foundation
description: "Series Foundation: reading, explaining and amending the approved, versioned series configuration (series bible) after setup; use when someone asks what the series rules are or wants to change them."
---
# أساس المسلسل — Series Foundation

- Read the active configuration with `setup show-config` (or `--config-version N` for history). Summarise the
  relevant parts in Arabic: audience, objectives, visual direction, cinematography, animation limits, QC rules, budget.
- Configuration versions are immutable and hash-checked. To change something: `setup reopen --section S --reason R`,
  save new answers, re-approve the section and dependants, `setup compile`, then explicit approval.
- Explain the impact before amending: episodes keep the version they were created with (`episode status` warns
  when a newer version exists); characters' locked identities are not changed by configuration amendments.
- Use the configuration as the creative brief for every other skill: educational objectives, forbidden topics and
  child-safety rules are binding.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
