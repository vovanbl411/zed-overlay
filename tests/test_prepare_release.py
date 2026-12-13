from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import prepare_release as prepare
from overlay_policy import OverlayPolicyError


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.base = "a" * 40
        self.commit = "b" * 40
        self.env = {"GITHUB_SHA": self.base, "RUNNER_TEMP": str(self.root / "runner"),
                    "GITHUB_RUN_ID": "10", "GITHUB_RUN_ATTEMPT": "1"}

    def test_dry_run_and_stale_or_non_new_release_do_not_prepare(self):
        with patch.dict(os.environ, self.env, clear=True), \
             patch.object(prepare, "ROOT", self.root), \
             patch.object(prepare, "verify_checkout"), \
             patch.object(prepare.overlay_policy, "validate_overlay"), \
             patch.object(prepare, "accepted", return_value=("1.9.0", "1.10.0")), \
             patch.object(prepare, "resolve_tag", return_value=self.commit), \
             patch.object(prepare.subprocess, "run") as run:
            prepare.prepare("v1.11.0", self.commit, True)
            with self.assertRaisesRegex(OverlayPolicyError, "moved after discovery"):
                prepare.prepare("v1.11.0", "c" * 40, False)
            with self.assertRaisesRegex(OverlayPolicyError, "Not a newer release"):
                prepare.prepare("v1.10.0", self.commit, False)
            run.assert_not_called()
            self.assertFalse((self.root / "runner").exists())

    def test_failed_validation_never_creates_handoff(self):
        subprocess.run(["git", "init", "--object-format=sha1", "-q", str(self.root)], check=True)
        prepare.git(self.root, "config", "user.name", "test")
        prepare.git(self.root, "config", "user.email", "test@example.invalid")
        prepare.git(self.root, "config", "commit.gpgsign", "false")
        package = self.root / "app-editors/zed"
        (package / "files").mkdir(parents=True)
        for version in ("1.9.0", "1.10.0"):
            (package / f"zed-{version}.ebuild").write_text("ebuild\n")
            (package / "files" / f"zed-{version}-wayland-only.patch").write_text("patch\n")
        (package / "Manifest").write_text("old\n")
        prepare.git(self.root, "add", ".")
        prepare.git(self.root, "commit", "-m", "base")
        base = prepare.git(self.root, "rev-parse", "HEAD").decode().strip()
        # The runner directory is outside the source checkout.
        with tempfile.TemporaryDirectory() as runner:
            run = subprocess.run
            def command(args, *pos, **kwargs):
                if args[0] == "bash":
                    raise subprocess.CalledProcessError(23, args)
                return run(args, *pos, **kwargs)
            with patch.dict(os.environ, {**self.env, "GITHUB_SHA": base, "RUNNER_TEMP": runner}, clear=True), \
                 patch.object(prepare, "ROOT", self.root), \
                 patch.object(prepare.overlay_policy, "validate_overlay"), \
                 patch.object(prepare, "resolve_tag", return_value=self.commit), \
                 patch.object(prepare.subprocess, "run", side_effect=command):
                with self.assertRaises(subprocess.CalledProcessError):
                    prepare.prepare("v1.11.0", self.commit, False)
            self.assertFalse((Path(runner) / "release-handoff").exists())
            self.assertEqual(prepare.git(self.root, "status", "--porcelain"), b"")
            self.assertTrue((package / "zed-1.9.0.ebuild").exists())
            self.assertFalse((package / "zed-1.11.0.ebuild").exists())

    def test_resolve_annotated_tag_and_reject_prerelease(self):
        tag = "v1.11.0"
        release = {"tag_name": tag, "draft": False, "prerelease": False}
        ref = {"ref": f"refs/tags/{tag}", "object": {"type": "tag", "sha": self.base}}
        annotated = {"sha": self.base, "tag": tag, "object": {"type": "commit", "sha": self.commit}}
        with patch.object(prepare, "gh_api", side_effect=[release, ref, annotated]):
            self.assertEqual(prepare.resolve_tag(tag), self.commit)
        with patch.object(prepare, "gh_api", return_value={**release, "prerelease": True}):
            with self.assertRaisesRegex(OverlayPolicyError, "Not a stable release"):
                prepare.resolve_tag(tag)


if __name__ == "__main__":
    unittest.main()
