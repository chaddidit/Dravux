"""Installer behavior: safe parents, exclusive publication, verification, host detection, and Windows calls.

Most tests call the installer in this process so that a race or a failure can be placed at one exact
step. CommandLineTests runs the real program and also runs on Windows.
"""

import contextlib
import ctypes
import errno
import io
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "scripts" / "dravux_installer.py"
SOURCE = ROOT / "plugins" / "dravux" / "skills" / "dravux"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
POSIX_ONLY = unittest.skipIf(os.name == "nt", "POSIX owners, modes, links, and directory descriptors")
FOLDERS = {"--claude": ".claude", "--codex": ".agents"}
sys.path.insert(0, str(ROOT / "scripts"))

import dravux_installer as installer  # noqa: E402
import dravux_fs  # noqa: E402


def snapshot(root):
    """Every path under root with its bytes or link target, to prove that nothing changed."""
    found = {}
    for path in sorted(Path(root).rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            found[relative] = "link:" + os.readlink(path)
        else:
            found[relative] = path.read_bytes() if path.is_file() else "folder"
    return found


class InstallerCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="dravux installer ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(os.path.realpath(temporary.name))
        self.home = self.base / "home"
        self.home.mkdir()

    def folder(self, name):
        path = self.base / name
        path.mkdir(parents=True)
        return path

    def run_main(self, *arguments, home=None, answers=None, real_validators=True):
        """Run main() here. answers simulates a terminal; otherwise standard input is not one."""
        out, err = (io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="\n") for _ in range(2))
        numbers = [getattr(signal, name) for name in ("SIGHUP", "SIGINT", "SIGTERM") if hasattr(signal, name)]
        handlers = {number: signal.getsignal(number) for number in numbers}
        home_text = str(self.home if home is None else home)
        stack = contextlib.ExitStack()
        with stack:
            stack.enter_context(mock.patch.dict(os.environ, {"HOME": home_text, "USERPROFILE": home_text}))
            stack.enter_context(mock.patch.object(sys, "stdin", SimpleNamespace(isatty=lambda: answers is not None)))
            stack.enter_context(mock.patch("builtins.input", side_effect=list(answers or []) + [EOFError()]))
            if not real_validators:
                stack.enter_context(mock.patch.object(installer, "validator_problem", return_value=""))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            try:
                code = installer.main([str(argument) for argument in arguments])
            except SystemExit as exc:
                code = exc.code
            finally:
                for number, handler in handlers.items():
                    signal.signal(number, handler)
        texts = []
        for stream in (out, err):
            stream.flush()
            texts.append(stream.buffer.getvalue().decode("utf-8"))
        return SimpleNamespace(code=code, out=texts[0], err=texts[1])

    def quick(self, *arguments, **options):
        """run_main without the validator subprocesses, for tests about something else."""
        return self.run_main(*arguments, real_validators=False, **options)

    def assertCode(self, result, code):
        self.assertEqual(result.code, code, result.out + result.err)
        self.assertNotIn("Traceback", result.err)


def make_parents(path):
    """mkdir -p with mode 0755 under any umask, so only the entry under test can be writable by others."""
    for folder in reversed((path, *path.parents)):
        if not folder.exists():
            folder.mkdir()
            folder.chmod(0o755)


def changed_status(target, when=lambda: True, **fields):
    """An os.lstat or os.fstat replacement that reports different fields for one entry."""
    wanted = os.stat(target, follow_symlinks=False)
    index = {"st_mode": 0, "st_uid": 4, "st_gid": 5}

    def replacement(real):
        def call(*arguments, **keywords):
            status = real(*arguments, **keywords)
            if (status.st_dev, status.st_ino) == (wanted.st_dev, wanted.st_ino) and when():
                values = list(status)
                for name, value in fields.items():
                    values[index[name]] = value
                return os.stat_result(values)
            return status
        return call

    return replacement


@contextlib.contextmanager
def altered(target, functions=("lstat", "fstat"), when=lambda: True, **fields):
    replacement = changed_status(target, when, **fields)
    with contextlib.ExitStack() as stack:
        for name in functions:
            stack.enter_context(mock.patch.object(os, name, replacement(getattr(os, name))))
        yield


@contextlib.contextmanager
def private_group(target, members=(), accounts=None):
    """Make target's group look like the user's own primary group with exactly these members."""
    me = SimpleNamespace(pw_name="me", pw_uid=os.getuid(), pw_gid=os.stat(target).st_gid)
    with mock.patch.object(os, "getgid", return_value=me.pw_gid), \
            mock.patch.object(dravux_fs.pwd, "getpwuid", return_value=me), \
            mock.patch.object(dravux_fs.pwd, "getpwall", return_value=[me] if accounts is None else accounts), \
            mock.patch.object(dravux_fs.pwd, "getpwnam", side_effect=KeyError("not root")), \
            mock.patch.object(dravux_fs.grp, "getgrgid", return_value=SimpleNamespace(gr_mem=list(members))):
        yield


