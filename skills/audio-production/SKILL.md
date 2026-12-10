---
name: audio-production
description: "Audio Production: scratch voice and timing for every script line, final voice, music and SFX cue sheets, loudness targets; manual handoff for voice tools unless an integration is verified."
---
# إنتاج الصوت — Audio Production

## Scratch voice & timing (stage `scratch_voice`)
- Every script line needs a track: `{line_id, file, duration_seconds}`. Sources: the employee's recording, a TTS tool
  the employee uses, or a verified connector. Use only voices whose rights are confirmed in setup (voices section).
- The engine checks every line is covered and (with FFprobe) compares declared vs measured durations.
- Line IDs never change when a final voice replaces scratch, so timing and shots stay valid.

## Final audio
- Music/SFX/ambience come from shot `audio_cues`. Build a cue list for post-production.
- Loudness and peak targets come from the quality section (defaults proposed −16 LUFS, −1 dBTP); `qc check-video`
  measures them on the final file when FFmpeg is installed.
- Paid voice generation follows the same attempt/authorisation flow (`--purpose audio`).

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
