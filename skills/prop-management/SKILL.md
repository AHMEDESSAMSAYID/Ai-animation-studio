---
name: prop-management
description: "Prop Management: recurring props with stable IDs, reference views, dimensions and relative scale, materials/colours, interaction rules, state variants, version and approval status."
---
# إدارة الأدوات — Prop Management

- Profile: dimensions (in anchor units, e.g. "ball diameter = 12u"), materials, colors, interaction_rules (who holds it,
  how, with which hand), owner_id, state_variants (open/closed, full/empty).
- Slots: master, view.front, view.side, view.back; add `state.*` slots per state with `asset add-slot`.
- Master first; derivatives from the approved master. Verify scale against the character scale chart (a prop held by
  a character must match hand size).
- Shot cards reference props as `PROP/master@vN` (or a state slot) and declare the state in `props[].state`.

## Readiness (Phase B)
Every recurring item of the approved roster needs: imported originals (or an admin exception), approved profile,
approved master, every reference slot approved or waived with a reason, and a current contact sheet
(`asset sheet --asset ID`). `readiness plan` shows what is missing; episodes stay locked until the gate passes.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