class CommandLineTests(unittest.TestCase):
    """The real program in a child process, on every platform in CI."""

    def run_cli(self, *arguments, home, cwd=None, extra=None):
        environment = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
        environment.update({"HOME": str(home), "USERPROFILE": str(home)}, **(extra or {}))
        return subprocess.run(
            [sys.executable, str(INSTALLER), *map(str, arguments)], cwd=cwd, env=environment,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False,
        )

    def test_install_verify_refuse_and_detect_tampering_for_every_route(self):
        with tempfile.TemporaryDirectory(prefix="dravux install space ") as tmp:
            base = Path(os.path.realpath(tmp))
            home, project, elsewhere = base / "Home Ω", base / "Project ; Ω", base / "elsewhere"
            for path in (home, project, elsewhere):
                path.mkdir()
            for flag, folder in FOLDERS.items():
                for scope, root in ((("--personal",), home), (("--project-dir", project), project)):
                    with self.subTest(flag=flag, scope=scope[0]):
                        destination = root / folder / "skills" / "dravux"
                        installed = self.run_cli("setup", flag, *scope, home=home, cwd=elsewhere)
                        self.assertEqual(installed.returncode, 0, installed.stderr)
                        self.assertIn(f"INSTALLED: Dravux {VERSION}", installed.stdout)
                        self.assertIn(f"Destination: {destination}", installed.stdout)
                        self.assertEqual(snapshot(destination), snapshot(SOURCE))
                        for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
                            self.assertEqual((destination / name).read_bytes(), (ROOT / name).read_bytes())
                        verified = self.run_cli("verify", flag, *scope, home=home, cwd=elsewhere)
                        self.assertEqual(verified.returncode, 0, verified.stderr)
                        self.assertIn("byte-identical", verified.stdout)
                        again = self.run_cli(flag, *scope, home=home, cwd=elsewhere)
                        self.assertEqual(again.returncode, 4, again.stderr)
                        self.assertIn("refusing to merge or overwrite", again.stderr)
                        # Verification and refusal are read-only, and Python left no bytecode behind.
                        self.assertEqual(snapshot(destination), snapshot(SOURCE))
            self.assertEqual(snapshot(elsewhere), {})
            skill = project / ".agents" / "skills" / "dravux" / "SKILL.md"
            skill.write_bytes(skill.read_bytes() + b"\ntampered\n")
            result = self.run_cli("verify", "--codex", "--project-dir", project, home=home)
            self.assertEqual(result.returncode, 5, result.stdout)
            self.assertIn(f'Installed files differ from Dravux {VERSION}: "SKILL.md"', result.stderr)
            result = self.run_cli("doctor", "--project-dir", project, home=home)
            self.assertEqual(result.returncode, 5, result.stdout + result.stderr)
            self.assertIn("RESULT: 1 installed copy or copies need attention", result.stdout)

    def test_relative_home_is_refused_and_leaves_the_working_directory_alone(self):
        # Apple's Python resolves its bytecode cache under HOME, so a relative HOME once wrote into the cwd.
        with tempfile.TemporaryDirectory() as tmp:
            for command in ("setup", "verify"):
                result = self.run_cli(command, "--codex", "--personal", home="relative-home", cwd=tmp)
                self.assertEqual(result.returncode, 3, result.stderr)
            self.assertEqual(snapshot(tmp), {})

    @POSIX_ONLY
    def test_a_signal_cleans_staging_and_reports_its_number(self):
        runner = (
            "import os, signal, sys\n"
            "sys.path.insert(0, sys.argv[1]); number = int(sys.argv[2])\n"
            "import dravux_installer, dravux_fs\n"
            "signal.signal(number, signal.SIG_DFL)\n"
            "real = dravux_fs._PosixStaging.copy_from\n"
            "def copy_from(self, source):\n"
            "    real(self, source); os.kill(os.getpid(), number)\n"
            "dravux_fs._PosixStaging.copy_from = copy_from\n"
            "sys.exit(dravux_installer.main(sys.argv[3:]))\n"
        )
        for number in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=number), tempfile.TemporaryDirectory() as tmp:
                result = subprocess.run(
                    [sys.executable, "-B", "-c", runner, str(ROOT / "scripts"), str(int(number)),
                     "--codex", "--project-dir", tmp],
                    capture_output=True, text=True, timeout=60, check=False,
                )
                self.assertEqual(result.returncode, 128 + number, result.stdout + result.stderr)
                self.assertNotIn("INSTALLED:", result.stdout)
                self.assertEqual(list(Path(tmp, ".agents", "skills").iterdir()), [])

    @POSIX_ONLY
    def test_a_signal_during_the_final_move_cannot_split_it(self):
        runner = (
            "import os, signal, sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import dravux_installer, dravux_fs\n"
            "signal.signal(signal.SIGTERM, signal.SIG_DFL)\n"
            "real = dravux_fs.exclusive_rename\n"
            "def rename(parent, source):\n"
            "    os.kill(os.getpid(), signal.SIGTERM); real(parent, source); os.kill(os.getpid(), signal.SIGTERM)\n"
            "dravux_fs.exclusive_rename = rename\n"
            "sys.exit(dravux_installer.main(sys.argv[2:]))\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "-B", "-c", runner, str(ROOT / "scripts"), "--codex", "--project-dir", tmp],
                capture_output=True, text=True, timeout=60, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual([path.name for path in Path(tmp, ".agents", "skills").iterdir()], ["dravux"])


class SetupAndDoctorTests(InstallerCase):
    def test_flags_for_one_folder_install_once_and_two_folders_install_twice(self):
        project = self.folder("shared")
        result = self.quick("--codex", "--antigravity", "--grok", "--copilot", "--agents", "--project-dir", project)
        self.assertCode(result, 0)
        self.assertEqual(result.out.count("INSTALLED:"), 1)
        self.assertIn("Platform: codex, antigravity, grok, copilot, agents", result.out)
        project = self.folder("both")
        result = self.quick("--claude", "--codex", "--project-dir", project)
        self.assertCode(result, 0)
        self.assertEqual(result.out.count("INSTALLED:"), 2)

    def test_a_request_that_cannot_fully_succeed_writes_nothing(self):
        project = self.folder("project")
        (project / ".agents" / "skills" / "dravux").mkdir(parents=True)
        before = snapshot(project)
        result = self.quick("--claude", "--codex", "--project-dir", project)
        self.assertCode(result, 4)
        self.assertEqual(snapshot(project), before)

    def test_usage_errors_exit_two_without_a_terminal(self):
        project = self.folder("project")
        for arguments in (
            ("--codex",),
            ("--project-dir", project),
            ("setup",),
            ("verify",),
            ("verify", "--codex"),
            ("--codex", "--personal", "--project-dir", project),
            ("--codx", "--personal"),
            ("--cod", "--personal"),
            ("remove", "--codex", "--personal"),
            ("--codex", "--project-dir", self.base / "missing", "--project-dir", project),
            ("verify", "--codex", "--project-dir", project, "--project-dir", project),
            ("--codex", "--personal", "--personal"),
            ("doctor", "--claude"),
            ("doctor", "--codex", "--project-dir", project),
            ("doctor", "--personal"),
            ("doctor", "--project-dir", project, "--project-dir", project),
        ):
            with self.subTest(arguments=arguments):
                self.assertCode(self.quick(*arguments), 2)
        self.assertCode(self.quick("verify", answers=["1"]), 2)
        self.assertEqual(snapshot(self.base), {"home": "folder", "project": "folder"})

    def test_guided_setup_asks_until_it_has_a_host_and_a_scope(self):
        project = self.folder("project")
        with mock.patch.object(installer.shutil, "which", return_value=None):
            result = self.quick(answers=["9", "3", "1", str(project)])
        self.assertCode(result, 0)
        self.assertIn("Please type one of: 1, 2, 3", result.out)
        for folder in FOLDERS.values():
            self.assertTrue((project / folder / "skills" / "dravux" / "SKILL.md").is_file())
        result = self.quick("--codex", answers=["2"])
        self.assertCode(result, 0)
        self.assertTrue((self.home / ".agents" / "skills" / "dravux" / "SKILL.md").is_file())

    def test_guided_setup_can_be_stopped_at_every_question(self):
        for answers in (["q"], [], ["1", "q"], ["1"], ["1", "1"]):
            with self.subTest(answers=answers):
                result = self.quick(answers=answers)
                self.assertCode(result, 2)
                self.assertIn("Stopped before installing anything.", result.err)
        self.assertEqual(snapshot(self.home), {})

    def test_the_default_answer_follows_the_detected_hosts(self):
        for commands, default in (((), "1"), (("claude",), "1"), (("codex",), "2"), (("agy",), "2"),
                                  (("claude", "codex"), "3")):
            with self.subTest(commands=commands), \
                    mock.patch.object(installer.shutil, "which", side_effect=lambda name: name if name in commands else None), \
                    mock.patch.object(installer, "home_folder", return_value=str(self.home)), \
                    mock.patch.object(installer, "_choose", return_value=["claude"]) as choose, \
                    contextlib.redirect_stdout(io.StringIO()):
                installer.ask_for_platforms(dravux_fs.system_ops())
                self.assertEqual(choose.call_args.args[2], default)

    def test_only_positive_signals_count_as_a_detected_host(self):
        # Folders outlive the tools that made them; a leftover folder must never select a host.
        for leftover in (".claude", ".codex", ".cursor", ".gemini/antigravity", ".agents"):
            (self.home / leftover).mkdir(parents=True)
        with mock.patch.object(installer.shutil, "which", return_value=None):
            self.assertEqual(installer.detect_hosts(str(self.home)), [])
            self.assertEqual(installer.detect_hosts(None), [])
            (self.home / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
            (self.home / ".codex" / "config.toml").write_text("", encoding="utf-8")
            found = installer.detect_hosts(str(self.home))
        self.assertEqual([(host, flag) for host, flag, _ in found], [("Claude Code", "claude"), ("Codex", "codex")])
        self.assertIn("~/.claude/settings.json exists", found[0][2])
        with mock.patch.object(installer.shutil, "which", side_effect=lambda name: name if name == "agy" else None):
            self.assertEqual(installer.detect_hosts(None), [("Antigravity", "antigravity", "`agy` is on PATH")])

    def test_shadow_copies_are_reported_and_never_touched(self):
        for folder in installer.SHADOW_FOLDERS:
            path = self.home / folder
            path.mkdir(parents=True)
            (path / "SKILL.md").write_text("old", encoding="utf-8")
        before = snapshot(self.home)
        project = self.folder("project")
        result = self.quick("--codex", "--project-dir", project)
        self.assertCode(result, 0)
        for folder in installer.SHADOW_FOLDERS:
            self.assertIn(f"another Dravux copy can shadow or duplicate this one: {self.home / folder}", result.err)
        self.assertEqual(snapshot(self.home), before)
        self.assertCode(self.quick("--codex", "--personal"), 0)
        result = self.quick("verify", "--codex", "--project-dir", project)
        self.assertCode(result, 0)
        self.assertIn("a personal copy is also installed", result.err)

    def test_doctor_reports_health_without_writing(self):
        before = snapshot(self.base)
        result = self.run_main("doctor")
        self.assertCode(result, 0)
        self.assertIn("OK: bundled self-test (valid fixture accepted, hostile fixture rejected)", result.out)
        self.assertIn("Installed copies: none found", result.out)
        self.assertEqual(snapshot(self.base), before)
        project = self.folder("project")
        self.assertCode(self.quick("--claude", "--project-dir", project), 0)
        before = snapshot(self.base)
        result = self.quick("doctor", "--project-dir", project)
        self.assertCode(result, 0)
        self.assertIn("OK: project copy matches this version", result.out)
        self.assertIn("RESULT: healthy", result.out)
        self.assertEqual(snapshot(self.base), before)

    def test_doctor_fails_when_the_bundled_validator_accepts_a_hostile_fixture(self):
        with mock.patch.object(installer, "_run_validator") as run:
            run.return_value = SimpleNamespace(returncode=0, stdout="VALID Dravux report", stderr="")
            self.assertIn("operational validator", installer.self_test_problem(SOURCE))
            run.side_effect = lambda skill, script, *rest: SimpleNamespace(
                returncode=0, stderr="",
                stdout="DRAVUX RUN RECEIPT" if script == "dravux_run.py" else "VALID Dravux report")
            self.assertIn("unknown-property.invalid.json exited 0, expected 1", installer.self_test_problem(SOURCE))


@POSIX_ONLY
class InstallSafetyTests(InstallerCase):
    def setUp(self):
        super().setUp()
        self.project = self.folder("project")
        self.skills = self.project / ".agents" / "skills"

    def install(self, **options):
        return self.quick("--codex", "--project-dir", self.project, **options)

    def verify(self, **options):
        return self.quick("verify", "--codex", "--project-dir", self.project, **options)

    # --- Base folder ---

    def test_unusable_home_values_are_refused(self):
        for home in ("", "relative-home", "/", str(self.base / "missing")):
            for command in ("setup", "verify"):
                with self.subTest(home=home, command=command):
                    self.assertCode(self.quick(command, "--codex", "--personal", home=home), 3)
        missing = self.base / "missing"
        self.assertCode(self.quick("--codex", "--project-dir", missing), 3)
        self.assertFalse(missing.exists())

    def test_symlinked_project_is_refused_with_any_trailing_slash_spelling(self):
        link = self.base / "link"
        link.symlink_to(self.project, target_is_directory=True)
        for command in ("setup", "verify"):
            for spelling in ("", "/", "/.", "//./"):
                with self.subTest(command=command, spelling=spelling):
                    result = self.quick(command, "--claude", "--project-dir", str(link) + spelling)
                    self.assertCode(result, 3)
        self.assertEqual(snapshot(self.project), {})

    def test_root_dot_spellings_resolve_like_root(self):
        ops = dravux_fs.system_ops()
        for spelling in ("/", "/.", "/./", "//"):
            with self.subTest(spelling=spelling):
                self.assertEqual(os.stat(ops.resolve_base(spelling, True)).st_ino, os.stat("/").st_ino)

    def test_relative_project_with_trailing_dot_installs_and_verifies(self):
        previous = os.getcwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.base)
        for command in ("setup", "verify"):
            self.assertCode(self.quick(command, "--codex", "--project-dir", "project//./"), 0)

    def test_home_symlink_is_resolved_before_anything_is_checked_or_written(self):
        alias = self.base / "alias"
        alias.symlink_to(self.home, target_is_directory=True)
        result = self.quick("--codex", "--personal", home=alias)
        self.assertCode(result, 0)
        self.assertIn(f"Destination: {self.home / '.agents/skills/dravux'}", result.out)
        before = snapshot(self.home)
        self.assertCode(self.quick("--codex", "--personal", home=alias), 4)
        self.assertEqual(snapshot(self.home), before)
        self.assertCode(self.quick("verify", "--codex", "--personal", home=alias), 0)

    def test_format_characters_that_languages_need_are_allowed(self):
        for character in ("\u200d", "\u200c", "\u00ad"):
            project = self.folder("proj" + character)
            for scope in (("--project-dir", project), ("--personal",)):
                for command in ("setup", "verify"):
                    with self.subTest(character=ascii(character), scope=scope[0], command=command):
                        self.assertCode(self.quick(command, "--codex" if scope[0] == "--personal" else "--claude",
                                                   *scope, home=project), 0)

    def test_control_and_direction_characters_cannot_forge_a_receipt(self):
        characters = "\n\t\u0085\u2028\u2029\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"
        for character in characters:
            project = self.folder("proj" + character + "INSTALLED: Dravux 9.9.9 (forged)")
            for scope in (("--project-dir", project), ("--personal",)):
                for command in ("setup", "verify"):
                    with self.subTest(character=ascii(character), scope=scope[0], command=command):
                        result = self.quick(command, "--codex", *scope, home=project)
                        self.assertCode(result, 3)
                        self.assertIn(f"contains U+{ord(character):04X}", result.err)
                        self.assertFalse(any(line.startswith("INSTALLED:") for line in result.out.splitlines()))
            self.assertEqual(snapshot(project), {})

    def test_physical_path_text_is_checked_after_resolution(self):
        trimmed, selected = self.folder("selected"), self.folder("selected\n")
        alias = self.base / "alias\n"
        alias.symlink_to(self.home, target_is_directory=True)
        plain = self.base / "plain-alias"
        plain.symlink_to(selected, target_is_directory=True)
        for home in (selected, str(selected) + "/.", alias, plain):
            with self.subTest(home=ascii(str(home))):
                result = self.quick("--codex", "--personal", home=home)
                self.assertCode(result, 3)
                self.assertIn("contains U+000A", result.err)
        self.assertEqual((snapshot(trimmed), snapshot(selected), snapshot(self.home)), ({}, {}, {}))
        # NUL and lone surrogates cannot be macOS file names, so supply them as the resolved text.
        for codepoint in (0, 0xD800):
            with mock.patch.object(os.path, "realpath", return_value="/proj" + chr(codepoint)), \
                    self.assertRaisesRegex(ValueError, f"contains U\\+{codepoint:04X}"):
                dravux_fs.system_ops().resolve_base("/", False)

    def test_project_swapped_while_it_is_resolved_never_redirects_the_install(self):
        real = os.path.realpath
        for kind in ("symlink", "directory"):
            for timing in ("before", "after"):
                with self.subTest(kind=kind, timing=timing):
                    root = self.folder(f"{kind}-{timing}")
                    project, held, outside = root / "project", root / "held", root / "outside"
                    project.mkdir()
                    outside.mkdir()

                    def raced(path, **keywords):
                        result = real(path, **keywords) if timing == "after" else None
                        if str(path) == str(project) and not held.exists():
                            project.rename(held)
                            if kind == "symlink":
                                project.symlink_to(outside, target_is_directory=True)
                            else:
                                project.mkdir()
                        return real(path, **keywords) if result is None else result

                    with mock.patch.object(os.path, "realpath", raced):
                        result = self.quick("--codex", "--project-dir", project)
                    # A real folder that now has the requested name is the requested folder.
                    self.assertCode(result, 3 if kind == "symlink" else 0)
                    self.assertEqual((snapshot(held), snapshot(outside)), ({}, {}))

    # --- Parents ---

    def test_symlinked_parents_are_refused_without_writing_through(self):
        for component in ("platform", "skills"):
            with self.subTest(component=component):
                project = self.folder(component)
                redirected = project / "redirected"
                redirected.mkdir()
                if component == "platform":
                    (project / ".agents").symlink_to(redirected, target_is_directory=True)
                else:
                    (project / ".agents").mkdir()
                    (project / ".agents" / "skills").symlink_to(redirected, target_is_directory=True)
                result = self.quick("--codex", "--project-dir", project)
                self.assertCode(result, 4)
                self.assertIn("symlink", result.err)
                self.assertEqual(snapshot(redirected), {})
        (self.project / ".agents").write_text("a file", encoding="utf-8")
        self.assertCode(self.install(), 4)

    def test_new_parents_are_private_and_existing_modes_are_kept(self):
        self.assertCode(self.install(), 0)
        for parent in (self.skills.parent, self.skills):
            self.assertEqual(stat.S_IMODE(parent.stat().st_mode), 0o700)
        existing = self.folder("existing")
        skills = existing / ".agents" / "skills"
        skills.mkdir(parents=True)
        for parent in (skills.parent, skills):
            parent.chmod(0o755)
        self.assertCode(self.quick("--codex", "--project-dir", existing), 0)
        for parent in (skills.parent, skills):
            self.assertEqual(stat.S_IMODE(parent.stat().st_mode), 0o755)

    def test_foreign_owned_parents_are_refused_before_creating_anything(self):
        foreign = os.getuid() + 10000
        for flag, folder in FOLDERS.items():
            for component in (folder, folder + "/skills"):
                for scope in ("--project-dir", "--personal"):
                    with self.subTest(component=component, scope=scope):
                        root = self.folder(f"{component}{scope}".replace("/", "-"))
                        target = root / component
                        target.mkdir(parents=True)
                        before = snapshot(root)
                        with altered(target, st_uid=foreign):
                            result = self.quick(flag, *((scope, root) if scope == "--project-dir" else (scope,)), home=root)
                        self.assertCode(result, 4)
                        self.assertIn(f"owned by uid {foreign}", result.err)
                        self.assertIn("has an unsafe owner, group or mode", result.err)
                        self.assertNotIn("chmod", result.err)
                        self.assertEqual(snapshot(root), before)

    def test_root_owned_parents_that_others_cannot_write_are_allowed(self):
        for flag, folder in FOLDERS.items():
            for component in (folder, folder + "/skills"):
                with self.subTest(component=component):
                    root = self.folder(component.replace("/", "-"))
                    target = root / component
                    make_parents(target)
                    with altered(target, st_uid=0):
                        for command in ("setup", "verify"):
                            self.assertCode(self.quick(command, flag, "--project-dir", root), 0)

    def test_owner_is_checked_again_at_every_later_step(self):
        foreign = os.getuid() + 10000
        platform = self.skills.parent
        platform.mkdir()
        phases = {
            "created": lambda: self.skills.is_dir(),
            "final": lambda: self.skills.is_dir() and any(self.skills.glob(".dravux-install.*")),
        }
        for phase, condition in phases.items():
            with self.subTest(phase=phase):
                with altered(platform, functions=("lstat",), when=condition, st_uid=foreign):
                    result = self.install()
                self.assertCode(result, 4)
                self.assertIn(f"owned by uid {foreign}", result.err)
                self.assertEqual(list(self.skills.iterdir()), [])
        with self.subTest(phase="held descriptor"):
            with altered(self.skills, functions=("fstat",), st_uid=foreign):
                result = self.install()
            self.assertCode(result, 4)
            self.assertEqual(list(self.skills.iterdir()), [])
        with self.subTest(phase="verify"):
            self.assertCode(self.install(), 0)
            with altered(platform, st_uid=foreign):
                result = self.verify()
            self.assertCode(result, 5)
            self.assertIn(f"owned by uid {foreign}", result.err)

    def test_owner_refusal_names_the_owner_and_the_requirement(self):
        foreign = os.getuid() + 10000
        for installed in (False, True):
            for owner in {foreign, 0} - {os.getuid()} if installed else {foreign}:
                with self.subTest(installed=installed, owner=owner):
                    status = SimpleNamespace(st_uid=owner, st_mode=stat.S_IFDIR | 0o755)
                    with self.assertRaises(dravux_fs.UnsafeDirectoryError) as raised:
                        dravux_fs.check_entry(status, "/test/entry", installed=installed)
                    message = str(raised.exception)
                    self.assertIn(f"owned by uid {owner}", message)
                    self.assertIn(f"must belong to the current user (uid {os.getuid()})", message)
                    self.assertEqual("or root (uid 0)" in message, not installed)
                    self.assertNotIn("chmod", message)

    def test_private_primary_group_parents_install_and_verify(self):
        for flag, folder in FOLDERS.items():
            with self.subTest(folder=folder):
                root = self.folder("group" + folder)
                skills = root / folder / "skills"
                skills.mkdir(parents=True)
                for parent in (skills.parent, skills):
                    parent.chmod(0o775)
                with private_group(skills, members=("me",)):
                    for command in ("setup", "verify"):
                        self.assertCode(self.quick(command, flag, "--project-dir", root), 0)
                self.assertEqual(stat.S_IMODE(skills.stat().st_mode), 0o775)

    def test_writable_parents_explain_the_refusal_and_the_remedy(self):
        stranger = SimpleNamespace(pw_uid=os.getuid() + 1, pw_gid=None)

        def shared_account(target):
            stranger.pw_gid = os.stat(target).st_gid
            return private_group(target, accounts=[stranger])

        @contextlib.contextmanager
        def other_group(target):
            with private_group(target), mock.patch.object(os, "getgid", return_value=-1):
                yield

        @contextlib.contextmanager
        def other_owner(target):
            with private_group(target), altered(target, st_uid=0 if os.getuid() else 10000):
                yield

        @contextlib.contextmanager
        def missing_group(target):
            with private_group(target), mock.patch.object(dravux_fs.grp, "getgrgid", side_effect=KeyError("gid")):
                yield

        cases = (
            (0o775, lambda target: private_group(target, members=("another-account",)), "another account as a member"),
            (0o775, shared_account, "another account as a member"),
            (0o775, other_group, "must use the user's primary group"),
            (0o775, other_owner, "owner"),
            (0o775, missing_group, "could not verify private primary group membership"),
            (0o777, private_group, "world-writable install entry"),
        )
        for flag, folder in FOLDERS.items():
            for component in (folder, folder + "/skills"):
                for index, (mode, condition, reason) in enumerate(cases):
                    with self.subTest(component=component, reason=reason, case=index):
                        root = self.folder(f"{component}-{index}".replace("/", "-"))
                        target = root / component
                        make_parents(target)
                        target.chmod(mode)
                        with condition(target):
                            result = self.quick(flag, "--project-dir", root)
                        self.assertCode(result, 4)
                        self.assertIn(reason, result.err)
                        change = "o-w" if mode & 0o002 else "g-w"
                        self.assertIn(f"chmod {change} {shlex.quote(str(target))}", result.err)
                        self.assertFalse((root / folder / "skills" / "dravux").exists())

    def test_setup_and_verify_share_one_rule_for_special_bits_on_parents(self):
        make_parents(self.skills)
        # Report the bits through lstat and fstat: some macOS volumes drop them after a successful chmod.
        for target in (self.skills.parent, self.skills):
            mode = target.lstat().st_mode
            for bit, change in ((stat.S_ISUID, "u-s"), (stat.S_ISGID, "g-s"), (stat.S_ISVTX, "o-t")):
                with self.subTest(target=target.name, change=change), altered(target, st_mode=mode | bit):
                    result = self.install()
                    self.assertCode(result, 4)
                    self.assertIn("setuid, setgid or sticky", result.err)
                    self.assertIn(f"chmod {change} {shlex.quote(str(target))}", result.err)
                    self.assertEqual(list(self.skills.iterdir()), [])
        self.assertCode(self.install(), 0)
        for target in (self.skills.parent, self.skills):
            with self.subTest(verify=target.name), altered(target, st_mode=target.lstat().st_mode | stat.S_ISGID):
                result = self.verify()
                self.assertCode(result, 5)
                self.assertIn(f"chmod g-s {shlex.quote(str(target))}", result.err)
                result = self.quick("doctor", "--project-dir", self.project)
                self.assertCode(result, 5)
                self.assertIn(f"chmod g-s {shlex.quote(str(target))}", result.out)

    def test_a_setgid_project_still_installs_and_verifies(self):
        real = os.mkdir

        def inheriting_mkdir(path, mode=0o777, *, dir_fd=None):
            """Linux gives a new folder the setgid bit of the folder that holds it; macOS does not."""
            real(path, mode, dir_fd=dir_fd)
            if os.stat(os.path.dirname(path) or ".", dir_fd=dir_fd).st_mode & stat.S_ISGID:
                os.chmod(path, mode | stat.S_ISGID, dir_fd=dir_fd)

        self.project.chmod(0o2755)
        with mock.patch.object(os, "mkdir", inheriting_mkdir):
            self.assertCode(self.install(), 0)
        self.assertCode(self.verify(), 0)
        for parent in (self.skills.parent, self.skills):
            self.assertEqual(stat.S_IMODE(parent.stat().st_mode), 0o700)

    # --- Copy and publication ---

    def test_modes_do_not_depend_on_the_umask(self):
        for umask in (0o077, 0o022, 0o002, 0o000):
            with self.subTest(umask=oct(umask)):
                previous = os.umask(umask)
                try:
                    project = self.folder(f"umask-{umask:03o}")
                    project.chmod(0o755)
                    self.assertCode(self.quick("--claude", "--project-dir", project), 0)
                    self.assertCode(self.quick("verify", "--claude", "--project-dir", project), 0)
                finally:
                    os.umask(previous)
                destination = project / ".claude" / "skills" / "dravux"
                for path in [destination, *destination.rglob("*")]:
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o755 if path.is_dir() else 0o644, path)

    def test_group_writable_source_checkout_still_installs(self):
        # A checkout made under umask 002 is group-writable. Only the installed copy needs strict modes.
        source = self.folder("checkout") / "dravux"
        shutil.copytree(SOURCE, source)
        for path in [source, *source.rglob("*")]:
            path.chmod(0o775 if path.is_dir() else 0o664)
        with mock.patch.object(installer, "SOURCE", source):
            self.assertCode(self.install(), 0)
            self.assertCode(self.verify(), 0)

    def test_existing_destinations_are_never_overwritten(self):
        self.skills.mkdir(parents=True)
        destination = self.skills / "dravux"
        target = self.folder("target")
        makers = {
            "file": lambda: destination.write_text("keep", encoding="utf-8"),
            "directory": lambda: (destination.mkdir(), (destination / "keep").write_text("keep", encoding="utf-8")),
            "symlink": lambda: destination.symlink_to(target, target_is_directory=True),
            "broken symlink": lambda: destination.symlink_to(self.base / "missing", target_is_directory=True),
        }
        for kind, make in makers.items():
            with self.subTest(kind=kind):
                make()
                before = snapshot(self.project)
                self.assertCode(self.install(), 4)
                self.assertEqual(snapshot(self.project), before)
                destination.rename(self.base / kind)
        self.assertEqual(snapshot(target), {})

    def test_special_files_in_the_source_are_refused_before_copying(self):
        for kind in ("fifo", "symlink"):
            with self.subTest(kind=kind):
                source = self.folder(kind) / "dravux"
                shutil.copytree(SOURCE, source)
                if kind == "fifo":
                    os.mkfifo(source / "hostile")
                else:
                    (source / "hostile").symlink_to("/etc/hosts")
                with mock.patch.object(installer, "SOURCE", source):
                    result = self.install()
                self.assertCode(result, 3)
                self.assertIn("special file", result.err)
        self.assertEqual(snapshot(self.project), {})

    def test_special_files_that_appear_in_staging_are_refused_and_removed(self):
        sentinel = self.base / "untouched"
        sentinel.write_text("untouched", encoding="utf-8")
        sentinel.chmod(0o600)
        real = dravux_fs._PosixStaging.copy_from
        for kind in ("fifo", "symlink"):
            def tainted(staging, source):
                real(staging, source)
                target = os.path.join(staging.path, "injected")
                os.mkfifo(target) if kind == "fifo" else os.symlink(sentinel, target)

            with self.subTest(kind=kind), mock.patch.object(dravux_fs._PosixStaging, "copy_from", tainted):
                result = self.install()
                self.assertCode(result, 5)
                self.assertIn("Staging contains", result.err)
                self.assertEqual(list(self.skills.iterdir()), [])
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "untouched")
        self.assertEqual(stat.S_IMODE(sentinel.stat().st_mode), 0o600)

    def test_a_staged_copy_that_differs_or_does_not_run_is_never_published(self):
        real = dravux_fs._PosixStaging.copy_from

        def altered_copy(staging, source):
            real(staging, source)
            Path(staging.path, "SKILL.md").write_text("changed", encoding="utf-8")

        with mock.patch.object(dravux_fs._PosixStaging, "copy_from", altered_copy):
            result = self.install()
        self.assertCode(result, 5)
        self.assertIn('differs from the bundled skill: "SKILL.md"', result.err)
        self.assertEqual(list(self.skills.iterdir()), [])
        with mock.patch.object(installer, "validator_problem", side_effect=["", "it broke"]):
            result = self.run_main("--codex", "--project-dir", self.project)
        self.assertCode(result, 5)
        self.assertIn("Installed-copy validation failed (it broke)", result.err)
        self.assertEqual(list(self.skills.iterdir()), [])

    def test_failed_staging_setup_removes_only_its_own_folder(self):
        real = dravux_fs._PosixStaging._bound_descriptors

        def failed(staging):
            raise OSError("injected recording failure")

        with mock.patch.object(dravux_fs._PosixStaging, "_bound_descriptors", failed):
            result = self.install()
        self.assertCode(result, 5)
        self.assertIn("injected recording failure", result.err)
        self.assertEqual(list(self.skills.iterdir()), [])

        def substituted(staging):
            (self.skills / staging.name).rename(self.skills / "original")
            make_parents(self.skills / staging.name)
            return real(staging)

        with mock.patch.object(dravux_fs._PosixStaging, "_bound_descriptors", substituted):
            result = self.install()
        self.assertCode(result, 5)
        self.assertTrue((self.skills / "original").is_dir())
        self.assertEqual(len(list(self.skills.glob(".dravux-install.*"))), 1)

    def test_publication_refuses_substituted_parents_and_staging(self):
        real = dravux_fs._PosixStaging.publish
        for kind in ("symlink-parent", "replacement-parent", "replacement-staging"):
            with self.subTest(kind=kind):
                project = self.folder(kind)
                platform = project / ".agents"
                outside = self.folder(kind + "-outside")

                def raced(staging):
                    if kind == "replacement-staging":
                        Path(staging.path).rename(platform / "skills" / "validated-original")
                    else:
                        platform.rename(project / "validated-original")
                        if kind == "symlink-parent":
                            platform.symlink_to(outside, target_is_directory=True)
                    substitute = platform / "skills" / staging.name
                    substitute.mkdir(parents=True)
                    (substitute / "SKILL.md").write_text("unvalidated substitute", encoding="utf-8")
                    return real(staging)

                with mock.patch.object(dravux_fs._PosixStaging, "publish", raced):
                    result = self.quick("--codex", "--project-dir", project)
                self.assertIn(result.code, (4, 5), result.err)
                self.assertNotIn("INSTALLED:", result.out)
                self.assertFalse((platform / "skills" / "dravux").exists())
                substitutes = list((platform / "skills").glob(".dravux-install.*/SKILL.md"))
                self.assertEqual([path.read_text(encoding="utf-8") for path in substitutes], ["unvalidated substitute"])
                self.assertIn("cleanup refused to touch the replacement", result.err)

    def test_publication_refuses_a_destination_that_appears_at_the_last_moment(self):
        real = dravux_fs.exclusive_rename
        destination = self.skills / "dravux"

        def raced(parent, source):
            destination.mkdir()
            (destination / "sentinel").write_text("untouched", encoding="utf-8")
            return real(parent, source)

        with mock.patch.object(dravux_fs, "exclusive_rename", raced):
            result = self.install()
        self.assertCode(result, 5)
        self.assertNotIn("INSTALLED:", result.out)
        self.assertEqual(snapshot(self.skills), {"dravux": "folder", "dravux/sentinel": b"untouched"})

    def test_an_unavailable_exclusive_rename_installs_nothing(self):
        real = dravux_fs.exclusive_rename
        for condition in ("ENOSYS", "EINVAL", "architecture", "missing-syscall", "cannot-run"):
            def unavailable(parent, source):
                libc = SimpleNamespace()
                if condition != "missing-syscall":
                    failure = TypeError("cannot run") if condition == "cannot-run" else None
                    libc.syscall = mock.Mock(return_value=-1, side_effect=failure)
                machine = "unknown-cpu" if condition == "architecture" else "x86_64"
                code = getattr(errno, condition, errno.ENOSYS)
                with mock.patch.object(sys, "platform", "linux"), \
                        mock.patch("platform.machine", return_value=machine), \
                        mock.patch.object(ctypes, "CDLL", return_value=libc), \
                        mock.patch.object(ctypes, "get_errno", return_value=code):
                    return real(parent, source)

            with self.subTest(condition=condition), mock.patch.object(dravux_fs, "exclusive_rename", unavailable):
                result = self.install()
                self.assertCode(result, 5)
                self.assertIn("exclusive rename", result.err)
                self.assertEqual(list(self.skills.iterdir()), [])

    # --- Verification ---

    def test_verify_refuses_missing_extra_and_changed_entries(self):
        self.assertCode(self.verify(), 4)
        self.assertCode(self.install(), 0)
        destination = self.skills / "dravux"
        extra = destination / "unexpected.txt"
        extra.write_text("extra", encoding="utf-8")
        extra.chmod(0o644)
        result = self.verify()
        self.assertCode(result, 5)
        self.assertIn('"unexpected.txt"', result.err)
        extra.rename(self.base / "moved")
        script = destination / "scripts" / "dravux_run.py"
        script.chmod(0o755)
        result = self.verify()
        self.assertCode(result, 5)
        self.assertIn('"scripts/dravux_run.py"', result.err)
        script.chmod(0o644)
        for mode, remedy in ((0o666, "chmod o-w"), (0o664, "chmod g-w")):
            script.chmod(mode)
            result = self.verify()
            self.assertCode(result, 5)
            self.assertIn(remedy, result.err)
        script.chmod(0o644)
        script.rename(self.base / "script")
        script.symlink_to(self.base / "script")
        result = self.verify()
        self.assertCode(result, 5)
        self.assertIn("symlink or special file", result.err)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can read every file")
    def test_an_unreadable_installed_file_is_a_planned_refusal(self):
        self.assertCode(self.install(), 0)
        hidden = self.skills / "dravux" / "references" / "manual-checks.md"
        hidden.chmod(0o000)
        result = self.verify()
        self.assertCode(result, 5)
        self.assertIn("FAIL: Could not read every file", result.err)
        self.assertIn("manual-checks.md", result.err)
        result = self.quick("doctor", "--project-dir", self.project)
        self.assertCode(result, 5)
        self.assertIn("PROBLEM: ", result.out)
        self.assertIn("RESULT: 1 installed copy or copies need attention", result.out)

    def test_verify_refuses_unsafe_or_aliased_parents(self):
        self.assertCode(self.install(), 0)
        self.skills.chmod(0o777)
        result = self.verify()
        self.assertCode(result, 5)
        self.assertIn("world-writable install entry", result.err)
        self.skills.chmod(0o700)
        physical = self.project / "real"
        self.skills.parent.rename(physical)
        self.skills.parent.symlink_to(physical, target_is_directory=True)
        result = self.verify()
        self.assertCode(result, 4)
        self.assertIn("symlink", result.err)

    def test_verify_refuses_foreign_owners_and_special_mode_bits(self):
        self.assertCode(self.install(), 0)
        destination = self.skills / "dravux"
        for relative in (".", "scripts", "SKILL.md"):
            for owner in {0, os.getuid() + 10000} - {os.getuid()}:
                with self.subTest(relative=relative, owner=owner), altered(destination / relative, st_uid=owner):
                    result = self.verify()
                    self.assertCode(result, 5)
                    self.assertIn(f"owned by uid {owner}", result.err)
        # Report the bits through lstat: some macOS volumes drop them even after a successful chmod.
        for target in (self.skills.parent, self.skills, destination, destination / "scripts", destination / "SKILL.md"):
            mode = target.lstat().st_mode
            for bit in (stat.S_ISUID, stat.S_ISGID, stat.S_ISVTX):
                with self.subTest(target=target.name, bit=oct(bit)), altered(target, st_mode=mode | bit):
                    result = self.verify()
                    self.assertCode(result, 5)
                    self.assertIn("setuid, setgid or sticky", result.err)


