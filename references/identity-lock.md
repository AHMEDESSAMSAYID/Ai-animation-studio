# Character Identity Lock

Enforced by the engine (lib/studio_engine/assets.py), not only by instructions.

1. Original reference files are imported once, hashed (SHA-256) and stored read-only. `asset verify` detects changes.
2. Approving a character's master reference locks its identity: facial geometry, silhouette (including declared
   extensions such as hats, hair or leaves), clothing, logos, accessories, palette and other immutable attributes
   listed in the profile.
3. No automatic redesign. Cosmetic cleanup (noise, stray pixels, background removal, line repair) is a separate
   `cosmetic` master version and must be shown side by side with the original before approval.
4. Any identity change is a `change_kind=identity` master version that requires explicit approver sign-off
   (`--identity-change`). It bumps the identity version and flags every approved derivative for re-review.
5. Locked profile fields cannot be edited without the same explicit sign-off and a reason.
6. Derivative references (views, expressions, poses, details) are generated from the approved master and approved only
   after the master; they must match the current identity version.
7. Episodes pin exact asset versions; later identity changes never silently alter approved episodes.
