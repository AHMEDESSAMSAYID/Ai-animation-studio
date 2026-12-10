# Operating policy

- The studio engine's stored state is the source of truth; conversation memory is not.
- Approved character, environment and prop references are immutable versions; changes create new versions and require
  review of dependent shots. Episodes pin versions.
- Every stage and every shot output needs explicit human approval by a named approver. AI assessments are evidence,
  never approval. Silence is never approval.
- Verify media programmatically (existence, format, integrity, dimensions, duration) and visually (human).
- Diagnose failures before retrying; retry limit from configuration (proposed 3); then escalate, simplify or split.
- No paid generation without: verified capability (or manual handoff), approved inputs, budget headroom in the same
  unit, explicit authorisation by a named spend authoriser, and an attempt record. Unknown cost stays unknown.
- CapCut Desktop: manual handoff via edit manifest; no automation is assumed.
- Shared workspace with locking; no simultaneous editing in sync folders that create conflict copies.
- Never fabricate approvals, file existence, tool capabilities, generation results, costs or test results.
- Secrets and large media never go into Git.
