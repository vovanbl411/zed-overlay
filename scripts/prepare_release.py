#!/usr/bin/env python3
"""Prepare a Zed release in an isolated checkout; never publish from this phase."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import crates_distribution as distribution
import overlay_policy
import prepare_zed_release as packaging
from release_handoff import accepted, candidate_tree, git, require, verify_checkout

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "zed-industries/zed"
REPOSITORY = "vovanbl411/zed-overlay"


def gh_api(endpoint: str) -> dict:
    response = subprocess.run(["gh", "api", endpoint], capture_output=True, check=True, text=True, timeout=60)
    result = json.loads(response.stdout)
    require(isinstance(result, dict), "Invalid GitHub response")
    return result


def resolve_tag(tag: str) -> str:
    require(re.fullmatch(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", tag) is not None, "Invalid stable tag")
    release = gh_api(f"repos/{UPSTREAM}/releases/tags/{tag}")
    require(release.get("tag_name") == tag and release.get("draft") is False
            and release.get("prerelease") is False, "Not a stable release")
    ref = gh_api(f"repos/{UPSTREAM}/git/ref/tags/{tag}")
    require(ref.get("ref") == f"refs/tags/{tag}", "Unexpected tag ref")
    obj = ref["object"]
    sha = obj["sha"]
    require(re.fullmatch(r"[a-f0-9]{40}", sha) is not None, "Invalid tag SHA")
    if obj["type"] == "tag":
        annotated = gh_api(f"repos/{UPSTREAM}/git/tags/{sha}")
        require(annotated.get("sha") == sha and annotated.get("tag") == tag, "Unexpected annotated tag")
        obj = annotated["object"]
    require(obj["type"] == "commit" and re.fullmatch(r"[a-f0-9]{40}", obj["sha"]) is not None,
            "Release tag does not resolve to a commit")
    return obj["sha"]


def prepare(tag: str, expected_commit: str, dry_run: bool) -> None:
    base = os.environ["GITHUB_SHA"]
    verify_checkout(ROOT, base)
    overlay_policy.validate_overlay(ROOT)
    removed, fallback = accepted(ROOT)
    commit = resolve_tag(tag)
    require(not expected_commit or commit == expected_commit, "Upstream tag moved after discovery")
    version = tag[1:]
    require(packaging.parse_stable_version(version) > packaging.parse_stable_version(fallback), "Not a newer release")
    print(f"Remove {removed}; retain {fallback}; add {version} ({commit})")
    if dry_run:
        return
    temp = Path(os.environ["RUNNER_TEMP"])
    workspace = temp / "zed-overlay"
    subprocess.run(["git", "clone", "--no-local", "--no-checkout", str(ROOT), str(workspace)], check=True)
    git(workspace, "remote", "remove", "origin")
    git(workspace, "checkout", "--detach", base)
    verify_checkout(workspace, base)
    result = packaging.prepare_release(workspace, version, dry_run=False)
    package = workspace / "app-editors/zed"
    require(not result.plan.reuse_existing_patch, "Unexpected preexisting candidate patch")
    (package / f"zed-{removed}.ebuild").unlink()
    (package / "files" / f"zed-{removed}-wayland-only.patch").unlink()
    env = {**os.environ, "EXPECTED_UPSTREAM_COMMIT": commit, "FALLBACK_VERSION": fallback}
    subprocess.run(["bash", str(workspace / "scripts/ci/independent-crates.sh"), version,
                    str(result.plan.target_ebuild), str(result.plan.target_patch), str(workspace)], env=env, check=True)
    distribution.verify_rotation_manifest(ROOT / "app-editors/zed/Manifest", package / "Manifest",
                                          package / f"zed-{fallback}.ebuild", result.plan.target_ebuild)
    git(workspace, "add", "-A", "--", "app-editors/zed")
    overlay_policy.validate_overlay(workspace)
    tree = candidate_tree(workspace, version, removed)
    require(accepted(workspace) == (fallback, version), "Unexpected candidate retention")
    unstaged = git(workspace, "diff", "--name-status", "--no-renames").decode().strip()
    untracked = git(workspace, "ls-files", "--others", "--exclude-standard").decode().strip()
    require(not unstaged and not untracked,
            f"Unexpected files after candidate preparation: unstaged={unstaged!r}; untracked={untracked!r}")
    bundle = temp / "crates-distribution"
    archive_name, metadata_name = distribution.names(version)
    metadata = distribution.read_metadata(bundle / metadata_name, version)
    require(metadata["upstream_commit"] == commit, "Crates upstream identity mismatch")
    distribution.validate_archive(metadata, bundle / archive_name)
    require(distribution.sync.parse_entries(result.plan.target_ebuild.read_text()) == metadata["git_crates"],
            "Candidate GIT_CRATES mismatch")
    handoff = temp / "release-handoff"
    handoff.mkdir()
    evidence = {"base": base, "tree": tree, "run": os.environ["GITHUB_RUN_ID"],
                "attempt": os.environ["GITHUB_RUN_ATTEMPT"], "tag": tag, "commit": commit,
                "archive_mode": (temp / "zed-independent/logs/result.txt").read_text().strip(),
                "metadata_sha256": distribution.sha256(bundle / metadata_name)}
    (handoff / "release.json").write_text(json.dumps(evidence, sort_keys=True) + "\n")
    (handoff / "candidate.patch").write_bytes(git(workspace, "diff", "--cached", "--binary", "--full-index", "--no-renames", "--no-ext-diff"))
    for name in (archive_name, metadata_name):
        (bundle / name).rename(handoff / name)
    verify_checkout(ROOT, base)
    require(resolve_tag(tag) == commit, "Upstream tag moved during Prepare")
    print("Prepared release:", json.dumps(evidence))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--commit", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        prepare(args.release_tag, args.commit, args.dry_run)
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Prepare failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
