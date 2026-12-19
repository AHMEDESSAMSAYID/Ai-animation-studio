# Known limitations

1. **No live provider integration verified.** No Nano Banana, Dreamina or voice connector was available in the
   development environment. The engine supports verified connectors and manual handoff; live discovery, a small
   authorised test and `capability verify` must happen in the production Claude environment.
2. **The engine never calls paid APIs itself.** Connector execution is performed by Claude with the verified tool;
   the engine prepares the plan and records results. If Claude cannot download the output file, use manual handoff.
3. **Approvals are procedural, not authenticated.** Actor names are not passwords; anyone with workspace access can
   type another member's name. Mitigation: audit log, per-machine context, team discipline. Real authentication would
   need a server component.
4. **Shared storage guarantees.** Locking relies on atomic rename and exclusive file creation on the shared folder.
   Network drives (SMB/NFS) usually provide these; cloud sync folders (Dropbox/OneDrive/Google Drive) do not across
   machines — they are detected (conflict copies) but not prevented. Recommended: a network share for simultaneous work.
5. **Visual judgement is not automated.** Identity, anatomy, motion and continuity are assessed by Claude (advisory)
   and a human approver. Numeric checks (dimensions, integrity, colour tags, durations, loudness) supplement them.
6. **Colour swatches are estimates** from lit images (quantised histogram), not material colours; no ΔE colour-drift
   metric between versions is implemented.
7. **Image formats.** Integrity checks: PNG (full CRC), JPEG (markers), WebP (container size). Pixel measurement
   without Pillow supports 8-bit non-interlaced PNG only.
8. **Media validation needs FFmpeg.** Without FFprobe, clips are marked `unverified` (approval needs an explicit
   flag) and the export stage cannot be verified.
9. **CapCut:** manual import only; the manifest is not a CapCut project file.
10. **Storyboard/animatic assembly** is not automated by the engine (Claude may use FFmpeg locally or the employee
    exports from CapCut).
11. **Windows:** the guard hook calls `python3`; on Windows installations where only `py` exists the hook fails open
    (no protection) — install Python with the `python3` alias or adjust PATH. The engine itself was tested on Linux
    only in this release.
12. **Cowork / claude.ai:** plugin installation is documented by Anthropic, but whether those environments can run the
    Python engine against the team's shared folder is untested.
13. **Backups without `--include-media`** contain metadata only; media must be protected by the shared storage.
14. Asset-pin warnings tell when an asset's identity changed after an episode pinned it; there is no automatic
    re-pinning command.
15. **Git sync is turn-based, not simultaneous.** Only the turn holder can change data; the other member can read a
    copy that is as fresh as their last `sync status`. A forgotten `sync finish` blocks the colleague until the holder
    finishes or an admin forces a release. After a forced release the old holder's unsent commits are kept but must be
    reconciled manually (`DIVERGED`); there is no automatic merge. GitHub LFS storage/bandwidth beyond the free quota
    is billed by GitHub. Tested with a local bare repository only, not with github.com authentication.
15. **Readiness checks are structural, not aesthetic.** The gate proves that every required output exists, is
    approved by a person, matches its hash and is current (identity version, fingerprints). Whether an image is
    good is still the human approver's visual judgement.
16. **Character Lineup** scales each image so its silhouette height equals the approved silhouette units; views
    with strong perspective (e.g. 3/4 with foreshortening) may differ slightly from the front measurement.
17. **Browser mode (Claude in Chrome) is untested live.** The engine prepares the browser plan and enforces the file
    and budget rules; the clicks are done by Claude with the Claude in Chrome tools, which were not available in the
    development environment. Provider sites change their layout; record capabilities from what is actually seen.
    Sign-in and CAPTCHA always need the employee. Uploads are limited to 10 MB per upload by Claude in Chrome.
    Anthropic's docs do not say where Chrome downloads land or whether the Desktop app's Code tab can use the
    extension (Cowork can); the engine therefore collects from Downloads/Desktop (also OneDrive variants, or
    `STUDIO_WATCH_DIRS` / `settings.files.watch_dirs`).
18. **One project folder** is enforced for every file the engine uses and for downloads it collects (moved, hash
    checked, logged). It cannot stop another program from saving elsewhere; `next` reports media that appeared in the
    watched folders while a generation attempt is open. Only the top level of the watched folders is scanned.
