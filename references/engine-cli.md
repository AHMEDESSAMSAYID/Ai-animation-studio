# Studio engine command reference

Run every command as:

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/studio.py" [--workspace PATH] [--series ID] [--episode ID] --actor "NAME" <group> <action> [options]
```

(Windows: `py -3` instead of `python3`.) `--workspace/--series/--episode/--actor` may be omitted after
`context set` stores them for this computer. Output is JSON: `{"ok": true, "result": …}` or
`{"ok": false, "error": {"code", "message", "details"}}`. Exit code 2 = refused operation. Never edit
workspace files directly; a hook blocks it.

`--actor` is always the **employee's own name** (a workspace member). Use `ai:claude` only for
proposals and AI assessments; approvals by non-humans are refused.

## Orientation
| Purpose | Command |
|---|---|
| Where are we / what next | `next --text` |
| Save workspace/series/episode/actor for this computer | `context set --workspace P --series S --actor "N"` |
| Initialise a shared workspace (first time) | `--workspace P --actor "N" workspace init --name "Studio"` |
| Add a teammate | `workspace member-add --name "N" --roles producer,approver,spender` |
| Storage probe / lock holder / conflicts / audit | `workspace check-storage` · `workspace unlock` · `workspace conflicts` · `workspace audit` |

## Shared sync through a private Git/GitHub repository (team in different places)
| Purpose | Command |
|---|---|
| Admin: publish this workspace to an EMPTY private repo | `sync enable --remote https://github.com/OWNER/REPO.git` |
| Colleague: download it on a new computer | `--actor "N" sync join --remote URL --to EMPTY_DIR` |
| Who holds the turn / refresh this copy | `sync status` (fast-forward only) |
| Take the turn before changing anything | `sync start` |
| Upload progress, keep the turn | `sync save [--message T]` |
| Upload and hand back the turn | `sync finish [--message T]` |
| Admin: free the turn of an unreachable holder | `sync release --reason T` |
| Store media with Git LFS (after installing it) | `sync enable-lfs` |

Errors: `NOT_YOUR_TURN`, `TURN_TAKEN`, `LOCAL_CHANGES`, `PUSH_REJECTED`, `DIVERGED`, `FILE_TOO_LARGE`, `GIT_MISSING`, `LFS_MISSING`.

## Files: one project folder
| Purpose | Command |
|---|---|
| Project folder on this computer, watched download folders | `files where` |
| Media in Downloads/Desktop not yet in the project | `files strays [--hours 24]` |
| Move a generation's downloads into `inbox/ATT/` | `files collect --attempt ATT` |
| Move specific files / recent downloads in | `files collect --files A,B` · `files collect --hours 2` |

Any `--file`/`--output` media path outside the project is moved into `inbox/collected/DATE/` automatically (hash checked,
logged in `.studio/files.jsonl`). Browser-mode capability: `capability record --mode browser --checks
'{"browser_tool":"claude-in-chrome","start_url":"…","download_method":"…","usage_unit":"…",…}'`.

## Setup wizard
| Purpose | Command |
|---|---|
| Create a series | `--series ID series create` |
| What to ask now | `setup next` |
| Saved answers | `setup answers [--section S]` |
| Save one answer (JSON value) | `setup answer --section S --field F --value '<json>' [--status confirmed\|proposed\|derived] [--source user\|ai\|FILE] [--reason R]` |
| Save many answers | `setup answer-file --file answers.json` (list of `{section, field, value, status, source}`) |
| Confirm proposals | `setup confirm --section S --fields a,b` |
| Approve a section (human approver) | `setup approve-section --section S` |
| Reopen an approved section | `setup reopen --section S --reason R` then `setup reapprove --section D` for dependants |
| Probe storage/FFmpeg/providers | `setup autodetect` |
| Generate configuration / approve it | `setup compile` · `setup approve-config --config-version N` · `setup show-config` |

## Assets (characters, environments, props)
`asset list|show|missing|verify` · `asset create --asset ID --type character|environment|prop --name N` ·
`asset profile --asset ID --file profile.json [--identity-change --reason R]` · `asset approve-profile --asset ID` ·
`asset import-source --asset ID --file F` · `asset add-version --asset ID --slot SLOT --file F [--origin manual|source_reference|generated --attempt ATT --upscaled-from WxH --change-kind initial|cosmetic|identity]` ·
`asset assess --asset ID --slot S --ver N --result pass|concern|fail --notes T` (actor `ai:claude`) ·
`asset approve|reject --asset ID --slot S --ver N [--identity-change] [--reason R]` ·
`asset add-slot|waive-slot --asset ID --slot S [--reason R]` · `asset sheet --asset ID [--group expr.]` · `asset swatches --asset ID`

Slots: `master`, `view.front|back|left|right|front_3q|rear_3q|side`, `expr.neutral|happy|sad|angry|surprised|worried|thinking|laughing`,
`pose.standing|walking|running|sitting|jumping|pointing`, `detail.clothing|accessories`, `viseme.*`, `plan.floor`,
`camera.reverse|alternate`, `scale.anchor`, `lighting.*`, `state.*`. Reference format: `ASSET/slot@vN`.

