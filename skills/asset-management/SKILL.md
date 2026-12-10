---
name: asset-management
description: "Asset Management: shared rules for versioned, immutable, hash-verified reference assets of any type — import, versions, approvals, verification, contact sheets and missing-reference reports."
---
# إدارة الأصول — Asset Management

- Originals are imported once (`asset import-source`) and stay byte-identical (SHA-256, read-only). Report
  `asset verify` problems as blockers; restore from backup, never "fix" a file in place.
- Every new file is a new version (`asset add-version`) with technical QC: format, dimensions, integrity, colour-space
  tag, alpha. Failing files are rejected automatically.
- Status per slot: missing → candidate → approved (or rejected / superseded / needs_review / waived).
- Approval requires a human approver; AI assessments (`asset assess`) are advisory evidence only.
- Masters before derivatives; locked identity; cosmetic vs identity changes kept separate.
- Use `asset missing` to plan work; never regenerate what is already approved.
- Large media live in the shared workspace, never in Git.

## Common rules
Engine: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py"` — exact commands in `${CLAUDE_PLUGIN_ROOT}/references/engine-cli.md`. Always run `next` or the relevant `status`
first; the engine's state is the only source of truth (never conversation memory). Speak Arabic with the employee;
write generation prompts in English. Never edit workspace files directly, never fabricate approvals, files, tool calls,
costs or test results, and never pass a non-human `--actor` to approve. If the engine refuses, explain the reason in
plain Arabic and offer the valid next step.
