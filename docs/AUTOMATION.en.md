# Automation and recovery

English | [Русский](AUTOMATION.md)

## Release flow

```text
release-watcher.yml: Discover
    └── release-update.yml: Prepare → artifact → Publish
          └── crates release → Draft PR → CI → owner decision
```

[Release watcher](../.github/workflows/release-watcher.yml) runs daily at
06:17 UTC and can be dispatched manually from Actions.
[Release update](../.github/workflows/release-update.yml) also accepts an exact
stable tag manually. Jobs run on Ubuntu 26.04.

Discover ([watch_release.py](../scripts/watch_release.py)) selects the
numerically newest stable upstream release, excluding drafts and prereleases,
resolves its tag to a commit SHA, and compares it with packaged versions.
An open conflicting automation PR prevents another update. Closed PRs do not
prevent discovery.

Prepare ([prepare_release.py](../scripts/prepare_release.py)) prepares the
candidate in an isolated copy of the exact workflow revision. It copies the
current ebuild and patch, removes the older pair, and retains the current pair
as fallback. It does not modify the source checkout or remote repository.

[Publish](../scripts/publish_release.py) checks the handoff, base, Git tree,
source identity and remote state. It first publishes or confirms a previously
published crates release, verifies public distfiles, then creates a separate
`automation/zed-vX.Y.Z` branch and Draft PR to `main`. An existing branch is
reused only when its tree and parent commit match exactly.

## Crates and Manifest preparation

Zed uses a large set of registry and Git crates. To avoid depending on the
timing of gentoo-crate-dist, the archives are hosted in this overlay's releases:

- tag `crates-vX.Y.Z`;
- `zed-X.Y.Z-overlay-crates.tar.xz`;
- `zed-X.Y.Z-overlay-crates.json` — provenance, commit, source, Cargo.lock and
  archive SHA256, Git crates, licenses and generator version.

[Preparation](../scripts/ci/independent-crates.sh) compares the downloaded
upstream archive with the Git tree, uses pycargoebuild 0.17.2 with
`--inplace --no-manifest` and `--write-crate-tarball` for a new archive or
`--use-crate-tarball` for a verified published archive. Reuse should not repack
registry crates; the generator may still download dependencies for metadata.
JSON from the previous 0.16.0 generator remains supported. The owner reviews
license changes.

In both generation and reuse, before Manifest generation, the registry archive's
complete file inventory, SHA-256 contents and modes are compared with local
`.crate` files independently verified against Cargo.lock. Published assets are
not overwritten. This does not change Git crate handling.

Native `pkgdev manifest` uses the local distdir before archive publication.
Fallback and shared distfile records are preserved; obsolete records are
removed. Custom checks remain for archive/source/Cargo.lock identity, Git crate
consistency, local substitution URL migration, WebRTC and Wayland patch
applicability. The offline workaround remains necessary for Zed: on 1.31.0,
native cargo.eclass configuration without it failed offline async-process
resolution.

Prepare uses pinned pkgcore 0.12.51, pkgdev 0.2.19, pkgcheck 0.10.49 and Gentoo
container images from the workflow. The Portage resolver checks both retained
versions on amd64 without network access or installation. This does not
replace a full build.

## Manual execution and acceptance

In Actions choose **Release watcher** on `main` to discover an update or
**Release update** for an exact newer stable tag.
`dry_run=true` is a preview only: it does not generate a crates archive,
run full Prepare or publish a candidate.
A normal run (`dry_run=false`) on a feature branch can execute Prepare but
cannot Publish. A normal run on `main` can publish an archive and Draft PR.

After a successful update, review the upstream commit, ebuild/patch changes,
licenses, Manifest, fallback, public distfiles and PR CI.
On Gentoo, build the package, inspect dynamic dependencies with `scanelf` and
`lddtree`, and start Zed natively in Wayland with DISPLAY unset.
Only the owner accepts the PR. The arm64 build and runtime remain unverified.

## Recovery

First identify the last successful job/step in Actions and inspect the
corresponding release, tag, branch and PR. Prepare logs are retained in
`zed-validation-<run>-<attempt>` for 7 days, the handoff
`release-handoff-<run>-<attempt>` for 30 days.

| State | Action |
| --- | --- |
| Discover/Prepare failed | Fix the concrete cause and rerun against the current base. |
| Cargo snapshot, WebRTC or patch drift | Inspect upstream and adapt metadata or patch; do not weaken the Wayland-only policy. |
| Incomplete draft crates release or conflicting tag | Owner inspects state and asset provenance, then resolves the conflict manually. Do not overwrite assets. |
| Published crates release, no PR | Check public files and current base; a retry may reuse the verified archive. |
| Branch exists without PR | Publish reuses it only for the exact tree and parent SHA; otherwise owner review is required. |
| Open automation PR | Review the existing PR; the watcher does not create duplicates. |
| main changed | Do not publish a stale candidate; prepare it again. |

Previously published crates releases are not deleted during ebuild rotation.
Do not blindly force-push, delete tags or replace assets to bypass errors.
See also [CI and security](CI_AND_SECURITY.en.md).
