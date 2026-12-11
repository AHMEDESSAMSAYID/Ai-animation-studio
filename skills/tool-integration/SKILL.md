---
name: tool-integration
description: "Tool Integration Layer: discover the real tools/connectors available in this Claude environment (Nano Banana, Dreamina, voice, storage), record and verify capabilities with evidence, choose connector vs manual handoff; FFmpeg detection; CapCut manual handoff."
---
# طبقة تكامل الأدوات — Tool Integration

1. **Discover, don't assume.** Look at the tools actually available in this session (MCP tool list / connectors).
   Record exactly what you see: `capability record --provider nano_banana|dreamina|... --mode connector --tool-name
   <exact tool name> --checks '<json>' --evidence "<where observed>"`. If no such tool exists, record `--mode manual`.
2. Checks per provider are listed in `capability templates` (reference input, max references, modes, output
   retrieval, native resolution, durations, models, usage unit, error handling). Fill only observed values; unknown
   stays null.
3. **Verification** needs a real, explicitly authorised small test in the user's environment:
   `attempt request --purpose capability_test --provider P --unit U --estimate X --prompt T` → `attempt authorize`
   → run it with the tool → `attempt result --result succeeded --output FILE`. Only then can an admin run
   `capability verify`; the engine refuses (`TEST_REQUIRED`) without a returned file. Capability tests may run
   during the integration section (budget and quality approved). Unverified providers cannot be used for any
   production generation (`provider_verified` gate). Never mark verified from documentation alone.
4. Connector mode is refused by the engine until verified; manual handoff always works.
5. `capability detect-local` records FFmpeg/FFprobe. CapCut Desktop is manual-only (edit manifest handoff).
6. Never invent endpoints, model names, parameter names, prices or authentication. Never store keys in the workspace.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
