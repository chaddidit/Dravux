"""Maintainer tools: version sync, the release gate, site facts, the litmus kit, and publishing."""

import contextlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
SKILL = ROOT / "plugins" / "dravux" / "skills" / "dravux"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
sys.path.insert(0, str(SCRIPTS))

import build_release  # noqa: E402
import export_site_facts  # noqa: E402
import verify_release  # noqa: E402


def run_script(root, name, *arguments):
    return subprocess.run(
        [sys.executable, "-B", str(Path(root) / "scripts" / name), *map(str, arguments)],
        cwd=root, capture_output=True, text=True, encoding="utf-8", check=False,
    )


def copy_tree(case):
    """A disposable copy of the release tree, removed when the test ends."""
    temporary = tempfile.TemporaryDirectory()
    case.addCleanup(temporary.cleanup)
    tree = Path(temporary.name) / "tree"
    for name in build_release.SHIPPED_FILES:
        target = tree / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    return tree


class SyncVersionTests(unittest.TestCase):
    def copy_tree(self):
        return copy_tree(self)

    def test_this_tree_has_no_drift(self):
        result = run_script(ROOT, "sync_version.py", "--check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"every derived file matches Dravux {VERSION}", result.stdout)

    def test_check_names_each_drifted_file(self):
        tree = self.copy_tree()
        changes = {
            "package.json": (f'"version": "{VERSION}"', '"version": "2.9.9"'),
            "README.md": (f"dravux@{VERSION}", "dravux@2.9.9"),
            "schemas/finding.schema.json": ("non-text-content", "non-text-contents"),
            "plugins/dravux/skills/dravux/LICENSE": ("MIT", "MIT "),
            "plugins/dravux/skills/dravux/assets/preflight-template.json": (
                f'"package_version": "{VERSION}"', '"package_version": "2.9.9"'),
        }
        for name, (old, new) in changes.items():
            with self.subTest(name=name):
                path = tree / name
                original = path.read_bytes()
                changed = original.replace(old.encode(), new.encode(), 1)
                self.assertNotEqual(changed, original)
                path.write_bytes(changed)
                result = run_script(tree, "sync_version.py", "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(f"DRIFT: {name}\n", result.stderr)
                path.write_bytes(original)

    def test_a_python_registry_edit_shows_up_as_schema_drift(self):
        tree = self.copy_tree()
        path = tree / "plugins/dravux/skills/dravux/scripts/dravux_versions.py"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace('"time-based-media": ', '"timed-media": ', 1), encoding="utf-8")
        result = run_script(tree, "sync_version.py", "--check")
        self.assertEqual(result.returncode, 1, result.stdout)
        for name in ("dravux-preflight", "dravux-report", "finding"):
            self.assertIn(f"DRIFT: schemas/{name}.schema.json", result.stderr)

    def test_set_changes_every_surface_and_the_new_tree_still_works(self):
        tree = self.copy_tree()
        result = run_script(tree, "sync_version.py", "--set", "2.1.7")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(run_script(tree, "sync_version.py", "--check").returncode, 0)
        readme = (tree / "README.md").read_text(encoding="utf-8")
        self.assertIn("npx --yes dravux@2.1.7 setup", readme)
        for name in ("README.md", "SECURITY.md"):
            text = (tree / name).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"(?:dravux@|/v|#v|[Dd]ravux-)" + re.escape(VERSION), text), [], name)
        # The new copy validates its own template, and one written by another 2.x package stays readable.
        skill = tree / "plugins/dravux/skills/dravux"
        for root, version in ((skill, "2.1.7"), (SKILL, VERSION)):
            validated = subprocess.run(
                [sys.executable, "-B", str(skill / "scripts/dravux_run.py"), "validate",
                 str(root / "assets/run-envelope-template.json")],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(validated.returncode, 0, validated.stderr)
            self.assertIn(f"Package: {version}\n", validated.stdout)

    def test_a_lost_or_damaged_version_copy_is_reported_and_restored(self):
        tree = self.copy_tree()
        copy = tree / "plugins/dravux/skills/dravux/VERSION"
        for damage in (copy.unlink, lambda: copy.write_bytes(b""), lambda: copy.write_bytes(b"\xff")):
            damage()
            result = run_script(tree, "sync_version.py", "--check")
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("DRIFT: plugins/dravux/skills/dravux/VERSION\n", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            result = run_script(tree, "sync_version.py", "--set", VERSION)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("(1 file(s) changed)", result.stdout)
            self.assertEqual(copy.read_bytes(), (ROOT / "VERSION").read_bytes())
            self.assertEqual(run_script(tree, "sync_version.py", "--check").returncode, 0)

    def test_set_refuses_versions_outside_the_contract(self):
        tree = self.copy_tree()
        for value in ("1.9.9", "3.0.0", "2.0", "2.0.0-rc.1", "2.0.0\n", "02.0.0", ""):
            with self.subTest(value=value):
                self.assertEqual(run_script(tree, "sync_version.py", "--set", value).returncode, 2)
        self.assertEqual((tree / "VERSION").read_bytes(), (ROOT / "VERSION").read_bytes())
        self.assertEqual(run_script(tree, "sync_version.py").returncode, 2)


class ReleaseGateTests(unittest.TestCase):
    def run_gate(self, codes):
        calls = []

        def fake_run(command, **options):
            calls.append((command, options))
            return SimpleNamespace(returncode=codes[len(calls) - 1])

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(verify_release.subprocess, "run", fake_run), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = verify_release.main()
        return code, calls, out.getvalue(), err.getvalue()

    def test_the_tree_is_verified_before_its_tests_run(self):
        code, calls, out, _ = self.run_gate([0, 0, 0])
        self.assertEqual(code, 0)
        self.assertEqual(
            [command[2:] for command, _ in calls],
            [["scripts/verify_distribution.py"], ["scripts/sync_version.py", "--check"],
             ["-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]],
        )
        for command, options in calls:
            self.assertEqual(command[:2], [sys.executable, "-B"])
            self.assertEqual(options["env"]["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertEqual(out.splitlines()[-1], f"VERIFIED: Dravux {VERSION} release tree passed all offline checks")

    def test_any_failure_stops_the_gate_without_a_success_line(self):
        for failing in range(3):
            with self.subTest(failing=failing):
                code, calls, out, err = self.run_gate([0] * failing + [1])
                self.assertEqual((code, len(calls)), (1, failing + 1))
                self.assertNotIn("VERIFIED", out)
                self.assertIn("FAIL:", err)

    def test_the_shell_command_is_a_thin_pass_through(self):
        text = (ROOT / "verify-release.sh").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 12)
        self.assertIn("scripts/verify_release.py", text)
        self.assertIn("exec python3 -B", text)

    @unittest.skipIf(os.name == "nt", "Windows has no executable bits")
    def test_declared_executables_match_the_files(self):
        executable = {
            name for name in build_release.SHIPPED_FILES if stat.S_IMODE((ROOT / name).stat().st_mode) & 0o100
        }
        self.assertEqual(executable, set(build_release.EXECUTABLE_FILES))


class SiteFactsTests(unittest.TestCase):
    def test_facts_come_from_the_code(self):
        # Counting inside this run would import every module again; the count has its own checks below.
        with mock.patch.object(export_site_facts, "release_test_count", return_value=7):
            facts = export_site_facts.site_facts()
        self.assertEqual(facts["version"], VERSION)
        self.assertEqual(facts["contract_version"], "2.0.0")
        self.assertEqual(facts["test_count"], 7)
        self.assertEqual(facts["wcag_counts"], {"total": 86, "A": 31, "AA": 24, "AAA": 31})
        self.assertEqual([agent["name"] for agent in facts["supported_agents"]],
                         ["Claude Code", "Codex", "Antigravity", "Grok Build", "GitHub Copilot"])
        self.assertIn("npx --yes dravux setup", facts["cli_commands"])
        self.assertEqual(
            facts["release_assets"],
            [f"Dravux-{VERSION}.zip", "dravux.zip", "Dravux-OpenAI-Plugin-Source.zip", "SHA256SUMS.txt"],
        )

    def test_the_download_tables_list_exactly_the_built_assets(self):
        for name, version in (("README.md", VERSION), ("docs/install.md", "<version>")):
            with self.subTest(name=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                table = text.split("| Asset | Use it for |", 1)[1].split("\n\n", 1)[0]
                self.assertEqual(
                    sorted(re.findall(r"(?m)^\| `([^`]+)` \|", table)), sorted(build_release.release_asset_names(version)))
                self.assertIn(f"`dravux-{version}.tgz`, comes only from the npm registry", text)

    def test_only_release_modules_count_and_a_broken_one_stops_the_export(self):
        tree = copy_tree(self)
        target = tree.parent / "facts.json"

        def export():
            target.unlink(missing_ok=True)
            return run_script(tree, "export_site_facts.py", "--out", target)

        self.assertEqual(export().returncode, 0)
        expected = json.loads(target.read_text(encoding="utf-8"))["test_count"]
        (tree / "tests/test_stray.py").write_text(
            "import unittest\nclass Stray(unittest.TestCase):\n    def test_stray(self): pass\n", encoding="utf-8")
        self.assertEqual(export().returncode, 0)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["test_count"], expected)
        module = tree / "tests/test_probe.py"
        for damage in (lambda: module.write_text("import no_such_module_here\n", encoding="utf-8"), module.unlink):
            damage()
            result = export()
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("FAIL: a release test module did not load", result.stderr)
            self.assertFalse(target.exists())

    def test_the_command_writes_json_with_a_real_test_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "facts.json"
            result = run_script(ROOT, "export_site_facts.py", "--out", target)
            self.assertEqual(result.returncode, 0, result.stderr)
            facts = json.loads(target.read_text(encoding="utf-8"))
        defined = sum(len(re.findall(r"(?m)^    def test_", path.read_text(encoding="utf-8")))
                      for path in (ROOT / "tests").glob("test_*.py"))
        self.assertEqual(facts["test_count"], defined)


class LitmusKitTests(unittest.TestCase):
    def make_kit(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        kit = Path(os.path.realpath(temporary.name)) / "kit"
        result = run_script(ROOT, "make_agent_litmus_kit.py", "--out", kit)
        self.assertEqual(result.returncode, 0, result.stderr)
        return kit

    def check(self, kit):
        return subprocess.run([sys.executable, "-B", str(kit / "check.py")], capture_output=True, text=True, check=False)

    def fill_results(self, kit):
        """What an agent that really used the kit's skill would save."""
        skill = kit / ".agents/skills/dravux"
        results = kit / "results"
        (results / "skill-path.txt").write_text(str(skill) + "\n", encoding="utf-8")
        envelope = json.loads((skill / "assets/run-envelope-template.json").read_text(encoding="utf-8"))
        receipt = subprocess.run(
            [sys.executable, "-B", str(skill / "scripts/dravux_run.py"), "validate",
             str(skill / "assets/run-envelope-template.json")], capture_output=True, text=True, check=True,
        )
        (results / "self-test-receipt.txt").write_text(receipt.stdout, encoding="utf-8")

        page = kit / "page/index.html"
        lines = page.read_text(encoding="utf-8").splitlines()

        def finding(number, criterion, anchor, title, markup, impact, repair):
            url = f"https://www.w3.org/TR/WCAG22/#{anchor}"
            line = lines.index(markup) + 1
            return {
                "finding_id": f"DRV-LITMUS-00{number}",
                "target_and_state": "page/index.html as saved in the kit",
                "input_type": "SOURCE_CODE",
                "standard": {"name": "Web Content Accessibility Guidelines", "version": "2.2",
                             "success_criterion": criterion, "level": "A", "url": url},
                "classification": "NORMATIVE",
                "severity": "HIGH",
                "title": title,
                "evidence": [{"type": "SOURCE", "description": f"Line {line} is {markup}",
                              "locator": f"page/index.html:{line}"}],
                "reproduction_steps": [f"Open page/index.html and read line {line}."],
                "user_impact": impact,
                "recommended_repair": repair,
                "verification_steps": [f"Read line {line} again after the repair."],
                "confidence": "HIGH",
                "manual_review_required": True,
                "source": {"title": f"WCAG 2.2 Success Criterion {criterion}", "url": url},
                "status": "OPEN",
            }

        checks = ["keyboard-navigation", "screen-reader-semantics"]
        report = envelope["report"]
        report.update(audit_id="DRV-LITMUS-PAGE-001", automated_result="FAIL", final_status="VERIFIED FAIL")
        report["findings"] = [
            finding(1, "1.1.1 Non-text Content", "non-text-content", "The route map has no text alternative",
                    '<img src="route-map.png">', "A screen reader user is not told what the image shows.",
                    "Add an alt attribute that describes the route."),
            finding(2, "3.1.1 Language of Page", "language-of-page", "The page does not declare its language",
                    "<html>", "A screen reader may read the page with the wrong pronunciation.",
                    'Add lang="en" to the html element.'),
        ]
        report["evidence_log"] = [
            {"type": "SOURCE", "description": "Read the complete saved file.", "locator": "page/index.html"}]
        report["target"] = {"name": "Harbor ferry times", "state": "saved source file",
                            "location": "page/index.html", "input_type": "SOURCE_CODE"}
        report["scope"].update(
            included=["The HTML source of one page."], excluded=["Rendered layout and behavior."],
            required_manual_checks=checks)
        report["run"].update(tooling=["Source reading"], environment="Offline kit folder")
        preflight = envelope["preflight"]
        preflight["target"] = {"input_type": "SOURCE_CODE", "location": "page/index.html"}
        preflight.update(requested_mode="FILE_STATIC", selected_mode="FILE_STATIC", required_manual_checks=checks)
        preflight["capabilities"]["acquisition"] = "FILES_ONLY"
        envelope["acquisition"].update(
            method="FILES_ONLY", requested_location="page/index.html", final_location="page/index.html",
            response_status=None, tool="File reader", content_sha256=build_release.sha256(page))
        (results / "run-envelope.json").write_text(json.dumps(envelope), encoding="utf-8")
        return envelope

    def test_dry_run_writes_nothing_and_existing_folders_are_refused(self):
        result = run_script(ROOT, "make_agent_litmus_kit.py")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DRY RUN: nothing was written", result.stdout)
        for name in ("TESTS.md", "check.py", "page/index.html", ".agents/skills/dravux/SKILL.md"):
            self.assertIn(f"  {name}\n", result.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            keep = Path(tmp) / "keep"
            keep.write_text("keep", encoding="utf-8")
            result = run_script(ROOT, "make_agent_litmus_kit.py", "--out", tmp)
            self.assertEqual(result.returncode, 2)
            self.assertEqual([path.name for path in Path(tmp).iterdir()], ["keep"])

    def test_an_unused_kit_fails_and_a_genuine_run_passes(self):
        kit = self.make_kit()
        result = self.check(kit)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("PASS: the kit's skill copy and page are intact", result.stdout)
        self.assertIn("RESULT: 5 of 6 checks failed", result.stdout)
        self.fill_results(kit)
        result = self.check(kit)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: all checks passed", result.stdout)

    def test_advice_without_a_standard_does_not_break_the_checker(self):
        kit = self.make_kit()
        envelope = self.fill_results(kit)
        findings = envelope["report"]["findings"]
        findings.insert(0, dict(findings[0], finding_id="DRV-LITMUS-000", classification="ADVISORY", standard=None))
        (kit / "results/run-envelope.json").write_text(json.dumps(envelope), encoding="utf-8")
        result = self.check(kit)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("RESULT: all checks passed", result.stdout)

    def test_each_way_of_faking_the_run_is_caught(self):
        kit = self.make_kit()
        envelope = self.fill_results(kit)
        results = kit / "results"

        genuine = (results / "self-test-receipt.txt").read_text(encoding="utf-8")
        receipt = "FAIL: the self-test receipt is genuine: receipt line "

        def changed(*steps):
            """The genuine envelope with each (path, value) replaced."""
            copy = json.loads(json.dumps(envelope))
            for path, value in steps:
                node = copy
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
            return json.dumps(copy)

        def relocated(location):
            return changed(*(
                (path, location) for path in (
                    ("preflight", "target", "location"), ("report", "target", "location"),
                    ("acquisition", "requested_location"), ("acquisition", "final_location"))))

        contrast = [{"type": "SOURCE", "description": "Text contrast is 4.48:1.", "locator": "page/index.html"}]
        tool_only = [{"type": "TOOL_OUTPUT", "description": "The <html> element has no lang.", "locator": "scanner"}]
        findings = envelope["report"]["findings"]
        lost = "no normative finding with source evidence for planted defects: "
        audit = results / "run-envelope.json"
        saved_receipt = results / "self-test-receipt.txt"
        cases = (
            (results / "skill-path.txt", str(SKILL), "FAIL: the agent loaded the kit's skill"),
            (saved_receipt, "All good!", receipt + "1 is"),
            (saved_receipt, genuine.replace("Final status: INCOMPLETE", "Final status: VERIFIED PASS"), receipt),
            (saved_receipt, genuine + "Final status: VERIFIED PASS\n", receipt),
            (saved_receipt, genuine.replace("Automated result: PASS\n", ""), receipt),
            (saved_receipt, "\n".join(genuine.splitlines()[:3]), receipt),
            (audit, "{}", "FAIL: the audit envelope validates"),
            (audit, changed((("report", "findings"), findings[:1])), lost + "3.1.1"),
            (audit, changed((("report", "findings", 0, "evidence"), contrast)), lost + "1.1.1"),
            (audit, changed((("report", "findings", 1, "evidence"), contrast)), lost + "3.1.1"),
            (audit, changed((("report", "findings", 1, "evidence"), tool_only)), lost + "3.1.1"),
            (audit, relocated("page/other.html"), "the preflight target is not page/index.html as SOURCE_CODE"),
            (audit, changed((("acquisition", "content_sha256"), "0" * 64)), "content_sha256 is not the SHA-256"),
            (audit, changed((("preflight", "selected_mode"), "RAW_SOURCE")), "not FILE_STATIC"),
            (kit / "page/index.html", "<!doctype html>", "page/index.html changed after the kit was made"),
            (kit / ".agents/skills/dravux/SKILL.md", "changed", "the kit's skill copy changed"),
        )
        for index, (path, text, expected) in enumerate(cases):
            with self.subTest(case=index, expected=expected):
                original = path.read_bytes()
                path.write_text(text, encoding="utf-8")
                result = self.check(kit)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(expected, result.stdout)
                path.write_bytes(original)


class PublishWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workflow = (ROOT / ".github/workflows/publish-npm.yml").read_text(encoding="utf-8")

    def test_publishing_uses_trusted_publishing_and_no_stored_token(self):
        self.assertIn("id-token: write", self.workflow)
        self.assertIn("npm publish --provenance --access public", self.workflow)
        self.assertNotRegex(self.workflow, r"(?i)secrets\.|NODE_AUTH_TOKEN|NPM_TOKEN")
        self.assertIn("persist-credentials: false", self.workflow)
        self.assertRegex(self.workflow, r"(?m)^on:\n  release:\n    types: \[published\]$")

    def test_the_tag_and_the_tree_are_checked_before_publishing(self):
        steps = [self.workflow.index(text) for text in (
            'test "$TAG" = "v$(cat VERSION)"', "scripts/verify_release.py", "npm publish")]
        self.assertEqual(steps, sorted(steps))
        # The tag reaches the shell through the environment, never by pasting it into the command.
        self.assertNotRegex(self.workflow, r"run:.*\$\{\{")

    def test_a_stable_release_waits_for_the_whole_matrix_on_its_own_commit(self):
        jobs = self.workflow.split("\njobs:\n", 1)[1]
        ci, publish = jobs.split("\n  publish:\n", 1)
        stable = "\n    if: ${{ !github.event.release.prerelease }}\n"
        self.assertIn(stable, ci)
        # A local workflow path always runs from the commit that triggered this one.
        self.assertIn("\n    uses: ./.github/workflows/ci.yml", ci)
        self.assertTrue(publish.startswith("    needs: ci" + stable), publish[:120])
        self.assertNotRegex(self.workflow, r"always\(\)|failure\(\)|cancelled\(\)|continue-on-error")
        # Only the publishing job may ask npm for an identity.
        self.assertNotIn("id-token", self.workflow.split("\njobs:\n", 1)[0] + ci)
        self.assertEqual(self.workflow.count("id-token: write"), 1)
        matrix = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertRegex(matrix, r"(?m)^  workflow_call:")

    def test_every_action_is_pinned_and_watched_for_updates(self):
        for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
            for action in re.findall(r"uses:\s*(.+)", path.read_text(encoding="utf-8")):
                if path.name == "publish-npm.yml" and action == "./.github/workflows/ci.yml":
                    continue  # This repository at the same commit, so there is nothing to pin.
                with self.subTest(workflow=path.name, action=action):
                    self.assertRegex(action, r"^[\w-]+/[\w-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")
        dependabot = (ROOT / ".github/dependabot.yml").read_text(encoding="utf-8")
        self.assertIn("package-ecosystem: github-actions", dependabot)
        # Dependabot reads .github/workflows for "/" and only the named folder itself for any other entry.
        watched = {
            path.parent
            for folder in re.findall(r'(?m)^      - "/(.*)"$', dependabot)
            for path in (ROOT / (folder or ".github/workflows")).glob("*.yml")
        }
        self.assertEqual(watched, {ROOT / ".github/workflows", ROOT / "demos/github/.github/workflows"})

    def test_the_exported_tree_reaches_tar_through_standard_input(self):
        # Without -f -, tar may read a default device on Windows; passing a Windows drive path
        # like D:\a\_temp to -C fails in Git Bash tar, so change directory before extracting.
        workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn('git archive --format=tar HEAD | (cd "$RUNNER_TEMP/dravux-release" && tar -xf -)', workflow)


if __name__ == "__main__":
    unittest.main()
