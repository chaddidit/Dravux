#!/usr/bin/env python3
"""Install, verify, and diagnose Dravux skill folders.

Nothing is ever merged, overwritten, or written through a link. dravux_fs.py holds the directory
operations; this file decides what goes where and explains the result.

Exit codes: 0 done; 2 usage; 3 environment, base folder, or bundled source; 4 unsafe or occupied
destination; 5 copy, verification, or publication failure; 128+n stopped by signal n after cleanup.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path


if sys.version_info < (3, 10):
    print("ERROR: Dravux requires Python 3.10 or newer; nothing was installed.", file=sys.stderr)
    raise SystemExit(3)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "plugins" / "dravux" / "skills" / "dravux"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SOURCE / "scripts"))
try:
    from dravux_fs import SKILL_NAME, SpecialFileError, UnsafeDirectoryError, scan_tree, system_ops
    from dravux_versions import PACKAGE_VERSION
except (ImportError, OSError) as exc:
    print("ERROR: The bundled Dravux skill is incomplete: " + ascii(str(exc)), file=sys.stderr)
    raise SystemExit(3)


# Flag -> the one folder that host reads. Claude Code reads .claude/skills; the others share .agents/skills.
PLATFORM_FOLDERS = {
    "claude": ".claude",
    "agents": ".agents",
    "codex": ".agents",
    "antigravity": ".agents",
    "grok": ".agents",
    "copilot": ".agents",
}
# Places older tools or guides put a copy. A host may load one of these beside, or instead of, the
# canonical copy. Dravux reports them and never writes or removes them.
SHADOW_FOLDERS = (
    ".gemini/config/skills/dravux",
    ".gemini/antigravity/skills/dravux",
    ".codex/skills/dravux",
)
# Host, flag, commands on PATH, and files that only a configured install writes. A bare dotfolder is
# never a signal: folders such as .cursor/ outlive the tool that made them.
HOST_SIGNALS = (
    ("Claude Code", "claude", ("claude",), (".claude/settings.json", ".claude.json")),
    ("Codex", "codex", ("codex",), (".codex/config.toml",)),
    ("Antigravity", "antigravity", ("agy", "antigravity"), ()),
)


class Refusal(Exception):
    """A planned stop: an exit code plus one sentence for the user."""

    def __init__(self, code, message, cause=None):
        super().__init__(message)
        self.code = code
        self.cause = cause


class Interrupted(BaseException):
    """A termination signal, raised so that staging is cleaned up on the way out."""

    def __init__(self, number):
        super().__init__(number)
        self.number = number


def _handle_signals(handler):
    for name in ("SIGHUP", "SIGINT", "SIGTERM"):
        number = getattr(signal, name, None)
        if number is not None and signal.getsignal(number) != signal.SIG_IGN:
            signal.signal(number, handler)


def _raise_interrupted(number, _frame):
    raise Interrupted(number)


# --- Bundled source and installed copies -------------------------------------------------------------


def _run_validator(skill, script, *arguments):
    # Run from the filesystem root so a copy that only works beside this package cannot pass.
    return subprocess.run(
        [sys.executable, "-E", "-B", "-X", "utf8", str(Path(skill) / "scripts" / script), *arguments],
        cwd=os.path.abspath(os.sep),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def validator_problem(skill):
    """Run both bundled validators on their templates; return what failed, or an empty string."""
    assets = Path(skill) / "assets"
    report = _run_validator(skill, "dravux_contract.py", str(assets / "report-template.json"))
    if report.returncode != 0 or not report.stdout.startswith("VALID Dravux report"):
        return "the report validator rejected its own template"
    run = _run_validator(skill, "dravux_run.py", "validate", str(assets / "run-envelope-template.json"))
    if run.returncode != 0 or not run.stdout.startswith("DRAVUX RUN RECEIPT"):
        return "the operational validator returned no run receipt"
    return ""


def self_test_problem(skill):
    """validator_problem plus the two bundled fixtures: one must pass and one must be rejected."""
    problem = validator_problem(skill)
    for fixture, expected in (("passing/known-pass.json", 0), ("hostile/unknown-property.invalid.json", 1)):
        if not problem:
            result = _run_validator(skill, "dravux_contract.py", str(Path(skill) / "fixtures" / fixture))
            if result.returncode != expected:
                problem = f"fixture {fixture} exited {result.returncode}, expected {expected}"
    return problem


def tree_difference(ops, source_entries, folder, entries):
    """Describe how a copied tree differs from the bundled skill, or return an empty string."""
    changed = sorted(set(source_entries) ^ set(entries))
    if not changed:
        try:
            changed = sorted(
                relative
                for relative, status in source_entries.items()
                if os.path.isdir(SOURCE / relative) != os.path.isdir(os.path.join(folder, relative))
                or ops.is_executable(status) != ops.is_executable(entries[relative])
                or (
                    not os.path.isdir(SOURCE / relative)
                    and (SOURCE / relative).read_bytes() != Path(folder, relative).read_bytes()
                )
            )
        except OSError as exc:
            raise Refusal(5, "Could not read every file to compare the copy with the bundled skill.", exc)
    if not changed:
        return ""
    more = f" and {len(changed) - 5} more" if len(changed) > 5 else ""
    return ", ".join(json.dumps(relative) for relative in changed[:5]) + more


def load_source():
    try:
        entries = scan_tree(str(SOURCE))
    except SpecialFileError as exc:
        raise Refusal(3, "The bundled skill contains a symlink or special file; nothing was installed.", exc)
    except OSError as exc:
        raise Refusal(3, "The bundled Dravux skill is missing or unreadable.", exc)
    problem = validator_problem(SOURCE)
    if problem:
        raise Refusal(3, f"The bundled skill failed its own check ({problem}); nothing was installed.")
    return entries


class Copy:
    """One canonical install location: <base>/<platform folder>/skills/dravux."""

    def __init__(self, base, folder, platform, scope):
        self.base = base
        self.folder = folder
        self.platform = platform
        self.scope = scope
        self.parents = [os.path.join(base, folder), os.path.join(base, folder, "skills")]
        self.path = os.path.join(self.parents[1], SKILL_NAME)

    def describe(self):
        return f"Platform: {self.platform}\nScope: {self.scope}\nDestination: {self.path}"


def resolve_base(ops, project_dir):
    """The physical folder to install under: the named project, or the user's home folder."""
    if project_dir is not None:
        try:
            return ops.resolve_base(project_dir, True)
        except (OSError, ValueError) as exc:
            raise Refusal(3, "Could not safely enter the project directory.", exc)
    home = os.environ.get(ops.home_variable, "")
    if not os.path.isabs(home):
        raise Refusal(3, f"{ops.home_variable} must be set to an absolute path for a personal install.")
    try:
        base = ops.resolve_base(home, False)
    except (OSError, ValueError) as exc:
        raise Refusal(3, f"Could not resolve {ops.home_variable} to a physical directory.", exc)
    if os.path.dirname(base) == base:
        raise Refusal(3, f"Refusing to use {base} as {ops.home_variable}.")
    return base


