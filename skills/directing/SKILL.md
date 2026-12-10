---
name: directing
description: "Directing and Cinematography: scene breakdown, directing plan (blocking, axis of action, screen direction, lighting mood) and the shot list of complete Shot Cards with pinned asset versions."
---
# الإخراج والتصوير — Directing

Read `${CLAUDE_PLUGIN_ROOT}/knowledge/cinematography.md`.

## Scene breakdown (`stages/scene_breakdown`)
One environment per scene, characters, props, time of day, estimated seconds (from scratch timing), beats, continuity
in/out. Scene IDs must equal the script's.

## Directing (`stages/directing`)
Per scene: approach, blocking, axis_of_action, screen_direction, lighting_mood, camera notes, emotional goal. Use the
environment floor plan and camera references.

## Shot list (`stages/shot_list`, Shot Card schema `schemas/shot-card.schema.json`)
- Every shot: IDs, order, duration, characters with exact approved refs (`asset show` → `CHAR/master@vN` or a view/
  expression/pose ref), environment ref, props refs, framing/angle/movement, screen direction, eyeline, lighting,
  initial state, action (+ action_beats), final state, dialogue line IDs, audio cues, transition in/out, continuity.
- Keep shots simple: respect `max_shot_seconds`, `max_actions_per_shot`, `max_characters_per_shot`. Split rather than
  overload (`shot split` after approval).
- The engine refuses unapproved/stale references and unknown dialogue lines. Masters for all scene assets must be
  approved first (stage stays locked otherwise).
- Use the continuity-checker agent on the draft before presenting.
- On approval the engine registers shots and pins asset versions; unchanged shots keep their approved work when the
  list is revised.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
