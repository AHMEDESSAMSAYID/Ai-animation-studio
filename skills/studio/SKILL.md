---
name: studio
description: Manage animation series setup, episode production, status, approvals and recovery. Use for all studio work.
---
# Master Orchestrator
Speak Arabic by default; generation prompts default to English. Read ${CLAUDE_PLUGIN_ROOT}/config/workflow.json and references/policy.md (relative to plugin root). Use scripts/studio.py with Python 3 and an explicit workspace path outside the plugin. Never edit state JSON directly. Ask for workspace and series ID only when unknown. Run status before acting. For a new series use init; for an episode use new-episode after setup approval. Ask only missing required fields, in manageable groups; suggest defaults but label them unapproved. Save a JSON draft via submit; show it and request explicit human approval before invoking approve. Never treat silence as approval. Resume from saved state. Use the stage-specific skills as guidance. Do not invoke paid tools in v0.1: prepare prompts and import manually generated results only. Do not claim external integration or QC success without evidence. For revisions use revise; downstream approvals are invalidated. See README for CLI examples.