def plan_copies(ops, platforms, project_dir):
    """One Copy per distinct folder, so --codex --antigravity installs once."""
    base = resolve_base(ops, project_dir)
    grouped = {}
    for platform in platforms:
        grouped.setdefault(PLATFORM_FOLDERS[platform], []).append(platform)
    scope = "personal" if project_dir is None else "project"
    return [Copy(base, folder, ", ".join(names), scope) for folder, names in grouped.items()]


# --- Install -----------------------------------------------------------------------------------------


def _require_safe_parents(ops, copy):
    for parent in copy.parents:
        if os.path.islink(parent):
            raise Refusal(4, f"Install parent is a symlink; refusing redirection: {parent}")
        if os.path.lexists(parent) and not os.path.isdir(parent):
            raise Refusal(4, f"Install parent is not a directory: {parent}")
    try:
        ops.check_chain(copy.base, copy.parents)
    except (OSError, ValueError) as exc:
        raise Refusal(4, "Install parent has an unsafe owner, group or mode; nothing was installed.", exc)


def _require_free_destination(copy):
    if os.path.lexists(copy.path):
        raise Refusal(4, f"Destination already exists; refusing to merge or overwrite: {copy.path}")


def _fill_staging(ops, staging, source_entries):
    try:
        staging.copy_from(str(SOURCE))
    except (OSError, ValueError) as exc:
        raise Refusal(5, "Copy failed; installation stopped.", exc)
    try:
        entries = scan_tree(staging.path)
    except (OSError, ValueError) as exc:
        raise Refusal(5, "Staging contains a symlink or special file; nothing was installed.", exc)
    difference = tree_difference(ops, source_entries, staging.path, entries)
    if difference:
        raise Refusal(5, f"The staged copy differs from the bundled skill: {difference}")
    problem = validator_problem(staging.path)
    if problem:
        raise Refusal(5, f"Installed-copy validation failed ({problem}); installation stopped.")


