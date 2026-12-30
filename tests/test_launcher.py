"""The npx launcher: help without Python, finding a real Python, and passing the result through."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "bin" / "dravux.js"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node.js is required to test the npx launcher")
class LauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="dravux npx ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(os.path.realpath(temporary.name))
        self.home = self.base / "Home with spaces"
        self.home.mkdir()

    def run_cli(self, *arguments, path=None):
        environment = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), PYTHONDONTWRITEBYTECODE="1")
        if path is not None:
            environment["PATH"] = str(path)
        return subprocess.run(
            [NODE, str(LAUNCHER), *map(str, arguments)], cwd=self.base, env=environment, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, encoding="utf-8", timeout=120, check=False,
        )

    def fake_python(self, name, body):
        """A folder holding one fake interpreter, to use as the whole PATH."""
        folder = self.base / name
        folder.mkdir()
        for command in ("python3", "python"):
            script = folder / command
            script.write_text("#!/bin/sh\n" + body, encoding="utf-8")
            script.chmod(0o755)
        return folder

    def test_help_needs_no_python(self):
        for arguments in ((), ("--help",), ("-h",), ("verify", "--help")):
            result = self.run_cli(*arguments, path="")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Usage: dravux", result.stdout)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_missing_python_explains_the_fix_and_exits_three(self):
        result = self.run_cli("--codex", "--personal", path="")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("Dravux needs Python 3.10 or newer", result.stderr)
        self.assertIn("https://www.python.org/downloads/", result.stderr)
        self.assertIn("Nothing was installed", result.stderr)
        self.assertEqual(list(self.home.iterdir()), [])

    @unittest.skipIf(os.name == "nt", "the fake interpreters are shell scripts")
    def test_a_stub_or_an_old_python_is_never_used(self):
        for name, body in (
            ("store stub", "exit 9009\n"),
            ("silent stub", "exit 0\n"),
            ("chatty stub", "echo Python was not found\nexit 0\n"),
            ("old python", "echo AssertionError >&2\nexit 1\n"),
        ):
            with self.subTest(kind=name):
                result = self.run_cli("--codex", "--personal", path=self.fake_python(name, body))
                self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_node_below_twenty_stops_before_python_is_looked_for(self):
        preload = self.base / "version.js"
        for version, code in (("12.22.0", 3), ("18.20.8", 3), ("19.9.0", 3), ("20.0.0", 2), ("100.0.0", 2)):
            with self.subTest(node=version):
                preload.write_text(
                    "Object.defineProperty(process, 'versions', "
                    f"{{ value: {{ ...process.versions, node: '{version}' }} }});\n", encoding="utf-8")
                result = subprocess.run(
                    [NODE, "--require", str(preload), str(LAUNCHER), "--unknown"], cwd=self.base,
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False,
                )
                # Python reports the unknown flag with exit 2, so exit 3 means Python never ran.
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                refused = f"ERROR: Dravux needs Node.js 20 or newer; this is {version}. Nothing was installed."
                self.assertEqual(refused in result.stderr, code == 3, result.stderr)

    def test_the_python_floor_holds_when_assertions_are_optimized_away(self):
        probe = json.loads(re.search(r"(?m)^const PROBE = (\".*\");$", LAUNCHER.read_text(encoding="utf-8")).group(1))
        for optimize in ((), ("-O",), ("-OO",)):
            for version, accepted in (((3, 9, 99), False), ((2, 7, 18), False), ((3, 10, 0), True), ((3, 15, 0), True)):
                with self.subTest(optimize=optimize, version=version):
                    result = subprocess.run(
                        [sys.executable, *optimize, "-c",
                         f"import sys; sys.version_info = {version}; exec(sys.argv[1])", probe],
                        capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode, 0 if accepted else 1, result.stderr)
                    self.assertEqual(result.stdout.startswith("DRAVUX_PY_OK:"), accepted, result.stdout)

    @unittest.skipIf(os.name == "nt", "the fake interpreter is a shell script")
    def test_an_old_optimized_python_is_never_used(self):
        old = "import sys; sys.version_info = (3, 9, 18); exec(sys.argv[2])"
        folder = self.fake_python("old optimized", f"exec \"{sys.executable}\" -O -c '{old}' \"$@\"\n")
        result = self.run_cli("doctor", path=folder)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("Dravux needs Python 3.10 or newer", result.stderr)

    @unittest.skipIf(os.name == "nt", "the fake interpreter is a shell script")
    def test_the_next_candidate_is_tried_when_the_first_is_a_stub(self):
        folder = self.fake_python("mixed", "exit 0\n")
        (folder / "python").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        result = self.run_cli("doctor", path=folder)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"Dravux {VERSION} doctor", result.stdout)

    def test_every_command_passes_arguments_and_exit_codes_through(self):
        project = self.base / "Project Ω ; literal $HOME"
        project.mkdir()
        self.assertEqual(self.run_cli("--unknown").returncode, 2)
        self.assertEqual(self.run_cli("verify", "--unknown").returncode, 2)
        self.assertEqual(self.run_cli("setup").returncode, 2)
        self.assertEqual(self.run_cli("--codex", "--project-dir", self.base / "missing").returncode, 3)
        for flag in ("--claude", "--codex"):
            for scope in (("--personal",), ("--project-dir", project)):
                with self.subTest(flag=flag, scope=scope[0]):
                    installed = self.run_cli(flag, *scope)
                    self.assertEqual(installed.returncode, 0, installed.stderr)
                    verified = self.run_cli("verify", flag, *scope)
                    self.assertEqual(verified.returncode, 0, verified.stderr)
                    self.assertIn("byte-identical", verified.stdout)
                    self.assertEqual(self.run_cli("setup", flag, *scope).returncode, 4)
        doctor = self.run_cli("doctor", "--project-dir", project)
        self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)
        self.assertEqual(doctor.stdout.count("copy matches this version"), 4)
        skill = project / ".agents" / "skills" / "dravux" / "SKILL.md"
        tampered = skill.read_bytes() + b"\ntampered\n"
        skill.write_bytes(tampered)
        self.assertEqual(self.run_cli("verify", "--codex", "--project-dir", project).returncode, 5)
        self.assertEqual(skill.read_bytes(), tampered)

    @unittest.skipIf(os.name == "nt", "POSIX signals")
    def test_a_signal_reaches_the_installer_and_its_exit_code_returns(self):
        ready = self.base / "ready"
        body = (
            'case "$*" in *DRAVUX_PY_OK*) echo DRAVUX_PY_OK:fake; exit 0;; esac\n'
            f'trap \'exit 143\' TERM\n: > "{ready}"\nwhile :; do /bin/sleep 0.05; done\n'
        )
        environment = dict(os.environ, HOME=str(self.home), PATH=str(self.fake_python("slow", body)))
        process = subprocess.Popen([NODE, str(LAUNCHER), "--codex", "--personal"], env=environment)
        try:
            deadline = time.monotonic() + 20
            while not ready.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(ready.exists(), "the fake installer never started")
            process.send_signal(signal.SIGTERM)
            self.assertEqual(process.wait(timeout=20), 143)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


class LauncherDeclarationTests(unittest.TestCase):
    def test_runtime_floors_agree_everywhere(self):
        launcher = LAUNCHER.read_text(encoding="utf-8")
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["engines"], {"node": ">=20"})
        self.assertEqual(package["bin"], {"dravux": "bin/dravux.js"})
        self.assertIn("Node.js >=20 and Python >=3.10", launcher)
        self.assertIn("sys.version_info < (3, 10)", launcher)
        self.assertLess(launcher.index("process.versions.node"), launcher.index("require("))
        # An older Node must reach the version check, so its parser has to accept the whole file.
        self.assertNotRegex(launcher, r"\?\?|\?\.\w|#\w+\s*[=(]|\bawait\b")
        for path in ("scripts/dravux_installer.py", "scripts/verify_release.py"):
            self.assertRegex((ROOT / path).read_text(encoding="utf-8"), r"sys\.version_info < \(3, 10\)")
        self.assertTrue(launcher.startswith("#!/usr/bin/env node\n"))

    def test_launcher_never_goes_through_a_shell_or_the_network(self):
        launcher = LAUNCHER.read_text(encoding="utf-8")
        self.assertNotRegex(launcher, r"shell:\s*true|\bexec(?:Sync|File)?\(|install\.sh|\bfetch\(")
        self.assertEqual(set(re.findall(r"require\('([^']+)'\)", launcher)), {"node:child_process", "node:os", "node:path"})


if __name__ == "__main__":
    unittest.main()
