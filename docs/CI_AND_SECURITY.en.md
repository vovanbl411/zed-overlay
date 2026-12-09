# CI and security model

English | [Русский](CI_AND_SECURITY.md)

## Regular CI

[CI](../.github/workflows/ci.yml) runs on pull requests and pushes to `main`.
The `Overlay policy` job runs on Ubuntu 26.04 with `contents: read`, checking
overlay policy (including retention and Wayland-only), shell syntax and unittest.
Run these checks locally from the repository root without root privileges:

```sh
python3 scripts/overlay_policy.py
for script in scripts/ci/*.sh; do bash -n "$script" || exit; done
python3 -m unittest discover -s tests -v
git diff --check
```

Regular CI does not build Zed or test runtime. Release preparation separately
checks upstream source, crates, Manifest, pkgcheck, Portage resolver,
Cargo snapshot, WebRTC and patch dry-run.

## Permissions and artifact boundary

Discover and Prepare receive read-only tokens. Checkout uses
`persist-credentials: false`; the Docker resolver has no network access.
Actions are pinned by full SHA. Write permissions are limited to Publish
(the caller of the reusable workflow also grants the necessary permission ceiling).
`dry_run` performs no remote writes.

Prepare passes four files: `release.json`, `candidate.patch`, the crates archive
and its JSON metadata. The handoff binds the base SHA, Git tree, run, attempt,
upstream tag/commit, archive mode and metadata SHA256.
Publish is restricted to the trusted repository, `main` ref, workflow and
event; it checks successful Prepare, artifact ID, digest, run/attempt,
file set and types, allowed staged diff, Manifest and crates identity.
Publication stops on conflicting branch/PR state or a stale base.

The crates release precedes branch/PR publication. Existing assets are not
replaced. Public availability with expected hashes is verified before opening
the Draft PR. Recovery after partial publication is described in
[AUTOMATION.en.md](AUTOMATION.en.md).

## GitHub settings and acceptance

Keep `main` protected: require a PR, block deletion and force-push, require
the `Overlay policy` check to succeed on the current revision, and do not allow
bypasses that permit uncontrolled merging. Zero required approvals can suit
a personal repository if the owner retains the merge decision. Disable auto-merge.

In Settings → Actions → General, confirm that Actions can create PRs.
When a Draft PR is created using the built-in `GITHUB_TOKEN`, separately confirm
that required CI actually runs (including approving a run if GitHub requires it).
A missing CI result is not success. Ruleset and permission settings and actual
PR CI behavior cannot be established from repository files alone.

Dependabot proposes pinned Action updates weekly. Secret Scanning and Push
Protection are recommended settings whose status the owner checks. Regular CI
receives no repository secrets.

## Validation boundaries

Portage preview and patch dry-run do not establish full build, offline compilation
or runtime success. Before accepting a new release, the owner checks the diff,
exact commit, required CI, full build, absence of unwanted X11 linkage and native
Wayland startup. arm64 remains unverified.

The historical local Portage troubleshooting note is preserved below.
Manifest generation in v0.5 automation uses pkgdev, not ebuild manifest.

## Local `ebuild manifest` troubleshooting

If a local `ebuild <candidate>.ebuild manifest` exits with status `1` before normal Portage phase output, inspect local Portage hooks (`/etc/portage/bashrc` and environments assigned through `package.env`) before changing the ebuild or release automation.

On one Gentoo workstation, a package-specific scheduling hook set `PORTAGE_SCHEDULING_COMMAND` to a `taskset` command. `/etc/portage/bashrc` applied it to `${BASHPID}`, and the command failed inside the Portage build environment with `pid-sandbox` enabled. The ebuild and Manifest generation themselves were valid.

To isolate such host-specific configuration, run:

```sh
doas env PORTAGE_SCHEDULING_COMMAND= \
    ebuild zed-<version>.ebuild manifest
```

If Manifest generation succeeds with that variable cleared, the failure belongs to the local Portage scheduling configuration rather than the release candidate. For additional diagnostics, use:

```sh
doas ebuild --debug --force zed-<version>.ebuild manifest
```

Custom scheduling hooks are not a `zed-overlay` requirement; CI validates the candidate in a clean pinned Gentoo container environment.
