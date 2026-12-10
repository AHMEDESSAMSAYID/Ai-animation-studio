---
name: post-production
description: "Post Production and Export: ordered edit manifest, subtitles and numbered media for manual CapCut Desktop import, optional FFmpeg rough preview, audio mix, draft submission and verified final export."
---
# ما بعد الإنتاج — Post Production & Export

1. `post manifest [--preview]` after the video stage is approved: creates a handoff folder with numbered clips,
   dialogue audio, `edit-manifest.json`, `edit-list.csv`, `subtitles.srt`, Arabic CapCut import instructions, and an
   optional technical rough preview (FFmpeg).
2. CapCut Desktop has no verified automation: the employee imports manually following README_ar.md.
3. Submit stage `post` with `{edit_manifest, audio_mix, draft_file}` once the employee exports a draft.
4. After final QC approval, the employee exports the master; submit stage `export` with `{file, delivery_targets}`.
   The engine verifies resolution, frame rate, duration and loudness against the series spec (FFprobe required).

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