def install(ops, copy, source_entries):
    """Stage beside the destination, validate the staged copy, then publish it in one exclusive move."""
    _require_safe_parents(ops, copy)
    _require_free_destination(copy)
    for parent in copy.parents:
        if not os.path.lexists(parent):
            try:
                ops.make_private_directory(parent)
            except OSError as exc:
                raise Refusal(5, f"Could not create install parent: {parent}", exc)
    _require_safe_parents(ops, copy)
    try:
        staging = ops.open_staging(copy.base, copy.folder)
    except (OSError, ValueError) as exc:
        code = 4 if isinstance(exc, UnsafeDirectoryError) else 5
        raise Refusal(code, "Could not create and bind staging to safe install directories; installation stopped.", exc)
    try:
        _fill_staging(ops, staging, source_entries)
        _require_safe_parents(ops, copy)
        _require_free_destination(copy)
        _handle_signals(lambda *_: None)  # The move is atomic; an interrupt must not land inside it.
        try:
            staging.publish()
        except (OSError, ValueError) as exc:
            code = 4 if isinstance(exc, UnsafeDirectoryError) else 5
            raise Refusal(code, "Could not finalize without redirection or overwriting; installation stopped.", exc)
        finally:
            _handle_signals(_raise_interrupted)
    except BaseException:
        _handle_signals(lambda *_: None)  # Finish cleanup even if the user presses Ctrl-C again.
        try:
            staging.discard()
        except (OSError, ValueError):
            print("WARNING: staging moved or changed; cleanup refused to touch the replacement.", file=sys.stderr)
        raise
    finally:
        staging.close()


# --- Verify and diagnose -----------------------------------------------------------------------------


def verify(ops, copy, source_entries):
    """Refuse unless the installed copy is safe, byte-identical to this package, and runs alone."""
    for label, path in (("Platform directory", copy.parents[0]), ("Skills directory", copy.parents[1]),
                        ("Installed destination", copy.path)):
        if os.path.islink(path) or not os.path.isdir(path):
            raise Refusal(4, f"{label} is missing, not a directory, or is a symlink.")
    try:
        ops.check_chain(copy.base, copy.parents + [copy.path], installed=True)
    except (OSError, ValueError) as exc:
        raise Refusal(5, "Installed directory chain has an unsafe owner, group or mode.", exc)
    try:
        entries = scan_tree(copy.path)
    except (OSError, ValueError) as exc:
        raise Refusal(5, "Installed destination contains a symlink or special file.", exc)
    try:
        ops.check_installed_tree(copy.path, entries)
    except (OSError, ValueError) as exc:
        raise Refusal(5, "Installed entries have an unsafe owner, group or mode.", exc)
    difference = tree_difference(ops, source_entries, copy.path, entries)
    if difference:
        raise Refusal(5, f"Installed files differ from Dravux {PACKAGE_VERSION}: {difference}")
    problem = validator_problem(copy.path)
    if problem:
        raise Refusal(5, f"The installed copy does not run on its own: {problem}.")


