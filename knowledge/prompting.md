# Prompting rules for image and video generation

Prompts are written in English and generated first deterministically from approved data (`shot prompt`). Edit only
for clarity, never to add content that is not in the approved Shot Card or profile.

## Images (keyframes and character references)
- Attach the approved master (and the closest approved view/expression) as reference images whenever the verified
  capability supports reference input. Text alone cannot preserve identity.
- Order: subject + identity lock → pose/expression → framing/angle → environment → lighting → style.
- State what must not change: proportions, palette, clothing, accessories, silhouette extensions.
- Neutral or transparent background for character references; full body visible with safe margin; no text.
- Keep it short. Long adjective lists compete with references and cause drift.

## Video
- Start from the approved keyframe (start frame). Describe motion only; the frame already defines the look.
- One main action, one camera instruction, explicit end state, duration within the verified range.
- Do not describe new characters or objects that are not in the frame.

## Diagnosing failures (change one thing per retry)
| Defect | Likely cause | Targeted change |
|---|---|---|
| Identity drift | missing/weak reference, style words | add master + matching view; remove style adjectives |
| Wrong proportions | reference at different framing | use same-framing reference; state relative height |
| Extra limbs / anatomy | complex pose or occlusion | simplify pose; split action |
| Motion artefacts | too many actions / camera moves | one action; static camera; shorter duration |
| Continuity break | end state not specified | state final position explicitly; use start-end frames if verified |