@POSIX_ONLY
class ExclusiveRenameTests(unittest.TestCase):
    ARGUMENTS = (42, b".dravux-install.test", 42, b"dravux", 1)

    def rename(self, libc, machine="x86_64"):
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch("platform.machine", return_value=machine), \
                mock.patch.object(ctypes, "CDLL", return_value=libc):
            dravux_fs.exclusive_rename(42, ".dravux-install.test")

    def test_libc_symbol_keeps_noreplace(self):
        rename, syscall = mock.Mock(return_value=0), mock.Mock()
        self.rename(SimpleNamespace(renameat2=rename, syscall=syscall))
        rename.assert_called_once_with(*self.ARGUMENTS)
        syscall.assert_not_called()

    def test_missing_libc_symbol_uses_each_declared_syscall_number(self):
        for machine, number in (("x86_64", 316), ("aarch64", 276), ("armv7", 382), ("armv7l", 382), ("i386", 353),
                                ("i586", 353), ("i686", 353), ("ppc64le", 357), ("s390x", 347), ("riscv64", 276)):
            with self.subTest(machine=machine):
                syscall = mock.Mock(return_value=0)
                self.rename(SimpleNamespace(syscall=syscall), machine)
                syscall.assert_called_once_with(number, *self.ARGUMENTS)
                self.assertEqual(syscall.restype, ctypes.c_long)

    def test_unsupported_paths_refuse_without_replacing(self):
        syscall = mock.Mock(return_value=0)
        with self.assertRaisesRegex(OSError, "unsupported.*architecture"):
            self.rename(SimpleNamespace(syscall=syscall), "unknown-cpu")
        syscall.assert_not_called()
        for error in (errno.ENOSYS, errno.EINVAL, errno.EEXIST):
            with self.subTest(error=error), mock.patch.object(ctypes, "get_errno", return_value=error):
                syscall = mock.Mock(return_value=-1)
                with self.assertRaisesRegex(OSError, "exclusive rename") as raised:
                    self.rename(SimpleNamespace(syscall=syscall))
                self.assertEqual(raised.exception.errno, error)
                self.assertEqual(syscall.call_count, 1)
        for libc in (SimpleNamespace(), SimpleNamespace(syscall=mock.Mock(side_effect=TypeError("cannot run")))):
            with self.assertRaisesRegex(OSError, "exclusive rename.*unavailable"):
                self.rename(libc)


