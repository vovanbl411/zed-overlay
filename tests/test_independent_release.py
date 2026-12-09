from __future__ import annotations

import os
import hashlib
import io
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]


class IndependentReleaseTests(unittest.TestCase):
    def test_reuse_branch_prepares_tools_without_repacking(self) -> None:
        script = (ROOT / 'scripts/ci/independent-crates.sh').read_text()
        prefix, main = script.split("\nsummary '## Independent crates preparation'", 1)
        overrides = '''
acquire_source() { :; }
prepare_portage() { :; }
prepare_generator() { touch "$MOCK_TOOLS"; }
generate() { touch "$MOCK_GENERATOR"; return 99; }
reuse() { : > "$archive"; : > "$metadata"; }
verify_inputs() { :; }
sync_metadata() { :; }
validate_candidate() { :; }
cleanup() { :; }
'''
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bindir = root / 'bin'
            bindir.mkdir()
            python = bindir / 'python3'
            python.write_text('#!/bin/sh\nprintf "reuse\\n"\n')
            python.chmod(0o755)
            summary = root / 'summary'
            summary.touch()
            env = os.environ.copy()
            env.update(PATH=f'{bindir}:' + env['PATH'], RUNNER_TEMP=str(root),
                       GITHUB_STEP_SUMMARY=str(summary), MOCK_TOOLS=str(root / 'tools-ready'),
                       MOCK_GENERATOR=str(root / 'generator-ran'))
            result = subprocess.run(['bash', '-c', prefix + '\n' + overrides +
                                     "\nsummary '## Independent crates preparation'" + main,
                                     'test', '1.2.3', str(root / 'candidate'),
                                     str(root / 'patch'), str(ROOT)],
                                    env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((root / 'tools-ready').exists())
            self.assertFalse((root / 'generator-ran').exists())
            self.assertEqual((root / 'zed-independent/logs/result.txt').read_text(), 'reuse\n')

    def test_source_acquisition_uses_src_uri_and_rejects_commit_mismatch(self) -> None:
        script = (ROOT / 'scripts/ci/independent-crates.sh').read_text()
        acquisition = script.split('\nprepare_generator() {', 1)[0] + '\nacquire_source\n'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / 'bin'
            binary.mkdir()
            archive = root / 'download.tar.gz'
            data = b'lockfile'
            with tarfile.open(archive, 'w:gz') as tar:
                entry = tarfile.TarInfo('zed-1.2.3/Cargo.lock')
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
            blob = hashlib.sha1(b'blob 8\0' + data).hexdigest()
            git = binary / 'git'
            git.write_text('''#!/bin/bash
if [[ "$1" == ls-remote ]]; then printf '%s\\trefs/tags/v1.2.3\\n' "$MOCK_COMMIT"
elif [[ "$1" == clone ]]; then mkdir "${!#}"
elif [[ "$3" == rev-parse ]]; then echo "$MOCK_COMMIT"
elif [[ "$3" == ls-tree ]]; then printf '100644 blob %s\\tCargo.lock\\0' "$MOCK_BLOB"
else exit 2; fi
''')
            git.chmod(0o755)
            curl = binary / 'curl'
            curl.write_text('''#!/bin/bash
url= dest=
while (($#)); do
  case "$1" in https://*) url=$1 ;; -o) shift; dest=$1 ;; esac
  shift
done
printf '%s' "$url" > "$MOCK_URL"
cp "$MOCK_ARCHIVE" "$dest"
''')
            curl.chmod(0o755)
            candidate = root / 'candidate.ebuild'
            candidate.write_text('https://github.com/zed-industries/zed/archive/refs/tags/v${PV/_/-}.tar.gz -> ${P}.tar.gz\n')
            summary = root / 'summary'
            summary.touch()
            env = os.environ.copy()
            env.update(PATH=f'{binary}:' + env['PATH'], MOCK_ARCHIVE=str(archive),
                       MOCK_URL=str(root / 'url'), MOCK_COMMIT='a' * 40, MOCK_BLOB=blob,
                       EXPECTED_UPSTREAM_COMMIT='a' * 40,
                       RUNNER_TEMP=str(root), GITHUB_STEP_SUMMARY=str(summary))
            command = ['bash', '-c', acquisition, 'acquire', '1.2.3', str(candidate),
                       str(root / 'patch'), str(ROOT)]
            result = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((root / 'url').read_text(),
                             'https://github.com/zed-industries/zed/archive/refs/tags/v1.2.3.tar.gz')
            self.assertEqual((root / 'zed-independent/dist/zed-1.2.3.tar.gz').read_bytes(), archive.read_bytes())
            env['MOCK_BLOB'] = '0' * 40
            second = root / 'second'
            second.mkdir()
            env['RUNNER_TEMP'] = str(second)
            result = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Git blob differs', result.stderr)

    def test_native_generator_modes_and_failure_propagation(self) -> None:
        script = (ROOT / 'scripts/ci/independent-crates.sh').read_text()
        prefix = script.split("\nsummary '## Independent crates preparation'", 1)[0]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / 'generator'
            binary.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$MOCK_ARGS"\nexit "$MOCK_STATUS"\n')
            binary.chmod(0o755)
            for mode, status in (('--write-crate-tarball', 0), ('--use-crate-tarball', 0),
                                 ('--write-crate-tarball', 42)):
                with self.subTest(mode=mode, status=status):
                    runner = root / f'runner-{mode[2:]}-{status}'
                    runner.mkdir()
                    candidate = root / 'candidate.ebuild'
                    candidate.touch()
                    env = {**os.environ, 'RUNNER_TEMP': str(runner), 'GITHUB_STEP_SUMMARY': str(root / 'summary'),
                           'MOCK_ARGS': str(root / 'args'), 'MOCK_STATUS': str(status),
                           'MOCK_BINARY': str(binary), 'MOCK_MODE': mode}
                    run = '''
cleanup() { :; }
mkdir -p "$source_dir" "$work/venv/bin"
ln -s "$MOCK_BINARY" "$work/venv/bin/pycargoebuild"
update_metadata "$MOCK_MODE"
'''
                    result = subprocess.run(['bash', '-c', prefix + run, 'test', '1.2.3',
                                             str(candidate), str(root / 'patch'), str(ROOT)],
                                            env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode, status, result.stderr)
                    args = (root / 'args').read_text().splitlines()
                    self.assertIn(mode, args)
                    self.assertIn('--no-manifest', args)
                    self.assertEqual(args[args.index('--inplace') + 1], str(candidate))
                    self.assertNotIn('--output', args)

    def test_workflows_keep_discovery_and_prepare_read_only(self) -> None:
        watcher = (ROOT / '.github/workflows/release-watcher.yml').read_text()
        update = (ROOT / '.github/workflows/release-update.yml').read_text()
        discover = watcher.split('\n  update:', 1)[0]
        prepare = update.split('\n  publish:', 1)[0]
        self.assertNotIn('contents: write', discover)
        self.assertNotIn('contents: write', prepare)
        self.assertNotIn('pull-requests: write', prepare)
        self.assertIn('timeout-minutes: 90', prepare)
        self.assertIn('!inputs.dry_run', update)
        self.assertIn("needs.prepare.result == 'success'", update)
        self.assertIn('digest-mismatch: error', update)
        self.assertIn('group: zed-release-update', update)
        self.assertIn('group: zed-release-watcher', watcher)


if __name__ == '__main__':
    unittest.main()
