from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from release_handoff import accepted, candidate_tree, read_artifact, git, require
from overlay_policy import OverlayPolicyError


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        git(self.root, "config", "user.name", "test")
        git(self.root, "config", "user.email", "test@example.invalid")
        self.package = self.root / "app-editors/zed"
        (self.package / "files").mkdir(parents=True)
        for version in ("1.9.0", "1.10.0"):
            self.add_version(version)
        (self.package / "Manifest").write_text("base\n")
        git(self.root, "add", ".")
        git(self.root, "commit", "-m", "base")

    def add_version(self, version):
        (self.package / f"zed-{version}.ebuild").write_text("ebuild\n")
        (self.package / "files" / f"zed-{version}-wayland-only.patch").write_text("patch\n")

    def test_rotation_and_exact_tree(self):
        self.assertEqual(accepted(self.root), ("1.9.0", "1.10.0"))
        self.add_version("1.11.0")
        (self.package / "zed-1.9.0.ebuild").unlink()
        (self.package / "files/zed-1.9.0-wayland-only.patch").unlink()
        (self.package / "Manifest").write_text("candidate\n")
        git(self.root, "add", "-A")
        tree = candidate_tree(self.root, "1.11.0", "1.9.0")
        self.assertEqual(tree, git(self.root, "write-tree").decode().strip())
        self.assertEqual(accepted(self.root), ("1.10.0", "1.11.0"))
        (self.root / "unexpected").write_text("unexpected\n")
        git(self.root, "add", ".")
        with self.assertRaises(OverlayPolicyError):
            candidate_tree(self.root, "1.11.0", "1.9.0")

    def test_artifact_rejects_extra_files_and_symlinks(self):
        artifact = self.root / "artifact"
        artifact.mkdir()
        (artifact / "release.json").write_text("{}")
        (artifact / "candidate.patch").write_text("patch")
        for suffix in (".tar.xz", ".json"):
            (artifact / ("zed-1.11.0-overlay-crates" + suffix)).write_text("data")
        self.assertEqual(read_artifact(artifact, "v1.11.0")[0], {})
        extra = artifact / "extra"
        extra.write_text("extra")
        with self.assertRaises(OverlayPolicyError):
            read_artifact(artifact, "v1.11.0")
        extra.unlink()
        (artifact / "candidate.patch").unlink()
        (artifact / "candidate.patch").symlink_to(self.package / "Manifest")
        with self.assertRaises(OverlayPolicyError):
            read_artifact(artifact, "v1.11.0")


if __name__ == "__main__":
    unittest.main()