class FakeKernel32:
    """The five kernel32 calls over the local file system, including the sharing rule Dravux relies on."""

    def __init__(self):
        self.error = 0
        self.handles = {}
        self.moves = 0
        self.busy_moves = 0
        self.final_paths = {}

    def CreateFileW(self, path, access, share, security, disposition, flags, template):
        if not os.path.isdir(path):
            self.error = 2
            return dravux_fs._INVALID_HANDLE
        if share & 0x4 or not access & 0x1:
            raise AssertionError("a held folder must deny delete sharing and take part in sharing checks")
        handle = max(self.handles, default=100) + 1
        self.handles[handle] = os.path.realpath(path) if not flags & 0x00200000 else path
        return handle

    def GetFinalPathNameByHandleW(self, handle, buffer, size, flags):
        path = self.handles[handle]
        buffer.value = self.final_paths.get(path, "\\\\?\\" + path)
        return len(buffer.value)

    def GetFileAttributesW(self, path):
        if not os.path.lexists(path):
            return 0xFFFFFFFF
        return (0x400 if os.path.islink(path) else 0) | (0x10 if os.path.isdir(path) else 0)

    def MoveFileExW(self, source, destination, flags):
        self.moves += 1
        if flags != 0:
            raise AssertionError("the move must not be allowed to replace anything")
        if self.busy_moves or any(held == source or held.startswith(source + os.sep) for held in self.handles.values()):
            self.busy_moves = max(0, self.busy_moves - 1)
            self.error = 32
            return 0
        os.rename(source, destination)
        return 1

    def CloseHandle(self, handle):
        del self.handles[handle]
        return 1


