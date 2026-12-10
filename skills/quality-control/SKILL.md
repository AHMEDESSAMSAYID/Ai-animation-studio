---
name: quality-control
description: "Quality Control: run the QC gates (identity, scale, colour, anatomy, clothing, environment and camera continuity, motion, timing, dialogue, audio, educational objectives, child suitability, technical specs), record defects and diagnose failures before retries."
---
# ضبط الجودة — Quality Control

Gates: `qc gates` (config/qc-gates.json). Three separate layers — never merge them:
1. **Technical** (engine): file integrity, dimensions, colour space, durations, frame rate, loudness.
2. **AI assessment** (you or the qc-reviewer agent): visual/contextual review with concrete evidence (what, where,
   compared to which reference). Record with `asset assess` / `shot assess` as `ai:claude`. Advisory only.
3. **Human approval** by a named approver.

- Log defects: `qc defect --target T --gate G --severity blocking|major|minor --evidence E [--fix F]`.
- Diagnose before retry: identify the failing gate and the cause (prompt overload, missing reference, motion too
  complex…), use `qc advice`, change one thing. After the retry limit, escalate or split.
- Final QC stage: record every final gate with evidence; any failing gate blocks submission. Child suitability and
  educational objective must be reviewed against the approved configuration (script-reviewer agent helps).
- Never re-generate unrelated approved assets to fix a local defect.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
