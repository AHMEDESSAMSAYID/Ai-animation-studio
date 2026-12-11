---
name: environment-management
description: "Environment Management: recurring locations with master establishing view, floor plan, entrances/exits, landmarks, camera-angle references, scale anchors, lighting and time-of-day variants, kept continuous across episodes."
---
# إدارة البيئات — Environment Management

- Inventory first: `asset show --asset ENV`, import supplied images/plans (`asset import-source`).
- Profile (`asset profile`): spatial_layout, entrances_exits, landmarks, lighting_conditions, scale_anchors
  (e.g. door height in anchor units), time_of_day_variants. Spatial facts are identity fields: after the master is
  approved they change only with explicit identity approval.
- Slots: master (establishing), plan.floor (a top-down plan; may be drawn programmatically or by the employee),
  camera.reverse, camera.alternate, scale.anchor (character next to a landmark), lighting.default; add lighting.day /
  evening / night only when the series needs them.
- Master first, then derivatives from the approved master as reference. Record camera positions on the floor plan so
  the directing skill can respect the axis of action and screen direction.
- Continuity across episodes: shot cards pin exact environment versions; a new approved version does not alter
  episodes already pinned.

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
