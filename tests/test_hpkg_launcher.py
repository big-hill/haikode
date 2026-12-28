"""Exercise the CLI launcher shipped in the HPKG with a controlled PATH."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PackagedLauncherTests(unittest.TestCase):
    def build(self, directory, target=''):
        return subprocess.run([
            '/bin/sh', '-ec',
            '. "$1"; select_package_python; echo "$PYTHON_LIB_DIR"; '
            'PATH=$2; write_package_launcher > haikode',
            'build', str(ROOT / 'scripts/hpkg-runtime.sh'), os.environ['PATH']],
            cwd=directory, env=dict(PATH=str(directory), HAIKODE_PACKAGE_PYTHON=target),
            capture_output=True, text=True)

    def launch(self, *, installed=True, version='3.14', target='', **overrides):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            # After an OS upgrade python3 may point at a different vendor tree.
            runtimes = {'python3': 'echo wrong-runtime >&2; exit 1'}
            runtimes['python' + version] = (
                'printf "%s\\n" "$PYTHONPATH" "$@"\nexit 23')
            for name, body in runtimes.items():
                path = directory / name
                path.write_text('#!/bin/sh\n' + body + '\n')
                path.chmod(0o755)
            build = self.build(directory, target)
            self.assertEqual(build.returncode, 0, build.stderr)
            self.assertEqual(build.stdout.strip(), f'lib/python{version}/vendor-packages')
            if not installed:
                (directory / ('python' + version)).unlink()
            env = dict(PATH=tmp, HOME=tmp, PYTHONPATH='/stale/tree')
            env.update(overrides)
            return subprocess.run(['/bin/sh', './haikode', '-C', 'a b', "x'y"],
                                  cwd=tmp, env=env, capture_output=True, text=True)

    def test_package_runtime_wins_and_preserves_arguments_and_exit_status(self):
        result = self.launch()
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(result.stdout.splitlines()[1:],
                         ['-I', '-m', 'haikode', '-C', 'a b', "x'y"])

    def test_build_prefers_314_and_honors_explicit_310(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for version in ('3.14', '3.10'):
                command = directory / ('python' + version)
                command.touch()
                command.chmod(0o755)
            for target, expected in [('', '3.14'), ('3.10', '3.10')]:
                build = self.build(directory, target)
                self.assertEqual(build.returncode, 0, build.stderr)
                self.assertEqual(build.stdout.strip(), f'lib/python{expected}/vendor-packages')
                self.assertIn(f'runtime=python{expected}', (directory / 'haikode').read_text())
            (directory / 'python3.14').unlink()
            self.assertNotEqual(self.build(directory, '3.14').returncode, 0)
            self.assertNotEqual(self.build(directory, '3.9').returncode, 0)

    def test_310_only_build_and_launch(self):
        result = self.launch(version='3.10')
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(result.stdout.splitlines()[1:4], ['-I', '-m', 'haikode'])

    def test_developer_launcher_prefers_314_and_accepts_310_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            for version in ('3.10', '3.14'):
                path = Path(tmp) / ('python' + version)
                path.write_text('#!/bin/sh\necho ' + version + '\n')
                path.chmod(0o755)
                result = subprocess.run(['/bin/sh', str(ROOT / 'scripts/haikode-launcher')],
                                        env=dict(PATH=tmp, HAIKODE_HOME=str(ROOT)),
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), version)

    def test_explicit_checkout_and_legacy_alias(self):
        for env in ({'HAIKODE_HOME': '/dev tree', 'HAI_HOME': '/old'},
                    {'HAI_HOME': '/dev tree'}):
            with self.subTest(env=env):
                result = self.launch(**env)
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assertEqual(result.stdout.splitlines(),
                                 ['/dev tree:/stale/tree', '-m', 'haikode',
                                  '-C', 'a b', "x'y"])

    def test_missing_required_runtime_explains_dependency(self):
        result = self.launch(installed=False)
        self.assertEqual(result.returncode, 127)
        self.assertIn('python3.14', result.stderr)
        self.assertNotIn('wrong-runtime', result.stderr)