## Scale & registries
`scale measure --asset ID [--slot view.front --anatomical-top PX --eye-level PX --chin PX --shoulder-left PX --shoulder-right PX]` ·
`scale set --asset ID --units U` · `scale approve --asset ID` · `scale chart` · `scale lineup [--slot view.front_3q]` ·
`scale approve-chart --ver N` · `scale show` · `registry build` · `registry approve --ver N` · `registry show`

## Foundation phases & Production Readiness Gate
| Purpose | Command |
|---|---|
| Current phase (A config · B asset library · C readiness gate · P production) | `readiness phase` |
| Ordered work plan: done / missing per group, next step | `readiness plan` |
| Every check (add `--all` to include done ones) | `readiness status [--all]` |
| Exception for one check (admin, reason required; `:ref:` checks become slot waivers) | `readiness except --check ID --reason R` |
| Withdraw an exception | `readiness revoke --check ID --reason R` |
| Exceptions recorded / in effect | `readiness exceptions` |
| Sign the gate (human approver; only when nothing is missing) | `readiness approve [--note T]` |

Check IDs: `config.approved`, `tool:PROVIDER`, `tool:ffmpeg`, `asset:ID:registered|integrity|sources|profile|master|sheet`,
`asset:ID:ref:SLOT`, `scale:CHAR`, `scale.chart`, `scale.lineup`, `registries`. Never exceptable: `config.approved` and
`…:registered|integrity|profile|master`. `episode create` is refused with `NOT_READY` until the gate is signed and
still satisfied.

## Tools & capabilities
`capability templates` · `capability record --provider P --mode connector|manual --tool-name EXACT --checks '<json>' --evidence T` ·
`capability verify --provider P --note T` (admin) · `capability detect-local` · `capability show` · `media tools|inspect|probe --file F`

## Episodes
`--episode EP episode create --title T` · `episode status` · `episode claim|release --stage S [--takeover]` ·
`episode submit --stage S --file draft.json` (keyframes/video: no file) · `episode approve --stage S --ver N` ·
`episode reject --stage S --ver N --reason R [--defects a,b]` · `episode revise --stage S --reason R` ·
`episode carry-forward --stage S` · `episode data --stage S [--latest]`

Stages: brief → story → script → scratch_voice → scene_breakdown → directing → shot_list → storyboard → animatic →
keyframes* → video* → post → final_qc → export (*per shot). Draft schemas: `schemas/stages/*.schema.json`, Shot Card: `schemas/shot-card.schema.json`.

## Shots
`shot list|show --shot ID` · `shot prompt --shot ID --kind keyframe|video` · `shot add-output --shot ID --kind K --file F [--attempt ATT --origin manual]` ·
`shot assess --shot ID --kind K --ver N --result R --notes T` · `shot approve|reject --shot ID --kind K --ver N [--reason R]` ·
`shot revise --shot ID --kind K --reason R` · `shot split --shot ID --file new_cards.json --reason R`

## Generation attempts & cost
`attempt request --provider P --purpose asset_reference|keyframe|video|audio|capability_test --unit U [--estimate X] (--asset ID --slot S | --shot ID) [--model M --prompt T --refs a,b --diagnosis D --change C]` ·
`attempt authorize --attempt ATT [--accept-unknown-cost] [--override-retry-reason R]` (named spend authoriser) ·
`attempt prepare --attempt ATT` (manual handoff folder or verified connector call plan) ·
`attempt result --attempt ATT --result succeeded|failed [--output F] [--actual X --unit U] [--failure-reason T --failure-category C]` ·
`attempt cancel|show|list` · `attempt reset-retries --target-key K --reason R` · `cost report [--month YYYY-MM]`

## QC, post, data
`qc gates` · `qc defect --target T --gate G --severity blocking|major|minor --evidence E` · `qc defects` · `qc check-video --file F` · `qc advice --category C` ·
`post manifest [--preview]` · `backup create [--include-media]` · `backup verify --file Z` · `backup restore --file Z --to EMPTY_DIR`

## Common error codes
`PREREQUISITE`, `INVALID_TRANSITION`, `NOT_PENDING`, `HUMAN_REQUIRED`, `FORBIDDEN`, `SCHEMA_INVALID`, `VALIDATION_FAILED`,
`ALREADY_CONFIRMED`, `IDENTITY_LOCKED`, `MASTER_FIRST`, `GATE_BLOCKED`, `NOT_AUTHORIZED`, `UNIT_MISMATCH`, `LOCKED`, `CONFLICT`,
`CLAIMED`, `TAMPERED`, `QC_FAILED`, `NOT_READY`, `TEST_REQUIRED`, `STALE`, `NO_CHECK`. Explain them to the employee in plain Arabic; never work around them.