def home_folder(ops):
    """The physical home folder, or None when it cannot be used."""
    try:
        return resolve_base(ops, None)
    except Refusal:
        return None


def shadow_copies(home):
    """Other places on this computer where a host might load an old Dravux from. Read only."""
    if home is None:
        return []
    paths = [os.path.join(home, *folder.split("/")) for folder in SHADOW_FOLDERS]
    return [path for path in paths if os.path.lexists(path)]


def warn_about_other_copies(ops, copies):
    home = home_folder(ops)
    for path in shadow_copies(home):
        print(f"WARNING: another Dravux copy can shadow or duplicate this one: {path}", file=sys.stderr)
    for copy in copies:
        personal = Copy(home, copy.folder, copy.platform, "personal").path if home else copy.path
        if copy.path != personal and os.path.lexists(personal):
            print(f"WARNING: a personal copy is also installed: {personal}", file=sys.stderr)


def detect_hosts(home):
    """(host, flag, reason) for each host with a positive signal that it is in use."""
    found = []
    for host, flag, commands, markers in HOST_SIGNALS:
        reasons = [f"`{command}` is on PATH" for command in commands if shutil.which(command)]
        if home is not None:
            reasons += [f"~/{marker} exists" for marker in markers if os.path.isfile(os.path.join(home, marker))]
        if reasons:
            found.append((host, flag, " and ".join(reasons)))
    return found


def print_hosts(hosts):
    for host, flag, reason in hosts:
        print(f"Detected {host} (--{flag}): {reason}")
    if not hosts:
        print("Detected no supported host. A leftover settings folder alone does not count.")


def doctor(ops, project_dir):
    """Read-only health report. Returns the exit code."""
    print(f"Dravux {PACKAGE_VERSION} doctor")
    print(f"OK: Python {sys.version.split()[0]} at {sys.executable}")
    source_entries = load_source()
    problem = self_test_problem(SOURCE)
    if problem:
        raise Refusal(3, f"The bundled self-test failed: {problem}.")
    print("OK: bundled self-test (valid fixture accepted, hostile fixture rejected)")
    home = home_folder(ops)
    print_hosts(detect_hosts(home))

    bases = [] if home is None else [(home, "personal")]
    if project_dir is not None:
        bases.append((resolve_base(ops, project_dir), "project"))
    unhealthy = found = 0
    for base, scope in bases:
        for folder, platform in ((".claude", "claude"), (".agents", "agents")):
            copy = Copy(base, folder, platform, scope)
            if not os.path.lexists(copy.path):
                continue
            found += 1
            try:
                verify(ops, copy, source_entries)
                print(f"OK: {scope} copy matches this version: {copy.path}")
            except Refusal as exc:
                unhealthy += 1
                print(f"PROBLEM: {copy.path}\n  {exc}")
                if exc.cause is not None:
                    print("  Cause: " + ascii(str(exc.cause)))
                print("  Fix the cause if one is named. Otherwise move the copy aside, then run setup again.")
    if not found:
        print("Installed copies: none found in the places checked. Run setup to install one.")
    for path in shadow_copies(home):
        print(f"WARNING: extra copy that a host may load instead: {path}")
    print("RESULT: " + (f"{unhealthy} installed copy or copies need attention" if unhealthy else "healthy"))
    return 5 if unhealthy else 0


# --- Command line ------------------------------------------------------------------------------------


def _choose(prompt, choices, default):
    """Ask until the answer is one of the numbered choices. q, end of input, or Ctrl-D stops."""
    while True:
        try:
            answer = input(f"{prompt} [{default}, q to stop]: ").strip().lower() or default
        except EOFError:
            answer = "q"
        if answer == "q":
            raise Refusal(2, "Stopped before installing anything.")
        if answer in choices:
            return choices[answer]
        print(f"Please type one of: {', '.join(choices)}")


