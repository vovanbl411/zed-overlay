# Checkpoint: Gentoo Overlay Standard v0.5

## Current state — main

The migration to Gentoo Overlay Standard v0.5 is merged. Release PR #68
updated Zed to 1.32.0 and merged as
`f0b0be75eb275d9792463978c59be5e5bade0555`.

- Retained ebuilds: 1.31.0 and 1.32.0, with their Wayland-only patches.
- Ubuntu 26.04; Discover → Prepare → Publish; native pycargoebuild,
  pkgdev, pkgcheck, Portage, Git and gh; own crates releases.
- Historical published crates assets are retained.

Release watcher run [48412547333](https://github.com/vovanbl411/zed-overlay/actions/runs/48412547333),
PR CI run [48413340344](https://github.com/vovanbl411/zed-overlay/actions/runs/48413340344),
and post-merge CI run [48414699832](https://github.com/vovanbl411/zed-overlay/actions/runs/48414699832)
completed successfully. These results do not establish full build or runtime
acceptance of the retained versions.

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

## Remaining acceptance

The owner must perform a full Gentoo build, linkage checks and native Wayland
startup before treating a new Zed release as runtime-validated.

Repository-level protection settings remain unverified in this record.
Historical implementation evidence and handbook development are preserved in
the [pre-migration checkpoint](https://github.com/vovanbl411/zed-overlay/blob/8ea167a9fc51445a6fb2535fc5430b5b754e5540/CHECKPOINT.md).
