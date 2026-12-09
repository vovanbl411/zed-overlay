# Checkpoint: Gentoo Overlay Standard v0.5

## Current state — migration branch

The migration branch `standard-v0.5` is based on main at
`8ea167a9fc51445a6fb2535fc5430b5b754e5540`.
Implementation and adapted tests are present through
`bb09165458a220ad26c44bd93af2266007a3c291`.

- Retained ebuilds: 1.30.2 and 1.31.0, with their Wayland-only patches.
- Ubuntu 26.04; Discover → Prepare → Publish; native pycargoebuild,
  pkgdev, pkgcheck, Portage, Git and gh; own crates releases.
- No Zed version bump, Wayland policy change or historical asset deletion.

Status: implementation present; full unit test run, PR CI and end-to-end
release automation acceptance **not yet confirmed**. Do not treat the
migration as validated or merged based on this checkpoint.

## Practical evidence before migration

Owner-run experiments on Zed 1.31.0 confirmed:

- pycargoebuild 0.17.2 in-place generation: 1,462 registry crates,
  132,503,060-byte archive, SHA256
  `e7e56f200c1d468a111fd853a11c24b0fcffded16737be93ee22b8fb06a48b74`.
  Cargo Git dependency snapshot OK; generated dependent licenses added
  CDLA-Permissive-2.0. This experiment did not change accepted ebuilds.
- pkgdev Manifest for an unpublished local archive: digest verification OK;
  40 existing distfile records preserved.
- Isolated Gentoo amd64 resolver: 124 packages in plan, network disabled,
  no installation.
- Cargo 1.99.0 offline metadata: native configuration failed to resolve
  async-process; existing workaround passed. This is not a full build.

Historical manual runtime baseline: Zed 1.21.0 on amd64, native Wayland startup
and linkage checks passed. Newer runtime acceptance and arm64 remain
unconfirmed in this record.

## Next step

1. Run the existing unit suite and CI on the migration PR; fix actual failures.
2. Owner reviews and merges the migration only after required checks pass.
3. Run Release watcher on main for a real newer stable release, or dispatch
   Release update for its exact tag. Confirm public crates assets, Draft PR,
   required CI and two-version rotation.
4. Owner reviews and performs full Gentoo build, linkage and native startup
   before accepting the new Zed release.

Repository-level settings and PR CI triggering still require confirmation.
Historical implementation evidence and handbook development are preserved in
the [pre-migration checkpoint](https://github.com/vovanbl411/zed-overlay/blob/8ea167a9fc51445a6fb2535fc5430b5b754e5540/CHECKPOINT.md).