def ask_for_platforms(ops):
    hosts = detect_hosts(home_folder(ops))
    print_hosts(hosts)
    folders = {PLATFORM_FOLDERS[flag] for _, flag, _ in hosts}
    print("Install for:\n  1. Claude Code (.claude/skills)\n"
          "  2. Codex, Antigravity, Grok, or Copilot (.agents/skills)\n  3. Both")
    default = "3" if len(folders) == 2 else "2" if folders == {".agents"} else "1"
    return _choose("Choose 1, 2, or 3", {"1": ["claude"], "2": ["agents"], "3": ["claude", "agents"]}, default)


def ask_for_project():
    """The project folder to install into, or None for a personal install."""
    print("Use it in:\n  1. One project folder\n  2. Every project (personal install)")
    if _choose("Choose 1 or 2", {"1": False, "2": True}, "1"):
        return None
    try:
        return input(f"Project folder [{os.getcwd()}]: ").strip() or os.getcwd()
    except EOFError:
        raise Refusal(2, "Stopped before installing anything.")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="dravux",
        allow_abbrev=False,
        description="Install the Dravux skill, verify an installed copy, or check this computer.",
        epilog="With no command, the flags run setup. Existing installs are never overwritten.",
    )
    parser.add_argument("command", nargs="?", choices=("setup", "verify", "doctor"), default="setup")
    for flag, folder in PLATFORM_FOLDERS.items():
        parser.add_argument(
            f"--{flag}", dest="platforms", action="append_const", const=flag, help=f"use {folder}/skills/{SKILL_NAME}"
        )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--personal", action="append_const", const=True, help="use the home folder, for every project")
    scope.add_argument("--project-dir", action="append", metavar="PATH", help="use one existing project folder")
    return parser


def parse_arguments(parser, argv):
    """Parse, then refuse anything that would otherwise be ignored without a word."""
    args = parser.parse_args(argv)
    if len(args.personal or args.project_dir or ()) > 1:
        parser.error("give --personal or --project-dir only once")
    if args.command == "doctor" and (args.platforms or args.personal):
        parser.error("doctor always checks every host and the home folder; it takes only --project-dir PATH")
    args.personal = bool(args.personal)
    args.project_dir = args.project_dir[0] if args.project_dir else None
    return args


def run(args, parser, ops):
    if args.command == "doctor":
        return doctor(ops, args.project_dir)
    platforms, project_dir = args.platforms, args.project_dir
    has_scope = args.personal or project_dir is not None
    if not (platforms and has_scope):
        if args.command == "verify" or not sys.stdin.isatty():
            parser.error("choose a host such as --claude or --codex, and either --personal or --project-dir PATH")
        platforms = platforms or ask_for_platforms(ops)
        project_dir = project_dir if has_scope else ask_for_project()
    source_entries = load_source()
    copies = plan_copies(ops, platforms, project_dir)
    if args.command == "verify":
        for copy in copies:
            print(copy.describe(), flush=True)
            verify(ops, copy, source_entries)
            print("VERIFIED: installed Dravux is byte-identical and both validators run standalone")
        warn_about_other_copies(ops, copies)
        return 0
    for copy in copies:  # Refuse the whole request before the first write if any part cannot succeed.
        _require_safe_parents(ops, copy)
        _require_free_destination(copy)
    for copy in copies:
        install(ops, copy, source_entries)
        print(f"INSTALLED: Dravux {PACKAGE_VERSION}\n{copy.describe()}", flush=True)
    warn_about_other_copies(ops, copies)
    print("Next: start a new local app session and confirm Dravux in the Skills UI or invoke it explicitly.")
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    parser = build_parser()
    args = parse_arguments(parser, argv)
    _handle_signals(_raise_interrupted)
    try:
        return run(args, parser, system_ops())
    except Refusal as exc:
        if exc.cause is not None:
            print("Installer safety check failed: " + ascii(str(exc.cause)), file=sys.stderr)
        print(f"{'FAIL' if args.command == 'verify' else 'ERROR'}: {exc}", file=sys.stderr)
        return exc.code
    except Interrupted as exc:
        print("Stopped by a signal; nothing else was installed.", file=sys.stderr)
        return 128 + exc.number


if __name__ == "__main__":
    sys.exit(main())