@POSIX_ONLY
class WindowsAdapterTests(InstallerCase):
    """The Windows code path over a fake kernel32. This is not evidence from a real Windows computer."""

    def setUp(self):
        super().setUp()
        self.kernel = FakeKernel32()
        self.ops = dravux_fs._WindowsOps(self.kernel, lambda: self.kernel.error)
        self.project = self.folder("project")
        # The temporary folder has a POSIX path; test_path_rules covers the real rules.
        patched = mock.patch.object(dravux_fs, "windows_path_problem", return_value="")
        self.path_rules = dravux_fs.windows_path_problem
        patched.start()
        self.addCleanup(patched.stop)
        for target, name, value in ((installer, "system_ops", lambda: self.ops), (dravux_fs.time, "sleep", lambda _: None)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.skills = self.project / ".agents" / "skills"

    def install(self):
        return self.quick("--codex", "--project-dir", self.project)

    def test_path_rules(self):
        for path in ("C:\\Users\\me\\project", "c:/work/project", "D:\\"):
            self.assertEqual(self.path_rules(path), "", path)
        for path, reason in (
            ("\\\\server\\share\\project", "UNC"), ("//server/share", "UNC"), ("\\\\?\\C:\\x", "device path"),
            ("\\\\.\\C:", "device path"), ("C:project", "absolute"), ("\\project", "absolute"), ("project", "absolute"),
            ("C:\\a.\\b", "dot or space"), ("C:\\a \\b", "dot or space"), ("C:\\a:stream", "reserved character"),
            ("C:\\a?b", "reserved character"), ("C:\\NUL", "device name"), ("C:\\con.txt\\x", "device name"),
            ("C:\\COM1", "device name"), ("C:\\lpt\u00b9.log", "device name"), ("C:\\Aux .x", "device name"),
        ):
            with self.subTest(path=path):
                self.assertIn(reason, self.path_rules(path))
        self.assertEqual(self.path_rules("project\\sub", absolute=False), "")

    def test_install_and_verify_release_every_handle(self):
        self.assertCode(self.install(), 0)
        self.assertEqual(self.kernel.handles, {})
        self.assertEqual(snapshot(self.skills / "dravux"), snapshot(SOURCE))
        self.assertEqual([path.name for path in self.skills.iterdir()], ["dravux"])
        self.assertCode(self.quick("verify", "--codex", "--project-dir", self.project), 0)
        self.assertCode(self.install(), 4)
        self.assertEqual(self.kernel.handles, {})
        self.assertCode(self.quick("--codex", "--personal"), 0)

    def test_transient_sharing_errors_are_retried_and_lasting_ones_refused(self):
        self.kernel.busy_moves = 2
        self.assertCode(self.install(), 0)
        self.assertEqual(self.kernel.moves, 3)
        self.kernel.busy_moves = 99
        result = self.quick("--claude", "--project-dir", self.project)
        self.assertCode(result, 5)
        self.assertIn("exclusive rename failed with Windows error 32", result.err)
        self.assertEqual(self.kernel.moves, 8)
        self.assertEqual(list((self.project / ".claude" / "skills").iterdir()), [])
        self.assertEqual(self.kernel.handles, {})

    def test_a_destination_that_appears_before_the_move_is_kept(self):
        real = self.ops.move_without_replacing

        def raced(source, destination):
            Path(destination).mkdir()
            return real(source, destination)

        with mock.patch.object(self.ops, "move_without_replacing", raced):
            self.assertCode(self.install(), 5)
        self.assertEqual(self.kernel.moves, 0)
        self.assertEqual(snapshot(self.skills), {"dravux": "folder"})

    def test_junctions_and_redirected_folders_are_refused(self):
        outside = self.folder("outside")
        link = self.base / "link"
        link.symlink_to(self.project, target_is_directory=True)
        self.assertCode(self.quick("--codex", "--project-dir", link), 3)
        (self.project / ".claude").symlink_to(outside, target_is_directory=True)
        self.assertCode(self.quick("--claude", "--project-dir", self.project), 4)
        self.skills.mkdir(parents=True)
        self.kernel.final_paths[str(self.skills)] = "\\\\?\\" + str(outside)
        result = self.install()
        self.assertCode(result, 4)
        self.assertIn("folder resolves somewhere else", result.err)
        self.kernel.final_paths[str(self.project)] = "\\\\?\\UNC\\server\\share"
        result = self.install()
        self.assertCode(result, 3)
        self.assertIn("network share", result.err)
        self.assertEqual(snapshot(outside), {})
        self.assertEqual(self.kernel.handles, {})

    def test_output_folder_is_created_checked_and_cleaned_up(self):
        target, problem = self.ops.prepare_output_target(self.project, "audit-1")
        self.assertEqual((target, problem), (self.project / "dravux-audits" / "audit-1", ""))
        self.assertTrue(target.is_dir())
        release = self.folder("release")
        (release / "SKILL.md").write_text("marker", encoding="utf-8")
        target, problem = self.ops.prepare_output_target(release, None)
        self.assertIsNone(target)
        self.assertIn("guarded Dravux files. Nothing was created.", problem)
        self.assertEqual([path.name for path in release.iterdir()], ["SKILL.md"])
        self.assertEqual(self.kernel.handles, {})


class InstallerDocumentationTests(unittest.TestCase):
    def test_every_host_flag_and_exit_code_is_documented(self):
        reference = (ROOT / "docs" / "cli-reference.md").read_text(encoding="utf-8")
        launcher = (ROOT / "bin" / "dravux.js").read_text(encoding="utf-8")
        for flag in installer.PLATFORM_FOLDERS:
            self.assertIn(f"`--{flag}`", reference)
            self.assertIn(f"--{flag}", launcher)
        codes = {int(code) for code in re.findall(r"Refusal\((\d)", INSTALLER.read_text(encoding="utf-8"))}
        self.assertEqual(codes, {2, 3, 4, 5})
        section = reference.split("## `dravux_contract.py`", 1)[0]
        for code in sorted(codes | {0}):
            self.assertIn(f"| `{code}` |", section)


if __name__ == "__main__":
    unittest.main()
