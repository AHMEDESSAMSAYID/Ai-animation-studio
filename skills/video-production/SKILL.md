---
name: video-production
description: "Video Production: per-shot clips with Google Flow / Dreamina (operated by Claude in Chrome, or the verified video tool) from approved keyframes and Shot Cards, with authorised attempts, diagnosis before retry and per-shot approval."
---
# إنتاج الفيديو — Video Production

- A clip may only be generated for a shot whose keyframe is approved (engine-enforced).
- Prompt: `shot prompt --shot ID --kind video` (start frame first in references; action beats; camera; end state;
  duration). Keep one main action; do not overload. Use start/end-frame or multi-reference modes only if the
  capability record verifies them.
- Duration/resolution/model must be values recorded in the capability registry; do not invent model names.
- Attempt flow identical to image-production (request → authorise → prepare → result). In browser mode you run the
  provider site (Google Flow, Dreamina…) yourself with Claude in Chrome: upload the approved keyframe as start frame,
  paste the prompt, set the recorded model/duration, generate once, download, `files collect --attempt ATT`, then
  `attempt result`. The employee only signs in to the site and gives approvals in chat.
- Technical QC (FFprobe): readable stream, duration ≥ shot duration − tolerance (longer clips are trimmed in edit),
  aspect. Then AI assessment of motion, identity, continuity; human approval per shot.
- When all active shots are approved: `episode submit --stage video` (no file) and request stage approval.
- To redo one shot: `shot revise --shot ID --kind video --reason R` — other shots are untouched.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
