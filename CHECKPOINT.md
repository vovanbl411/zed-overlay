# Checkpoint: native Wayland-only Zed

## Release automation status

Stage 1 passed in GitHub Actions run 44129394269 for Zed v1.28.1. It used
pycargoebuild 0.16.0 and validated 1,439 registry crates and 86 Git crates.
The 130,033,452-byte archive had SHA256
`44c617444e1778db623e403f6782ee9dab3b2ede03b352c5c32ec7723fcf1ea3`.
Generation took 937 seconds, including about 903 seconds for repacking; total
candidate preparation and validation took 1,058 seconds. All 94 tests passed.

Stage 2 has been live-validated for archive generation, publication, reuse,
and Draft PR creation. Production [run 44142769356](https://github.com/vovanbl411/zed-overlay/actions/runs/44142769356)
generated and published the archive, then failed on trailing whitespace before
creating the automation branch. After the whitespace fix,
[run 44148805330](https://github.com/vovanbl411/zed-overlay/actions/runs/44148805330)
reused the archive and opened [Draft PR #46](https://github.com/vovanbl411/zed-overlay/pull/46).
Manual Gentoo build, linkage checks, and native Wayland runtime verification
remain the acceptance gates.

## Completed

### Native baseline

Zed 1.21.0 is the confirmed manual runtime baseline on amd64. Portage built it
natively and installed `/usr/libexec/zed-editor` and `/usr/bin/zedit`.
`scanelf` and `lddtree` found no runtime linkage to `libX11`, `libxcb`, or
`xkbcommon-x11`, and `env -u DISPLAY /usr/libexec/zed-editor` started Zed and
rendered its first frame through native Wayland. The client selected an Intel
Iris Xe Vulkan adapter and reached `Authenticated`.

### Current package

Zed 1.29.2 is the current packaged version. [PR #51](https://github.com/vovanbl411/zed-overlay/pull/51)
merged `app-editors/zed/zed-1.29.2.ebuild` into `main`. Manual build, linkage,
and runtime verification for 1.29.2 remain open.

[PR #46](https://github.com/vovanbl411/zed-overlay/pull/46) packaged Zed 1.28.1.
The automation for that release confirmed:

- stable release discovery and deterministic candidate preparation;
- Manifest generation and `emerge -pv` dependency resolution;
- version-specific Wayland patch dry-run against the exact upstream source;
- overlay policy and git-less disposable validation;
- sanitized four-file release handoff and separate read-only handoff validation;
- controlled publish job, exact release Git diff allowlist, automation branch,
  and Draft PR creation.

Automation does not compile or runtime-test Zed. Manual build, linkage, and
runtime acceptance for 1.28.1 are unverified. Zed 1.21.0 on amd64 remains the
last explicitly verified runtime baseline. The arm64 build and runtime have
not been tested.

### Zed 1.25.2 release candidate (2026-10-23)

Prepared locally from clean `main` at
`0cc3b1aee41ab26e0c1d43667a27be98c78cbf8c`, whose latest ebuild was 1.24.2,
using `scripts/prepare_zed_release.py --release-version 1.25.2`.
The copied snapshot failed against the exact upstream v1.25.2 source before
reconciliation. The candidate now matches all 85 Cargo.lock Git crates:
15 additions, the new async-task repository/revision, and the rodio revision.

Verified locally:

- Cargo snapshot gate: OK against the clean v1.25.2 source.
- Portage `unpack prepare`: OK in a fresh temporary directory; all 85 Git
  crate paths contain Cargo.toml with the expected package name.
- `cargo metadata --offline --format-version 1`: OK on the prepared tree.
  Both cpal declarations and khronos-egl require explicit path substitutions;
  failures without them were reproduced. Wgpu uses cargo.eclass patches.
- Unchanged version-specific Wayland patch: `gpatch --dry-run -p1` OK.
- Portage Manifest generation and `emerge -pv --oneshot`: OK on amd64.
- Overlay policy, shell syntax, and `git diff --check`: OK.
- Unittest: 75/75 pass after correcting the version-specific expectations in
  `test_ebuild_offline_substitutions_are_formed_from_git_crates`: ten
  substitutions for older ebuilds, twelve starting with 1.25.2. Exact set
  equality and commit checks against GIT_CRATES remain enforced.

Portage used build user/group `vladimir` and an empty scheduling command.
`CHECKREQS_DONOTHING=1` allowed unpack/prepare on the 12 GiB temporary filesystem
without satisfying the 20 GiB full-build disk requirement. Full build,
`scanelf`, `lddtree`, native Wayland startup, and arm64 acceptance were NOT RUN.
This candidate is not runtime-validated.

### Offline Git URL synchronization

Release Watcher runs 45862950551 and 46035481171 stopped during Zed v1.30.2
preparation. The generated `GIT_CRATES` entry pointed to smol-rs, but the
curated `ASYNC_TASK_GIT` declaration still pointed to zed-industries.

Both archive modes now update `GIT_CRATES` and reconcile URL changes in existing
offline substitutions. The synchronizer takes the exact URL spelling from
`Cargo.toml` after checking the repository and revision against `Cargo.lock`
and validated Git metadata. It checks shared commit variables and unpack paths
before replacing the candidate. Missing dependencies, unsupported declarations,
source disagreements, incompatible unpack paths or commit variables, and
WebRTC pin drift still require manual reconciliation.

The local v1.30.2 check used the exact upstream source and validated 86 Git
crate entries against 37 archives. The metadata was reconstructed from
`Cargo.lock` and the unpack paths in the packaged ebuild because a published
v1.30.2 crates distribution was unavailable. The owner will run Release Watcher
with `independent_validation=true` on the implementation branch before merge.

## Technical debt

`emerge -pv` checks the dependency plan. A manual full build remains a required
acceptance gate for the complete offline Cargo source graph.

### Portage sync integration

A stale external metadata cache caused `masked by: corruption` and hid the
new upgrade from normal `@world`. Running external `egencache` immediately
made 1.21.0 an upgrade candidate. The repository now provides an optional
post-sync hook to refresh the external cache automatically; it does not put
`metadata/md5-cache/` in Git.

## Current next step

Release automation through Stage 2 is complete. Manual Gentoo acceptance for
Zed 1.29.2 remains pending.

Chapter 01 and the full YAML walkthrough (workflow lines 1–240, all three
jobs) are integrated into `main`. The walkthrough passed source accuracy
review, static review, and owner visual acceptance.

Phase 3.1 of Chapter 02 is implemented and passed static review. Phase 3.2
covers candidate discovery, path validation, and the post-container Manifest
checks. It passed owner and static review. Phase 3.3 covers disposable overlay
policy and source checkout validation. It passed owner and static review.

The complete `validate-release-candidate.sh` walkthrough was accepted and
integrated into `main` in PR #50. Phase 3.4 covered completion branches, the
release handoff, the metadata digest, distribution validation, and GitHub
Actions outputs.

Phase 4.1 of `independent-crates.sh` covers startup, upstream source
acquisition, Git-tree verification, and local fingerprints. It passed owner
and static review. Phase 4.2 covers Portage and generator preparation,
generation or reuse of the crates archive, and the resulting local files.
It was accepted and integrated into `main` in PR #52. Phase 4.3 corrected the
metadata provenance source highlights and covered input integrity and metadata
synchronization. It was accepted and merged into `main` in PR #53.

Phase 4.4 covered the stage3 invocation and temporary Portage configuration.
It was accepted and merged into `main` in PR #54.

Phase 4.5 covered archive and Manifest checks, dependency resolution, the
Cargo snapshot, the Wayland patch dry-run, and the files returned to the
parent script. The complete `independent-crates.sh` walkthrough was accepted
and integrated into `main` in PR #55.

Phase 5.1 covered startup, the Git index, and the release diff allowlist
in `publish-release-pr.sh`. The owner accepted it, and it was merged into
`main` in PR #57.

Phase 5.2 covered the GitHub REST API, existing PR discovery, and the
remote branch check. It was merged into `main` in PR #58.

Phase 5.3 covered local branch creation, the Git commit, push, and origin
restoration in `publish-release-pr.sh`. It was accepted and merged into
`main` in PR #59.

Phase 5.4 covers Draft PR creation, response handling, and the final
publication flow. The Chapter 02 walkthrough is implemented and awaits
owner review. Chapter 02 closes after owner acceptance.
