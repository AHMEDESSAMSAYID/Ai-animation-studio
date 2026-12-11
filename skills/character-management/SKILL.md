---
name: character-management
description: "Character Management: build each character's profile, analyse existing references, lock identity, produce the full approved reference set (master, turnaround views, expressions, poses, details, visemes), contact sheets, scale chart and proportion/color registries."
---
# إدارة الشخصيات — Character Management

Read `${CLAUDE_PLUGIN_ROOT}/references/identity-lock.md` and `${CLAUDE_PLUGIN_ROOT}/knowledge/visual-standards.md` first.

## 1. Inventory before asking or generating
- `asset show --asset ID`, `asset missing --asset ID`. Import every supplied original with `asset import-source`
  (copied, hashed, read-only). Look at the images yourself and extract visible facts: face, proportions, clothing,
  accessories, colours, materials, silhouette extensions (hats, leaves, hair).
- Fill the profile (`asset profile --file profile.json`): role, age, relationships, personality, facial_features,
  body_proportions, clothing, accessories, primary_colors, secondary_colors, materials, motion_characteristics,
  immutable_identity_attributes, silhouette_extensions. Mark what you observed vs inferred; ask the employee only for
  what images cannot show (age, personality, relationships, voice). `asset approve-profile` after explicit approval.

## 2. Master reference first
- If an acceptable original exists, register it as the master (`asset add-version --slot master --origin source_reference`)
  — cleanup is a separate `cosmetic` version proposal, never automatic.
- Otherwise prepare a generation via image-production. Run `asset assess` (actor `ai:claude`) comparing candidate vs the
  exact source: identity, silhouette, palette, accessories. Present side by side; approve only on explicit approval.
- Approving the master locks identity. Identity changes need `--identity-change` approval and invalidate derivatives.

## 3. Derivative references
- `asset missing` lists only open slots. Adapt to the character: `asset waive-slot` (approver, reason) for poses the
  character cannot do; `asset add-slot` for visemes when lip sync uses viseme keyframes, or extra detail views.
- Each derivative is generated from the approved master as reference (image-production). Never regenerate approved
  slots. Upscaled files: `--upscaled-from WxH` (native resolution recorded honestly).
- `asset sheet --asset ID` assembles contact sheets from approved individual images only.

## 3b. Library outputs are mandatory (Phase B)
The Production Readiness Gate checks, per character: imported originals, approved profile, approved master, every
slot of the reference set approved (or waived by an admin with a reason), and a contact sheet matching the current
approvals. `readiness plan` lists what is still missing, in order. Originals in WebP/JPEG: keep the original as a
source; the master must be a lossless PNG (`media` conversion without pixel changes, `--origin source_reference`).
Cleanup of artifacts is a separate `--change-kind cosmetic` version shown side by side with the original.

## 4. Cross-character consistency
- Measure on the approved front view: `scale measure` (give `--anatomical-top` when hats/leaves extend the silhouette;
  `--eye-level`, `--chin`, shoulders when visible). Propose heights relative to the anchor (=100) with `scale set`;
  get each approved (`scale approve`). Then `scale chart` (programmatic, uniform scale, common ground line) and
  `registry build` (colour bible with estimated swatches, material guide, lighting guide, proportion registry).
- Character Lineup: `scale lineup --slot view.front_3q` (same uniform-scale rule, another approved view).
- Show chart, lineup and registries to the employee; approve only on explicit approval: `scale approve-chart --ver N`,
  `registry approve --ver N`. Any later height/master/profile change makes them stale; rebuild and re-approve.
- Never rely on an AI group image for heights; never stretch one axis.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
