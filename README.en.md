# zed-overlay

English | [Русский](README.md)

`zed-overlay` is a Gentoo overlay for building Zed natively with Portage. Its
ebuild is based on the official Gentoo ebuild and adapted for a Wayland-only
build.

## Repository layout

```text
app-editors/zed/
contrib/portage/repo.postsync.d/50-zed-overlay-cache
metadata/layout.conf
profiles/repo_name
```

The repository uses `masters = gentoo` and thin manifests. Generated
`metadata/md5-cache/` files are kept outside Git.

## Add the overlay to Portage

Create `/etc/portage/repos.conf/zed-overlay.conf`:

```ini
[zed-overlay]
location = /var/db/repos/zed-overlay
sync-type = git
sync-uri = https://github.com/vovanbl411/zed-overlay.git
auto-sync = yes
sync-hooks-only-on-change = yes
```

The post-sync hook is optional. To install it once, run:

```sh
sudo install -Dm755 \
  /var/db/repos/zed-overlay/contrib/portage/repo.postsync.d/50-zed-overlay-cache \
  /etc/portage/repo.postsync.d/50-zed-overlay-cache
```

When installed, Portage runs the hook after syncing `zed-overlay`. It refreshes
the external metadata cache with:

```sh
egencache --repo=zed-overlay --update --external-cache-only
```

The hook does not write `metadata/md5-cache/` into the Git checkout. After
setup, use the usual `emerge --sync` command to update the overlay.

The ebuild has the testing keyword `~amd64`. On a stable amd64 system, add this
line to `/etc/portage/package.accept_keywords` or to a separate file inside
that directory:

```text
app-editors/zed::zed-overlay ~amd64
```

No separate entry is needed if your system already accepts `~amd64`.

For the initial installation, use an unversioned package atom so Portage adds
Zed to the selected world set:

```sh
sudo emerge -av app-editors/zed::zed-overlay
```

The regular update workflow is:

```sh
sudo emerge --sync
emerge -pvuDN @world
sudo emerge -avuDN @world
```

## Versions and rollback

The overlay retains two stable Zed releases: current and previous. Accepting a
new release removes the obsolete ebuild, its Wayland-only patch, and Manifest
records no longer used. Previously published crates archives are not deleted.
Stable upstream tags are ordered numerically.

To roll back, select the previous version from `app-editors/zed/` and preview
the installation plan first (example for 1.30.2):

```sh
emerge -pv --oneshot '=app-editors/zed-1.30.2::zed-overlay'
sudo emerge -av --oneshot '=app-editors/zed-1.30.2::zed-overlay'
```

`--oneshot` preserves the existing world entry. Without masking the newer
version, a subsequent update may install it again.

## Scope and validation

The patch removes X11 from Zed's production features and disables local screen
capture on Linux. Do not enable `scap/wayland` without a separate decision
accounting for its PipeWire/scap dependency chain. The build uses the overlay's
own crates archives and local Git dependency substitutions for offline Cargo.

Regular CI checks overlay policy, shell syntax and unit tests. Release
preparation also checks sources, Manifest, Gentoo metadata, Cargo.lock, WebRTC,
Portage dependency resolution and patch applicability. Full build and runtime
checks are performed manually by the owner.
Version 1.21.0 is a historical runtime-validated baseline on amd64; this does
not establish acceptance of newer releases. The arm64 build and runtime remain
unverified, although the ebuild carries the `~arm64` keyword.

## Automation

Local adaptation of [Gentoo Overlay Standard v0.5](https://github.com/vovanbl411/gentoo-overlay-standard/blob/5a471980b05a351bf57b7b60e6ebf0b2a8aa46c8/STANDARD.md):
Discover → Prepare → Publish → Draft PR → CI → owner decision.
There is no automatic merge. Preparation uses read-only permissions; publication
is allowed only from a trusted workflow on `main`.

- [Automation and recovery](docs/AUTOMATION.en.md).
- [CI and security](docs/CI_AND_SECURITY.en.md).

## Engineering handbook

[Zed Overlay — Under the Hood](docs/index.md) describes the historical
automation architecture using the update from Zed 1.27.0 to 1.28.1. The first
chapter introduces the release watcher and contains an interactive learning lab.
The handbook records the architecture before v0.5; it is not the current
maintenance procedure.

For a local preview using [mise](https://mise.jdx.dev/), run from the repository root:

```sh
mise trust
mise install
mise run docs:preview
```

Open [http://127.0.0.1:4000/zed-overlay/](http://127.0.0.1:4000/zed-overlay/).
Jekyll rebuilds the site when files in `docs/` change. `mise run docs:build`
builds the site in `_site/` without starting a server.

For a manual preview with Ruby, Jekyll 3.10 and Python 3:

```sh
preview_dir="$(mktemp -d)"
jekyll build --safe --source docs --destination "$preview_dir/zed-overlay"
python3 -m http.server 4000 --bind 127.0.0.1 --directory "$preview_dir"
```

Use the same address. Rerun `jekyll build` after edits.

Wrap GitHub Actions expressions in handbook Markdown, including their enclosing
code fence, in the Liquid raw/endraw tags to preserve the expressions during
Jekyll processing.
