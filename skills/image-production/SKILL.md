---
name: image-production
description: "Image Production: generate or import reference images and per-shot keyframes from approved inputs with Nano Banana / Google Flow (operated by Claude in Chrome, or the verified tool), through budget-authorised attempts; never regenerate approved images."
---
# إنتاج الصور — Image Production

Read `${CLAUDE_PLUGIN_ROOT}/knowledge/prompting.md`.

## Before any generation
1. Inputs approved: master (for derivatives), approved shot list (for keyframes). `asset missing` / `shot list`.
2. Provider verified by a real capability test (`capability show` → `verified: true`, with `test_evidence`). The
   engine blocks every production attempt for an unverified provider. A prepared prompt is not an output.
3. Prompt: for keyframes use `shot prompt --shot ID --kind keyframe` (deterministic, from the approved Shot Card);
   refine wording only, never add content that is not in the card. For references, describe the view/expression/pose
   and attach the approved master (+ relevant views) as references.
4. `attempt request` with provider, model, unit and estimate (or no estimate = unknown). Show the gate result.
5. Ask the named spend authoriser for explicit authorisation → `attempt authorize`. Unknown cost requires explicit
   acceptance (`--accept-unknown-cost`).
6. `attempt prepare`: in **browser mode** it returns the plan you execute yourself with Claude in Chrome
   (start_url, settings, ordered reference files, prompt, steps). Follow it exactly: new tab → sign-in check (the
   employee signs in; never passwords) → settings → upload references → paste prompt → check the cost shown against
   the authorised estimate (stop and ask if higher) → generate once → download original quality →
   `files collect --attempt ATT` → `attempt result --output <collected path>`. Other modes: connector plan (call
   exactly the verified tool) or manual handoff folder (only when the browser cannot be used).
   Never leave a downloaded file outside the project folder.

## After generation
- `attempt result` with the downloaded file, actual usage as shown by the provider (omit if unknown — never guess 0),
  or the failure reason and category.
- Review: technical QC is automatic; add `asset assess` / `shot assess` (actor `ai:claude`) against identity, scale,
  colour, anatomy, clothing. Present side by side with the reference; human approves or rejects with reasons.
- Failure: diagnose (`qc advice --category …`), record diagnosis + one targeted change in the next request. After the
  retry limit: escalate, simplify, or split the shot — no blind retries.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
