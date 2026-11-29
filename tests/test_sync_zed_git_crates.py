from __future__ import annotations

import io
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
import sync_zed_git_crates as sync
import check_zed_cargo_snapshot as check

A = 'a' * 40
B = 'b' * 40
REPO = 'https://github.com/example/repo'


def entry(name: str, revision: str = A, path: str = 'repo-%commit%') -> str:
    return f"\t[{name}]='{REPO};{revision};{path}'\n"


def declaration(*entries: str) -> str:
    return 'declare -A GIT_CRATES=(\n' + ''.join(entries) + ')\n'


class SyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        self.cache = self.root / 'cache'
        self.cache.mkdir()
        self.candidate = self.root / 'candidate.ebuild'
        self.generated = self.root / 'generated.ebuild'
        (self.source / 'Cargo.toml').write_text('[workspace]\n')
        (self.source / 'corgi.toml').write_text('[tools.webrtc-prebuilt]\nversion = "x"\n')
        self.candidate.write_text('before\n' + declaration(entry('old')) + 'WEBRTC_COMMIT="x"\nafter\n')

    def setup_generated(self, names: list[str], revision: str = B) -> None:
        self.generated.write_text(declaration(*(entry(name, revision, f'repo-%commit%/{name}') for name in names)))
        (self.source / 'Cargo.lock').write_text('version = 4\n' + ''.join(
            f'[[package]]\nname = "{name}"\nversion = "1.0.0"\nsource = "git+{REPO}?rev={revision}#{revision}"\n'
            for name in names))
        with tarfile.open(self.cache / f'repo-{revision}.gh.tar.gz', 'w:gz') as tar:
            for name in names:
                data = f'[package]\nname = "{name}"\n'.encode()
                info = tarfile.TarInfo(f'repo-{revision}/{name}/Cargo.toml')
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))

    def run_sync(self) -> int:
        return sync.sync(self.candidate, self.generated, self.source, self.cache)

    def setup_curated(self, *names: str, url: str = REPO, upstream_url: str = REPO) -> None:
        self.setup_generated(list(names))
        owner = names[0]
        candidate = declaration(*(entry(name, A, f'repo-%commit%/{name}') for name in names))
        candidate += f'WEBRTC_COMMIT="x"\nlocal SHARED_COMMIT\ngit_crate_commit {owner} SHARED_COMMIT\n'
        cargo_toml = '[patch.crates-io]\n'
        for name in names:
            stem = name.replace('-', '_').upper()
            candidate += rf'''local {stem}_GIT="{name} = {{ git = \"{url}\", rev = \"${{SHARED_COMMIT}}\""
local {stem}_PATH="{name} = {{ path = \"${{WORKDIR}}/repo-${{SHARED_COMMIT}}/{name}\""
'''
            cargo_toml += f'{name} = {{ git = "{upstream_url}", rev = "{B}" }}\n'
        self.candidate.write_text(candidate)
        (self.source / 'Cargo.toml').write_text(cargo_toml)

    def assert_sync_rejected(self, message: str) -> None:
        before = self.candidate.read_bytes()
        with self.assertRaisesRegex(check.CargoSnapshotError, message):
            self.run_sync()
        self.assertEqual(before, self.candidate.read_bytes())

    def test_revision_additions_removals_and_preservation(self) -> None:
        self.setup_generated(['new', 'second'])
        before = self.candidate.read_text()
        self.assertEqual(self.run_sync(), 2)
        after = self.candidate.read_text()
        start, end, _ = sync.block(before)
        new_start, new_end, _ = sync.block(after)
        self.assertEqual(before[:start], after[:new_start])
        self.assertEqual(before[end:], after[new_end:])
        self.assertNotIn('[old]', after)
        self.assertIn(entry('new', B, 'repo-%commit%/new'), after)

    def test_existing_dependency_revision_is_updated(self) -> None:
        self.setup_generated(['old'])
        self.assertIn(A, self.candidate.read_text())
        self.assertEqual(self.run_sync(), 1)
        self.assertIn(entry('old', B, 'repo-%commit%/old'), self.candidate.read_text())
        self.assertNotIn(A, self.candidate.read_text())

    def test_async_task_repository_migration(self) -> None:
        old_repo = 'https://github.com/zed-industries/async-task'
        new_repo = 'https://github.com/smol-rs/async-task'
        old_commit = '015845a19fc31752c02367567d3b8900a406f9da'
        new_commit = '41fd3359c75e221bd8b187a8ee361aa309c1714c'
        old_block = declaration(f"\t[async-task]='{old_repo};{old_commit};async-task-%commit%'\n")
        new_block = declaration(f"\t[async-task]='{new_repo};{new_commit};async-task-%commit%'\n")
        original = old_block + rf'''WEBRTC_COMMIT="x"
# Keep this reference to {old_repo}.git unchanged.
src_prepare() {{
    local ASYNC_TASK_COMMIT
    git_crate_commit async-task ASYNC_TASK_COMMIT
    local ASYNC_TASK_GIT="async-task = {{ git = \"{old_repo}.git\", rev = \"${{ASYNC_TASK_COMMIT}}\""
    local ASYNC_TASK_PATH="async-task = {{ path = \"${{WORKDIR}}/async-task-${{ASYNC_TASK_COMMIT}}\""
}}
'''
        self.candidate.write_bytes(original.replace('\n', '\r\n').encode())
        self.generated.write_text(new_block)
        (self.source / 'Cargo.lock').write_text(
            f'[[package]]\nname = "async-task"\nsource = "git+{new_repo}?rev={new_commit}#{new_commit}"\n'
        )
        (self.source / 'Cargo.toml').write_text(
            f'[patch.crates-io]\nasync-task = {{ git = "{new_repo}", rev = "{new_commit}" }}\n'
        )
        with tarfile.open(self.cache / f'async-task-{new_commit}.gh.tar.gz', 'w:gz') as tar:
            data = b'[package]\nname = "async-task"\n'
            info = tarfile.TarInfo(f'async-task-{new_commit}/Cargo.toml')
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

        expected = original.replace(old_block, new_block).replace(f'{old_repo}.git\\"', f'{new_repo}\\"')
        log = io.StringIO()
        with redirect_stdout(log):
            for _ in range(2):
                self.assertEqual(self.run_sync(), 1)
                self.assertEqual(self.candidate.read_bytes(), expected.replace('\n', '\r\n').encode())
        self.assertEqual(log.getvalue(), f'Offline Git URL migrated for async-task: {old_repo}.git -> {new_repo}\n')

    def test_curated_revision_only_update_keeps_substitution_text(self) -> None:
        self.setup_curated('example')
        original = self.candidate.read_text()
        self.assertEqual(self.run_sync(), 1)
        self.assertEqual(self.candidate.read_text(), original.replace(A, B))

    def test_dot_git_spelling_and_identical_cpal_declarations(self) -> None:
        for url, upstream_url in ((REPO, REPO + '.git'), (REPO + '.git', REPO)):
            with self.subTest(upstream_url=upstream_url):
                self.setup_curated('cpal', url=url, upstream_url=upstream_url)
                manifest = self.source / 'Cargo.toml'
                with manifest.open('a') as stream:
                    stream.write(f'[workspace.dependencies]\ncpal = {{ git = "{upstream_url}", rev = "{B}" }}\n')
                original = self.candidate.read_text()
                self.assertEqual(self.run_sync(), 1)
                self.assertEqual(
                    self.candidate.read_text(), original.replace(A, B).replace(f'{url}\\"', f'{upstream_url}\\"')
                )

    def test_compatible_shared_commit_variable(self) -> None:
        self.setup_curated('notify', 'notify-types', upstream_url=REPO + '.git')
        manifest = self.source / 'Cargo.toml'
        with manifest.open('a') as stream:
            stream.write('[workspace.dependencies]\nnotify = "1"\nnotify-types = { version = "1" }\n')
        original = self.candidate.read_text()
        self.assertEqual(self.run_sync(), 2)
        self.assertEqual(self.candidate.read_text(), original.replace(A, B).replace(f'{REPO}\\"', f'{REPO}.git\\"'))

    def test_conflicting_shared_commit_variable(self) -> None:
        self.setup_curated('notify', 'notify-types', upstream_url=REPO + '.git')
        lock = self.source / 'Cargo.lock'
        generated = self.generated.read_text()
        owner_lock = lock.read_text().rsplit('[[package]]', 1)[0]
        self.setup_generated(['notify-types'], A)
        lock.write_text(owner_lock + lock.read_text().split('\n', 1)[1])
        self.generated.write_text(generated.replace(entry('notify-types', B, 'repo-%commit%/notify-types'),
                                                    entry('notify-types', A, 'repo-%commit%/notify-types')))
        manifest = self.source / 'Cargo.toml'
        manifest.write_text(manifest.read_text().replace(
            f'notify-types = {{ git = "{REPO}.git", rev = "{B}"',
            f'notify-types = {{ git = "{REPO}.git", rev = "{A}"',
        ))
        self.assert_sync_rejected('notify-types: incompatible offline commit variable')

    def test_rejects_conflicting_missing_and_unsupported_upstream_declarations(self) -> None:
        self.setup_curated('example')
        manifest = self.source / 'Cargo.toml'
        original = manifest.read_text()
        other = 'https://github.com/other/repo'
        cases = (
            (original + f'[workspace.dependencies]\nexample = {{ git = "{other}", rev = "{B}" }}\n',
             'conflicting upstream Git declarations'),
            ('[patch.crates-io]\n# ' + original.split('\n', 1)[1], 'absent from upstream Cargo.toml'),
            ('[workspace.dependencies]\nexample = "1"\n', 'absent from upstream Cargo.toml'),
            (original.replace(REPO, other), 'repository differs from Cargo.lock'),
            (original.replace(B, A), 'revision differs from Cargo.lock'),
            (original.replace('rev =', 'branch ='), 'unsupported upstream Git declaration'),
            (original.replace('rev =', 'tag ='), 'unsupported upstream Git declaration'),
            (original + f'[replace]\n"example:1.0.0" = {{ git = "{REPO}", rev = "{B}" }}\n',
             'unsupported upstream replace declaration'),
            (original.replace(f', rev = "{B}"', ''), 'unsupported upstream Git revision selector change'),
            (original.replace(f'git = "{REPO}", rev = "{B}"', f'rev = "{B}", git = "{REPO}"'),
             'unsupported upstream Git declaration syntax'),
            (original + f'[workspace.dependencies]\nexample = {{git = "{REPO}", rev = "{B}"}}\n',
             'do not match the upstream Git declaration syntax'),
        )
        for text, error in cases:
            with self.subTest(text=text):
                manifest.write_text(text)
                self.assert_sync_rejected(error)

    def test_rejects_missing_curated_git_entry_after_registry_transition(self) -> None:
        self.setup_curated('example')
        self.setup_generated(['different'])
        lock = self.source / 'Cargo.lock'
        with lock.open('a') as stream:
            stream.write('[[package]]\nname = "example"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n')
        self.assert_sync_rejected('references missing GIT_CRATES entry')

    def test_rejects_lock_repository_revision_and_selector_mismatches(self) -> None:
        self.setup_curated('example')
        lock = self.source / 'Cargo.lock'
        original = lock.read_text()
        for old, new, error in (
            (REPO, 'https://github.com/other/repo', 'repository differs'),
            (B, A, 'revision differs'),
            ('?rev=', '?branch=', 'selector differs from Cargo.lock'),
            (f'?rev={B}', f'?rev={A}', 'selector differs from Cargo.lock'),
        ):
            with self.subTest(error=error):
                lock.write_text(original.replace(old, new))
                self.assert_sync_rejected(error)

    def test_rejects_changed_generated_unpack_path_even_with_valid_archive(self) -> None:
        self.setup_curated('example', upstream_url=REPO + '.git')
        self.generated.write_text(declaration(entry('example', B, 'repo-%commit%/new-home')))
        with tarfile.open(self.cache / f'repo-{B}.gh.tar.gz', 'w:gz') as tar:
            data = b'[package]\nname = "example"\n'
            info = tarfile.TarInfo(f'repo-{B}/new-home/Cargo.toml')
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        self.assert_sync_rejected('differs from its GIT_CRATES unpack path')

    def test_rejects_malformed_duplicate_and_unsafe(self) -> None:
        self.setup_generated(['new'])
        good = self.generated.read_text()
        for bad in (good.replace("[new]=", "[new]=bad"),
                    good.replace(')\n', entry('new', B, 'repo-%commit%/new') + ')\n'),
                    good.replace('repo-%commit%/new', 'repo-%commit%/../new'),
                    good.replace('repo-%commit%/new', 'repo-%commit%/$(touch-x)')):
            with self.subTest(bad=bad):
                self.generated.write_text(bad)
                before = self.candidate.read_bytes()
                with self.assertRaises(check.CargoSnapshotError):
                    self.run_sync()
                self.assertEqual(before, self.candidate.read_bytes())

    def test_rejects_lock_mismatch_and_wrong_crate_identity(self) -> None:
        self.setup_generated(['new'])
        (self.source / 'Cargo.lock').write_text((self.source / 'Cargo.lock').read_text().replace(B, A))
        with self.assertRaises(check.CargoSnapshotError):
            self.run_sync()
        self.setup_generated(['new'])
        with tarfile.open(self.cache / f'repo-{B}.gh.tar.gz', 'w:gz') as tar:
            data = b'[package]\nname = "wrong"\n'
            info = tarfile.TarInfo(f'repo-{B}/new/Cargo.toml')
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        with self.assertRaisesRegex(check.CargoSnapshotError, 'identity mismatch'):
            self.run_sync()

    def test_rejects_duplicate_block(self) -> None:
        self.setup_generated(['new'])
        self.generated.write_text(self.generated.read_text() * 2)
        with self.assertRaisesRegex(check.CargoSnapshotError, 'exactly one'):
            self.run_sync()

    def test_rejects_webrtc_drift_without_modifying_candidate(self) -> None:
        self.setup_curated('example', upstream_url=REPO + '.git')
        (self.source / 'corgi.toml').write_text('[tools.webrtc-prebuilt]\nversion = "changed"\n')
        log = io.StringIO()
        with redirect_stdout(log):
            self.assert_sync_rejected('WEBRTC_COMMIT differs')
        self.assertEqual(log.getvalue(), '')


if __name__ == '__main__':
    unittest.main()
