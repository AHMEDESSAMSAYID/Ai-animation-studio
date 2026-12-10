# MA Ocean Animation Studio v0.1
نسخة تأسيسية تجريبية لـ Claude Code. لا تحتوي بيانات زيتون أو مفاتيح API.
## Installation
Extract the ZIP. In Claude Code, test with `claude --plugin-dir /absolute/path/to/studio-v0.1` (CLI). Invoke `/ma-ocean-animation-studio:studio`. Desktop installation and local marketplace compatibility must be tested on the target machine. Python 3 required.
## CLI
From plugin root: `python scripts/studio.py --workspace /path/to/workspace --series SERIES01 init`
Use the same prefix with `status`, `submit --draft /path/to/draft.json`, `approve --stage setup --by EmployeeName`. After setup: add `--episode EP01 new-episode`; use that episode argument for episode status and transitions. `revise --stage script --by EmployeeName` invalidates downstream records in that episode.
## Limitations
Single writer only. Field presence validation, not full semantic or media validation. No authenticated approvals, cross-episode invalidation, hooks, MCP adapters, automatic costs, or CapCut automation yet. Do not use for unattended paid production. Next: typed schemas, shot-level state, asset versioning, cost ledger, tool adapters, shared storage and integration tests.
