# MA Ocean Animation Studio v0.1
نسخة تأسيسية تجريبية لـ Claude Code. لا تحتوي بيانات زيتون أو مفاتيح API.
## Installation
In Claude Code, test with `claude --plugin-dir /absolute/path/to/repository`. Invoke `/ma-ocean-animation-studio:studio`. Python 3 required. Desktop installation must be tested.
## CLI
`python scripts/studio.py --workspace /path/to/workspace --series SERIES01 init`
Use status, submit --draft PATH, approve --stage setup --by NAME, or --episode EP01 new-episode after setup. Revise invalidates downstream records within the episode.
## Limitations
Single writer; field presence validation only; no authenticated approvals, cross-episode invalidation, MCP adapters, automated costs or CapCut automation. Do not use for unattended paid production.
