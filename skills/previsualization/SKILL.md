---
name: previsualization
description: "Storyboard and Animatic Production: one storyboard panel per Shot Card and a timed animatic cut to the scratch voice."
---
# المعاينة المسبقة — Storyboard & Animatic

## Storyboard (`stages/storyboard`)
One panel per active shot: `{shot_id, file, notes}`. Panels may be sketches by the employee, simple layouts, or
low-cost generated frames (through the attempt flow). They show framing, positions, screen direction, eyeline —
not final art. The engine checks coverage and image integrity.

## Animatic (`stages/animatic`)
A video of the panels timed to the scratch voice, with `shot_timings` (start/end per shot, no overlaps, all shots).
If FFmpeg is available you may assemble it from panels and audio (a local technical step, no paid tools); otherwise
the employee exports one from CapCut. Review pacing and the learning beat before keyframes.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
