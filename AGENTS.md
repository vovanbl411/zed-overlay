# Repository Instructions

This repository maintains the `zed-overlay` Gentoo overlay for a native Zed
build. Its current stable ebuild is based on the official Gentoo ebuild and
adapted for a Wayland-only production feature graph.

## Sources of truth

- This repository defines packaging, Wayland-only policy, release automation
  and accepted project decisions.
- Follow the local adaptation of [Gentoo Overlay Standard v0.5](https://github.com/vovanbl411/gentoo-overlay-standard/blob/5a471980b05a351bf57b7b60e6ebf0b2a8aa46c8/STANDARD.md).
- README and docs/AUTOMATION.md describe current maintenance; CHECKPOINT.md
  records verified state and remaining acceptance gates.
- The Under the Hood handbook describes the historical pre-v0.5 architecture.

## Working rules

- Retain the current and previous stable ebuild/patch pair and their exact
  Manifest distfiles. Do not remove historical published crates assets as part
  of package rotation.
- Keep Discover and Prepare read-only and Publish restricted to a verified
  candidate from main. Do not bypass conflicts or overwrite published assets.
- Preserve the Cargo offline workaround and WebRTC checks unless new evidence
  supports a separate change. Use native tooling where it meets the requirements.

- Keep changes within the requested scope. Prefer the smallest change that can
  be verified with an explicit gate.
- Reproduce the relevant existing gates before changing behavior, then rerun
  them after the change.
- Do not restore the X11 backend or its production feature edges.
- Do not enable `scap/wayland` without a separate, explicit decision that
  accounts for the corresponding PipeWire/scap dependency chain.
- Do not commit pregenerated `metadata/md5-cache/`. Generate the local Portage
  cache externally. The normal local refresh path is the optional Portage
  post-sync hook at `contrib/portage/repo.postsync.d/50-zed-overlay-cache`; its
  command is:

  ```sh
  egencache --repo=zed-overlay --update --external-cache-only
  ```

- Do not combine a Zed version bump with architectural changes.
- Keep patches as normal unified diffs. Before using a changed patch, verify it
  against the matching Zed source tree with:

  ```sh
  gpatch --dry-run -p1 < path/to/patch
  ```

## Validation boundaries

- The patch applies with `gpatch --dry-run -p1`.
- CI validates release preparation, dependency resolution, the version-specific
  patch, handoff, and controlled publish flow. It deliberately does not perform
  a full Zed build or runtime acceptance.
- Manual Gentoo acceptance is required before a new release is treated as
  runtime-validated: build the package, check `scanelf` and `lddtree`, and
  verify native Wayland startup without unwanted X11 runtime linkage.

Do not edit the ebuild, patch, or Manifest unless the task requires it. Preserve
unrelated user changes and review the final diff before reporting completion.
