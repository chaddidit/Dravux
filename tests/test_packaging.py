"""What each package contains: the npm tarball, the two upload ZIPs, and the release metadata."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins" / "dravux" / "skills" / "dravux"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
LEGAL_FILES = ("LICENSE", "THIRD_PARTY_NOTICES.md")
NPM = shutil.which("npm")
sys.path.insert(0, str(ROOT / "scripts"))

import build_release  # noqa: E402
import verify_distribution  # noqa: E402


def skill_files():
    return {path.relative_to(ROOT).as_posix() for path in SKILL.rglob("*") if path.is_file()}


class PackagingTests(unittest.TestCase):
    def test_skill_legal_files_are_byte_identical_to_root(self):
        for name in LEGAL_FILES:
            with self.subTest(name=name):
                self.assertEqual((SKILL / name).read_bytes(), (ROOT / name).read_bytes())

    def test_inventory_is_sorted_unique_and_shared_with_the_verifier(self):
        shipped = build_release.SHIPPED_FILES
        self.assertEqual(list(shipped), sorted(set(shipped)))
        self.assertEqual(verify_distribution.SHIPPED_FILES, shipped)
        self.assertEqual({name for name in shipped if name.startswith("plugins/dravux/skills/dravux/")}, skill_files())
        self.assertEqual(
            {name for name in shipped if name.startswith("tests/")},
            {path.relative_to(ROOT).as_posix() for path in (ROOT / "tests").glob("test_*.py")},
        )

    def test_retired_files_are_neither_present_nor_declared(self):
        for name in (
            "install.sh", "verify-install.sh", "scripts/install_safety.py", "scripts/run_tests.py",
            "plugins/dravux/skills/dravux/references/surface-modes.md",
            "plugins/dravux/skills/dravux/references/github-evidence.md",
            "adapters/claude", "adapters/codex", "adapters/chatgpt",
            "docs/tracked-work.md", "docs/quickstart.md", "docs/manual-verification-checklist.md",
            "config/local-paths.example.json",
        ):
            with self.subTest(name=name):
                self.assertFalse((ROOT / name).exists())
                self.assertFalse([item for item in build_release.SHIPPED_FILES if item.startswith(name)])

    def test_upload_archives_include_the_whole_skill_and_its_legal_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            claude, openai = Path(tmp, "dravux.zip"), Path(tmp, "Dravux-OpenAI-Plugin-Source.zip")
            build_release.build_zip(claude, "dravux", build_release.subtree_files(SKILL), SKILL)
            build_release.build_openai_source(openai)
            plugin = "Dravux-OpenAI-Plugin-Source/plugins/dravux/"
            for path, skill_root, legal_roots in (
                (claude, "dravux/", ("dravux/",)),
                (openai, plugin + "skills/dravux/", (plugin, plugin + "skills/dravux/")),
            ):
                with zipfile.ZipFile(path) as archive, self.subTest(archive=path.name):
                    members = {name for name in archive.namelist() if name.startswith(skill_root) and not name.endswith("/")}
                    expected = {skill_root + item.relative_to(SKILL).as_posix() for item in SKILL.rglob("*") if item.is_file()}
                    self.assertEqual(members, expected)
                    for legal_root in legal_roots:
                        for name in LEGAL_FILES:
                            self.assertEqual(archive.read(legal_root + name), (ROOT / name).read_bytes())

    @unittest.skipUnless(NPM, "npm is required for the offline package inventory")
    def test_npm_package_holds_exactly_the_allow_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            packed = subprocess.run(
                [NPM, "pack", "--dry-run", "--json", "--ignore-scripts", "--offline", "--cache", tmp],
                cwd=ROOT, env=dict(os.environ, DISABLE_TELEMETRY="1", DO_NOT_TRACK="1", npm_config_update_notifier="false"),
                capture_output=True, text=True, check=False,
            )
        self.assertEqual(packed.returncode, 0, packed.stdout + packed.stderr)
        payload = json.loads(packed.stdout)
        package = payload[0] if isinstance(payload, list) else next(iter(payload.values()))
        actual = {item["path"] for item in package["files"]}
        expected = skill_files() | {
            "package.json", "README.md", "LICENSE", "SECURITY.md", "THIRD_PARTY_NOTICES.md", "VERSION", "bin/dravux.js",
            "plugins/dravux/THIRD_PARTY_NOTICES.md", "scripts/dravux_installer.py",
        }
        self.assertEqual(actual, expected)
        self.assertEqual(package["entryCount"], len(expected))
        self.assertEqual((package["name"], package["version"]), ("dravux", VERSION))

    def test_the_npm_file_set_installs_and_verifies_by_itself(self):
        manifest = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="dravux package ") as tmp:
            base = Path(os.path.realpath(tmp))
            package, home, project = base / "package", base / "home", base / "project"
            for path in (package, home, project):
                path.mkdir()
            for entry in manifest["files"] + ["package.json"]:
                source, target = ROOT / entry, package / entry
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, target) if source.is_dir() else shutil.copy2(source, target)
            for command in ("setup", "verify", "doctor"):
                hosts = [] if command == "doctor" else ["--claude", "--codex"]
                result = subprocess.run(
                    [sys.executable, "-B", str(package / "scripts" / "dravux_installer.py"), command, *hosts,
                     "--project-dir", str(project)],
                    cwd=home, env=dict(os.environ, HOME=str(home), USERPROFILE=str(home)), stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for folder in (".claude", ".agents"):
                for name in LEGAL_FILES:
                    self.assertEqual((project / folder / "skills" / "dravux" / name).read_bytes(), (ROOT / name).read_bytes())


class ReleaseMetadataTests(unittest.TestCase):
    def test_every_manifest_names_this_version(self):
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["version"], VERSION)
        self.assertEqual(package["repository"], {"type": "git", "url": "git+https://github.com/chaddidit/Dravux.git"})
        self.assertIn("SECURITY.md", package["files"])
        for name in (".claude-plugin/marketplace.json", "plugins/dravux/.claude-plugin/plugin.json",
                     "plugins/dravux/.codex-plugin/plugin.json"):
            manifest = json.loads((ROOT / name).read_text(encoding="utf-8"))
            versions = [manifest["metadata"]["version"], manifest["plugins"][0]["version"]] if "plugins" in manifest \
                else [manifest["version"]]
            self.assertEqual(set(versions), {VERSION}, name)
        self.assertEqual((SKILL / "VERSION").read_bytes(), (ROOT / "VERSION").read_bytes())

    def test_changelog_describes_this_version_and_keeps_history(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertRegex(changelog, rf"(?m)^## {VERSION.replace('.', '[.]')} — \d{{4}}-\d{{2}}-\d{{2}}$")
        release = changelog.split("## 2.0.0 — 2026-12-29\n", 1)[1].split("## 1.0.4", 1)[0]
        for heading in ("### Breaking changes", "### Accessibility coverage", "### Installer"):
            self.assertIn(heading, release)
        for heading in ("## 1.0.4 — 2026-11-04\n", "## 1.0.3 — 2026-11-02\n"):
            self.assertIn(heading, changelog)


if __name__ == "__main__":
    unittest.main()
