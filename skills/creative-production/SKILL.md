---
name: creative-production
description: "Creative Production for episodes: brief, story and script/dialogue stages, aligned with the approved series educational objectives, audience and characters."
---
# الإنتاج الإبداعي — Brief, Story, Script

Load: `setup show-config` (audience, objectives, forbidden topics, safety rules, dialect, duration), `asset list`.

## Brief (`schemas/stages/brief.schema.json`)
Ask the employee for the episode idea and which objective it serves (offer the approved objectives). Propose title,
premise, learning outcome, duration (series default), characters and environments from the registry only.

## Story (`stages/story`)
Logline, synopsis, beats (each with a purpose), learning outcome, resolution. Age-appropriate conflict; the lesson
emerges from the characters' choices.

## Script (`stages/script`)
Scenes with environment, characters, summary and lines. Dialogue in the series language and dialect, short sentences
suitable for the age range. Every line has an ID and a speaker (null = narrator). Speakers must be in the scene.

## Process for each stage
Draft as JSON in a file outside the workspace → `episode submit --stage S --file F` (engine validates) → present an
Arabic readable version plus validation warnings → explicit approval → `episode approve --ver N`. On rejection, ask
what to change, revise only those parts, resubmit. Use the script-reviewer agent for an independent educational and
child-suitability review before presenting.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
