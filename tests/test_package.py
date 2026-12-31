import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins" / "dravux" / "skills" / "dravux"
SCRIPTS = ROOT / "scripts"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
sys.path.insert(0, str(SKILL / "scripts"))

from dravux_contract import INPUT_TYPES, validate_report  # noqa: E402
from dravux_versions import (  # noqa: E402
    PREFLIGHT_VERSION,
    REPORT_CONTRACT_VERSION,
    ROUNDTABLE_REVIEW_VERSION,
    RUN_CONTRACT_VERSION,
)


class PackageTests(unittest.TestCase):
    def test_every_json_file_parses(self):
        for path in ROOT.rglob("*.json"):
            if ".git" in path.relative_to(ROOT).parts or "dist-release" in path.relative_to(ROOT).parts:
                continue
            with self.subTest(path=path.relative_to(ROOT)):
                json.loads(path.read_text(encoding="utf-8"))

    def test_generated_demo_reports_use_current_contract(self):
        script = ROOT / "scripts" / "audit_demo_html.py"
        cases = (("broken", "broken-report.json"), ("repaired", "repaired-report.json"))
        with tempfile.TemporaryDirectory() as tmp:
            for state, name in cases:
                path = Path(tmp) / name
                proc = subprocess.run(
                    [sys.executable, str(script), str(ROOT / "demos" / "github" / state / "index.html"), "--state", state, "--output", str(path)],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                with self.subTest(state=state):
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    report = json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual(validate_report(report), [])
                    self.assertNotIn("$schema", report, "external generated reports must not contain a dangling schema path")

    def test_package_contains_no_legacy_product_identity(self):
        forbidden = ("gate" + "breaker", "GB" + "-")
        for path in ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.relative_to(ROOT).parts or "dist-release" in path.relative_to(ROOT).parts or "__pycache__" in path.parts or path.suffix.lower() in {".pyc", ".png", ".jpg", ".jpeg", ".webp", ".zip", ".tgz"}:
                continue
            relative = str(path.relative_to(ROOT))
            text = path.read_text(encoding="utf-8", errors="ignore")
            for marker in forbidden:
                self.assertNotIn(marker.lower(), relative.lower(), f"legacy identity in path: {relative}")
                self.assertNotIn(marker.lower(), text.lower(), f"legacy identity in {relative}")

    def test_schema_contract_fields(self):
        finding = json.loads((ROOT / "schemas" / "finding.schema.json").read_text(encoding="utf-8"))
        report = json.loads((ROOT / "schemas" / "dravux-report.schema.json").read_text(encoding="utf-8"))
        expected_finding = {
            "finding_id",
            "target_and_state",
            "input_type",
            "standard",
            "classification",
            "severity",
            "title",
            "evidence",
            "reproduction_steps",
            "user_impact",
            "recommended_repair",
            "verification_steps",
            "confidence",
            "manual_review_required",
            "source",
            "status",
        }
        self.assertEqual(set(finding["required"]), expected_finding)
        self.assertIn("automated_result", report["required"])
        self.assertIn("final_status", report["required"])
        self.assertEqual(report["properties"]["contract_version"]["const"], "2.0.0")
        self.assertEqual(report["properties"]["automated_result"]["enum"], ["PASS", "FAIL", "ERROR"])
        self.assertEqual(
            report["properties"]["final_status"]["enum"],
            ["VERIFIED PASS", "VERIFIED FAIL", "INCOMPLETE", "NOT APPLICABLE"],
        )

    def test_package_version_and_contract_versions_are_explicit(self):
        self.assertRegex(VERSION, r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
        preflight = json.loads((ROOT / "schemas" / "dravux-preflight.schema.json").read_text(encoding="utf-8"))
        run = json.loads((ROOT / "schemas" / "dravux-run.schema.json").read_text(encoding="utf-8"))
        for constant in (REPORT_CONTRACT_VERSION, PREFLIGHT_VERSION, RUN_CONTRACT_VERSION, ROUNDTABLE_REVIEW_VERSION):
            self.assertEqual(constant, "2.0.0")
        self.assertEqual(preflight["properties"]["preflight_version"]["const"], PREFLIGHT_VERSION)
        self.assertEqual(run["properties"]["run_contract_version"]["const"], RUN_CONTRACT_VERSION)
        # The package version is a 2.x pattern, so a patch release needs no schema edit.
        for name, schema, node in (
            ("preflight", preflight, preflight["properties"]["package_version"]),
            ("run", run, run["properties"]["package_version"]),
        ):
            pattern = schema["$defs"]["packageVersion"]["pattern"] if "$ref" in node else node["pattern"]
            with self.subTest(schema=name):
                for accepted in (VERSION, "2.0.1", "2.13.0"):
                    self.assertRegex(accepted, pattern)
                for refused in ("1.0.4", "3.0.0", "2.0", "2.0.0\n", "02.0.0"):
                    self.assertIsNone(re.search(pattern.replace("$", r"\Z"), refused), refused)
        # Tooling names carry no version, so a recorded demo can never claim a release that did not make it.
        for name in ("broken-report.json", "repaired-report.json"):
            demo = json.loads((ROOT / "demos" / "github" / "expected" / name).read_text(encoding="utf-8"))
            self.assertIn("Dravux demo HTML audit", demo["run"]["tooling"], name)
        for item in json.loads((ROOT / "fixtures" / "manifest.json").read_text(encoding="utf-8"))["fixtures"]:
            report = json.loads((ROOT / "fixtures" / item["path"]).read_text(encoding="utf-8"))
            for tool in report.get("run", {}).get("tooling", []):
                self.assertNotRegex(tool, r"\bDravux\b.*\b\d+\.\d+\.\d+\b", f"{item['path']} pins a tooling version")
            if item["path"] == "hostile/invalid-semver.invalid.json":
                continue
            if "contract_version" in report:
                expected = {
                    "hostile/legacy-0.2.0.invalid.json": "0.2.0",
                    "hostile/unsupported-contract-version.invalid.json": "99.0.0",
                }.get(item["path"], REPORT_CONTRACT_VERSION)
                self.assertEqual(report["contract_version"], expected, item["path"])

    def test_beginner_entry_point_names_all_four_routes_before_architecture(self):
        start = (ROOT / "START_HERE.md").read_text(encoding="utf-8")
        self.assertIn("VERIFIED: Dravux", start)
        for route in (
            "Claude Chat or Cowork (upload after verification)",
            "Codex or ChatGPT desktop app",
            "Claude Code or Codex command line",
            "Maintainer or developer",
        ):
            self.assertIn(route, start, route)
        for promise in ("What to open", "What success looks like", "Where reports go"):
            self.assertIn(promise, start, promise)
        self.assertIn("dravux-audits", start)
        self.assertIn("It does not give Claude a web", start)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(readme.splitlines()), 150)
        self.assertLess(readme.index("## Install"), readme.index("## Docs map"))
        self.assertLess(readme.index("npx --yes dravux@"), readme.index("npx --yes github:"))
        for name in ("docs/install.md", "docs/troubleshooting.md", "docs/cli-reference.md",
                     "docs/capabilities.md", "START_HERE.md"):
            self.assertIn(name, readme)
        install = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")
        for section in ("## Requirements", "## Installation options", "## Confirm discovery",
                        "## End-to-end acceptance test", "## Update or remove",
                        "## Reference and architecture", "### Package map",
                        "### Contracts and schemas", "### For contributors"):
            self.assertIn(section, install)
        self.assertLess(install.index("## Choose your path"), install.index("# Installation and reference"))
        self.assertLess(install.index("## Choose your path"), install.index("## Requirements"))
        self.assertLess(install.index("## The 60-second self-test"), install.index("## Reference and architecture"))
        for command in ('cp -R fixtures "$DRAVUX_TEST_PROJECT/fixtures"',
                        "/dravux:dravux", "$dravux:dravux",
                        "claude plugin uninstall dravux@dravux", "codex plugin remove dravux@dravux"):
            self.assertIn(command, install)
        self.assertIn(f"npx --yes dravux@{VERSION}", readme)
        self.assertIn("86 WCAG 2.2 success criteria", readme)
        self.assertIn("engineering ZIP", readme)

        # npm includes only these explicit paths, directories, and automatic metadata files.
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        bundled = package["files"] + ["README.md", "LICENSE", "package.json"]
        prefix = f"https://github.com/chaddidit/Dravux/blob/v{VERSION}/"
        tree_prefix = f"https://github.com/chaddidit/Dravux/tree/v{VERSION}/"
        for name in ("README.md", "SECURITY.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)]+)\)", text):
                with self.subTest(source=name, link=target):
                    if target.startswith((prefix, tree_prefix)):
                        relative = target.split(f"/v{VERSION}/", 1)[1].split("#", 1)[0]
                        self.assertTrue((ROOT / relative).exists(), target)
                    elif not target.startswith(("https://", "http://", "#")):
                        relative = target.split("#", 1)[0]
                        self.assertTrue(any(relative == item or
                                            (item.endswith("/") and relative.startswith(item))
                                            for item in bundled), target)
                        self.assertTrue((ROOT / relative).exists(), target)
                    elif "github.com/chaddidit/Dravux/blob/" in target or "github.com/chaddidit/Dravux/tree/" in target:
                        self.fail(f"unversioned npm documentation link: {target}")

    def test_troubleshooting_is_symptom_led_and_explains_the_correct_stop(self):
        readme = (ROOT / "docs" / "troubleshooting.md").read_text(encoding="utf-8")
        for symptom in (
            "### Claude stopped before the audit and said `LIMITATION_ACK_REQUIRED`",
            "### I only got source text, not the real page",
            "### Where did my report go?",
            "### The ZIP will not install",
            "### I need evidence from GitHub",
        ):
            self.assertIn(symptom, readme, symptom)
        self.assertIn("**This is Dravux working correctly.** It is not an error", readme)
        self.assertIn("Your next action:", readme)
        self.assertIn("scripts/dravux_run.py output-dir", readme)
        self.assertIn("dravux-audits", readme)
        self.assertIn("single folder named `dravux` containing `SKILL.md`", readme)
        self.assertIn("Installing Dravux never grants network access", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn("staff", readme)
        self.assertIn("chmod g-w <path>", readme)
        self.assertIn("getgrgid().gr_mem", readme)
        self.assertIn("ENOSYS", readme)
        self.assertIn("U+202A", readme)

    def test_installer_projection_guides_are_tracked_sources(self):
        guides = {
            "INSTALLERS/README.md": ("Claude-Chat-Cowork/", "Codex-ChatGPT/"),
            "INSTALLERS/Claude-Chat-Cowork/README.md": ("dravux.zip", "Customize > Skills"),
            "INSTALLERS/Codex-ChatGPT/README.md": ("Dravux-OpenAI-Plugin-Source.zip", "$dravux"),
        }
        for name, expected in guides.items():
            path = ROOT / name
            with self.subTest(guide=name):
                self.assertTrue(path.is_file())
                text = path.read_text(encoding="utf-8")
                for token in expected:
                    self.assertIn(token, text)
                self.assertIn("does not", text.lower(), "each installer guide must state its limits")
        # In a source checkout there are no archives here at all; in an extracted release the only
        # archives present are the two injected at build time.
        allowed = {
            "INSTALLERS/Claude-Chat-Cowork/dravux.zip",
            "INSTALLERS/Codex-ChatGPT/Dravux-OpenAI-Plugin-Source.zip",
        }
        present = {
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / "INSTALLERS").rglob("*")
            if path.suffix == ".zip"
        }
        self.assertTrue(present <= allowed, f"unexpected archive under INSTALLERS/: {present - allowed}")

    def test_tester_docs_state_the_self_test_and_truthful_claims(self):
        checklist = (ROOT / "docs" / "release-checklist.md").read_text(encoding="utf-8")
        self.assertIn("sh verify-release.sh", checklist)
        self.assertIn("VERIFIED: Dravux", checklist)
        self.assertIn("VERIFIED: Dravux", (SCRIPTS / "verify_release.py").read_text(encoding="utf-8"))
        self.assertIn("Unicode line/paragraph separators", checklist)
        self.assertIn("Bounded JSON ingress is a shipped operational control", checklist)
        self.assertIn("262,144 characters", checklist)
        self.assertNotIn("- [x]", checklist)
        self.assertIn("git status", checklist)

        reference = (ROOT / "docs" / "cli-reference.md").read_text(encoding="utf-8")
        script_root = SKILL / "scripts"
        for script, commands in ((script_root / "dravux_contract.py", (None,)),
                                 (script_root / "dravux_run.py", (None, "preflight", "validate", "output-dir")),
                                 (script_root / "dravux_probe.py", (None,)),
                                 (SCRIPTS / "dravux_installer.py", (None,))):
            for command in commands:
                args = [sys.executable, "-B", str(script)]
                if command is not None:
                    args.append(command)
                    self.assertIn(f"### `{command}`", reference)
                proc = subprocess.run(args + ["--help"], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                for flag in set(re.findall(r"(?<!\w)--?[a-z][a-z-]*", proc.stdout)):
                    self.assertIn(flag, reference, f"missing CLI flag from {script.name}: {flag}")
        for exit_code in range(6):
            self.assertIn(f"| `{exit_code}` |", reference)
        for status in ("READY", "INVALID", "LOAD_ERROR", "LIMITATION_ACK_REQUIRED",
                       "UNSUPPORTED", "CREATED", "REDIRECTED", "REFUSED"):
            self.assertIn(f"`{status}`", reference)
        self.assertIn("There are no subcommands", reference)
        self.assertIn("There is no separate receipt command", reference)
        self.assertIn("loaded-report JSON\nhas no `exit_code` field", reference)
        self.assertIn("DNS resolution is permanently outside the validator", reference)

    def test_artifact_guides_put_integrity_before_use_without_authenticity_overclaim(self):
        disclosure = "Publisher authenticity was not independently verified."
        guides = {
            "README.md": ("## Verify a downloaded artifact before using it", "## Install"),
            "docs/install.md": ("## Verify a downloaded artifact before using it", "## The 60-second self-test"),
            "docs/troubleshooting.md": ("## Artifact integrity gate", "### Claude stopped"),
            "docs/cli-reference.md": ("## Artifact integrity gate", "## Locate the scripts"),
            "docs/capabilities.md": ("## Artifact integrity gate", "## Panel 1"),
            "START_HERE.md": ("## Verify the artifact before any route", "## Path 1"),
            "SECURITY.md": ("## Before you extract, upload, install, or run a download", "## What the integrity checks prove"),
            "INSTALLERS/README.md": ("## Integrity gate", "Using Claude Code or the Codex command line"),
            "INSTALLERS/Claude-Chat-Cowork/README.md": ("## Integrity gate", "## Steps"),
            "INSTALLERS/Codex-ChatGPT/README.md": ("## Integrity gate", "## Install from this package"),
            "docs/release-checklist.md": ("## Artifact order and authenticity", "## Quick self-test"),
        }
        for name, (gate, first_use) in guides.items():
            text = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(guide=name):
                self.assertIn(disclosure, text)
                self.assertIn("no cryptographic publisher signature", text.lower())
                self.assertLess(text.index(gate), text.index(first_use))
                self.assertNotRegex(
                    text.lower(),
                    r"checksums?[^.\n]{0,120}prove[^.\n]{0,120}(?:untampered|authentic)",
                )
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("source checkout intentionally has no installer ZIPs", readme)
        self.assertIn("SECURITY.md", readme)
        self.assertNotIn("dravux.com", readme.lower())
        self.assertIn("SECURITY.md", (ROOT / "START_HERE.md").read_text(encoding="utf-8"))
        security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("No DNS in the offline validator", security)
        self.assertIn("docs/portability.md", security)

        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("report contract from `0.1.0` to `0.2.0`", changelog)
        self.assertIn("operational run contract from `1.1.0` to `1.2.0`", changelog)
        self.assertLess(changelog.index(f"## {VERSION} "), changelog.index("## 1.0.4"))
        reset = (ROOT / "demos" / "github" / "reset-instructions.md").read_text(encoding="utf-8")
        self.assertIn("Do not rewrite the tracked demo in place", reset)
        self.assertLess(reset.index("--destination"), reset.index("Maintainer-only in-place reset"))

    def test_every_relative_json_schema_reference_resolves(self):
        for path in ROOT.rglob("*.json"):
            if ".git" in path.relative_to(ROOT).parts or "dist-release" in path.relative_to(ROOT).parts:
                continue
            if "__pycache__" in path.parts:
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                continue
            reference = payload.get("$schema")
            if not isinstance(reference, str) or reference.startswith(("http://", "https://")):
                continue
            with self.subTest(path=path.relative_to(ROOT), reference=reference):
                self.assertTrue((path.parent / reference).resolve().is_file())

    def test_published_schema_contains_representable_semantic_guards(self):
        finding = json.loads((ROOT / "schemas" / "finding.schema.json").read_text(encoding="utf-8"))
        report = json.loads((ROOT / "schemas" / "dravux-report.schema.json").read_text(encoding="utf-8"))
        run = json.loads((ROOT / "schemas" / "dravux-run.schema.json").read_text(encoding="utf-8"))
        encoded_report = json.dumps(report, sort_keys=True)
        encoded_finding = json.dumps(finding, sort_keys=True)
        encoded_run = json.dumps(run, sort_keys=True)
        self.assertIn('"UNSUPPORTED"', encoded_report)
        self.assertIn('"NOT_APPLICABLE"', encoded_report)
        self.assertIn('"MANUAL_OBSERVATION"', encoded_report)
        self.assertIn('"manual_check_id"', encoded_report)
        self.assertIn('"manual_check_id"', encoded_finding)
        self.assertIn('"maxItems": 0', encoded_report)
        self.assertIn('"Web Content Accessibility Guidelines"', encoded_finding)
        self.assertIn('"version": {"const": "2.2"}', encoded_finding)
        self.assertIn('"https://www.w3.org/TR/WCAG22/#contrast-minimum"', encoded_finding)
        self.assertIn('"status": {"const": "OPEN"}', encoded_report)
        self.assertIn('"automated_result": {"const": "PASS"}', encoded_report)
        self.assertIn('"final_status": {"not": {"const": "VERIFIED FAIL"}}', encoded_report)
        self.assertIn('"classification": {"const": "NORMATIVE"}', encoded_report)
        self.assertIn('"manual_evidence": {"const": false}', encoded_run)
        self.assertIn('"manual_checks_completed": {"maxItems": 0}', encoded_run)
        self.assertIn('"screenshots": {"const": true}', encoded_run)
        self.assertIn('"type": {"const": "SCREENSHOT"}', encoded_run)
        self.assertIn('"selected_mode": {"const": "CONTRACT_ONLY"}', encoded_run)
        self.assertIn('"final_status": {"const": "INCOMPLETE"}', encoded_run)
        self.assertIn('"errors": {"maxItems": 0}', encoded_run)

    def test_every_schema_free_text_field_excludes_line_breaking_characters(self):
        """Every base string property in the published schemas carries the control-character exclusion.

        Closed-alphabet fields (identifiers, hashes, URLs, date-times) have their own stricter shape.
        Conditional refinements under allOf/if/then only narrow a base property and are not walked.
        """
        closed_alphabet = {"audit_id", "finding_id", "findingId", "content_sha256", "url", "started_at", "completed_at",
                           "acquired_at", "reviewed_at", "package_version", "packageVersion", "manualCheckId"}
        hostile = ("a\u2028b", "a\u2029b", "a\nb", "a\rb", "a\x00b", "a\x85b", "a\u202eb", "a\u2066b", "a\u061cb")

        def walk(node, path, found):
            if isinstance(node, dict):
                declared = node.get("type")
                declared = declared if isinstance(declared, list) else [declared]
                if "string" in declared and not any(key in node for key in ("enum", "const")):
                    found.append((path, node))
                for key, value in node.items():
                    if key in ("allOf", "if", "then", "else", "oneOf"):
                        continue
                    walk(value, f"{path}/{key}", found)
            elif isinstance(node, list):
                for index, value in enumerate(node):
                    walk(value, f"{path}[{index}]", found)

        for name in ("dravux-preflight.schema.json", "dravux-run.schema.json", "dravux-report.schema.json", "finding.schema.json"):
            schema = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
            found = []
            walk(schema, name, found)
            self.assertTrue(found, name)
            for path, node in found:
                if "/$defs/manualCheckId/" in path:
                    continue
                leaf = path.rsplit("/", 1)[-1]
                if leaf in closed_alphabet or (leaf == "items" and path.rsplit("/", 2)[-2] in closed_alphabet):
                    continue
                with self.subTest(field=path):
                    self.assertIn("pattern", node, f"{path} lacks the control-character pattern")
                    self.assertRegex("plain words", node["pattern"])
                    for value in hostile:
                        self.assertIsNone(re.search(node["pattern"], value), f"{path} accepts {ascii(value)}")

    def test_run_schema_publishes_the_execution_invariants(self):
        run = json.loads((ROOT / "schemas" / "dravux-run.schema.json").read_text(encoding="utf-8"))
        self.assertIn("execution", run["required"])
        execution = run["properties"]["execution"]
        self.assertEqual(set(execution["required"]), {"completed", "failure_stage", "error"})
        self.assertFalse(execution["additionalProperties"])
        clauses = [clause for clause in run["allOf"] if "execution" in json.dumps(clause.get("if", {}))]
        self.assertEqual(len(clauses), 2, "both the completed-true and completed-false clauses must be published")
        branches = {
            json.dumps(clause["if"]["properties"]["execution"]["properties"]["completed"]["const"]): clause["then"]
            for clause in clauses
        }
        self.assertEqual(branches["true"]["properties"]["execution"]["properties"]["failure_stage"], {"const": None})
        self.assertEqual(branches["true"]["properties"]["execution"]["properties"]["error"], {"const": None})
        incomplete = branches["false"]["properties"]["report"]["properties"]
        self.assertEqual(incomplete["automated_result"], {"not": {"const": "PASS"}})
        self.assertIn("VERIFIED PASS", incomplete["final_status"]["not"]["enum"])

    def test_published_report_schema_requires_completed_manual_checks_for_verified_pass(self):
        report = json.loads((ROOT / "schemas" / "dravux-report.schema.json").read_text(encoding="utf-8"))
        branch = next(
            clause["then"]
            for clause in report["allOf"]
            if clause.get("if", {}).get("properties", {}).get("final_status") == {"const": "VERIFIED PASS"}
        )
        scope = branch["properties"]["scope"]["properties"]
        self.assertEqual(scope["required_manual_checks"], {"minItems": 1})
        self.assertEqual(scope["manual_checks_completed"], {"minItems": 1})

    def test_operational_tooling_strings_never_pin_a_contract_version(self):
        checked = 0
        for path in sorted((SKILL / "assets").glob("*.json")) + sorted((ROOT / "fixtures" / "operational").glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            report = payload.get("report", payload)
            tooling = report.get("run", {}).get("tooling", []) if isinstance(report, dict) else []
            for entry in tooling:
                if isinstance(entry, str) and entry.startswith("Dravux operational contract"):
                    checked += 1
                    with self.subTest(path=path.relative_to(ROOT)):
                        self.assertEqual(entry, "Dravux operational contract")
                        self.assertEqual(payload["run_contract_version"], RUN_CONTRACT_VERSION)
        self.assertGreater(checked, 0)

    def test_skill_has_clean_frontmatter_and_gotchas(self):
        skill = SKILL / "SKILL.md"
        text = skill.read_text(encoding="utf-8")
        self.assertNotIn("TODO", text)
        self.assertIn("## Gotchas", text)
        self.assertIn("**Bounded execution.** One worker", text)
        gates = (SKILL / "references" / "execution-gates.md").read_text(encoding="utf-8")
        self.assertIn("Do not create subagents, verifiers, councils, teams, or recursive delegation", gates)
        self.assertLess(len(text.splitlines()), 500)
        self.assertLessEqual(len(text.split()), 1500)
        frontmatter = text.split("---", 2)[1]
        keys = [line.split(":", 1)[0] for line in frontmatter.splitlines() if ":" in line]
        self.assertEqual(keys, ["name", "description"])

    def test_invalid_report_is_error_not_accessibility_failure(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        verdict = (SKILL / "references" / "verdict-and-evidence.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("A validation failure is a contract `ERROR`, not an accessibility `FAIL`", skill)
        self.assertIn("credit no claim inside an invalid report", skill)
        self.assertIn("end `ERROR | INCOMPLETE`", skill)
        self.assertIn("contract/schema validation failure is an execution/contract `ERROR`", verdict)
        self.assertIn("do not credit claims inside it", verdict)
        self.assertIn("Invalid report content cannot establish automated `FAIL` or final `VERIFIED FAIL`", verdict)

    def test_response_only_results_require_bundled_validation(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        verdict = (SKILL / "references" / "verdict-and-evidence.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("### 5. Mandatory validation gate", skill)
        self.assertIn("<skill-root>/scripts/dravux_run.py validate", skill)
        self.assertIn("Pass `-` to stream the JSON through stdin", skill)
        self.assertIn("An in-chat answer needs this gate too", skill)
        self.assertIn("UNVALIDATED DRAFT — NOT A DRAVUX RESULT", skill)
        self.assertIn("**Done when** the validator exits `0`. Nothing else establishes a Dravux run.", skill)
        self.assertIn("A report that passes `dravux_contract.py` alone is still not an established run", skill)
        self.assertIn("live-URL reports through the bundled validator", verdict)

    def test_live_url_and_no_repair_execution_defaults_are_bounded(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        gates = (SKILL / "references" / "execution-gates.md").read_text(encoding="utf-8")
        inputs = (SKILL / "references" / "input-capabilities.md").read_text(encoding="utf-8")
        live = (SKILL / "references" / "live-url-and-github.md").read_text(encoding="utf-8")
        runbook = (ROOT / "demos" / "live-site" / "README.md").read_text(encoding="utf-8")
        self.assertIn("only after preflight is `READY`", skill)
        self.assertIn("Only the user can set `limitation_acknowledged`", skill)
        self.assertIn("Do not log in, submit forms, crawl, or change anything without the user's authorization", skill)
        self.assertIn("NOT APPLICABLE: no repair authorized or performed", gates)
        self.assertIn("## Converted text (`SOURCE_TEXT`)", inputs)
        self.assertIn("get the user's acceptance before retrieval", inputs)
        self.assertIn("[live-url-and-github.md](references/live-url-and-github.md)", skill)
        self.assertIn("[live-url-and-github.md](live-url-and-github.md)", inputs)
        self.assertIn("Retrieve nothing until preflight is `READY`", live)
        self.assertIn("Do not crawl, log in, submit forms, activate controls", live)
        self.assertIn("redirect chain", live)
        for name, text in (("live-url reference", live), ("runbook", runbook)):
            with self.subTest(dns_policy=name):
                self.assertIn("disable automatic redirect following", text.lower())
                self.assertIn("initial URL", text)
                self.assertIn("A and AAAA", text)
                self.assertIn("globally routable", text)
                self.assertIn("ACQUISITION_FAILED", text)
                self.assertIn("performs no DNS", text)
                self.assertIn("cannot prove that the recorded redirect chain is complete", text)
                self.assertIn("cannot eliminate DNS rebinding", text)

    def test_only_the_copilot_adapter_remains(self):
        adapters = sorted(path.relative_to(ROOT).as_posix() for path in (ROOT / "adapters").rglob("*") if path.is_file())
        self.assertEqual(
            adapters, ["adapters/github-copilot/README.md", "adapters/github-copilot/copilot-instructions.md"]
        )

    def test_surface_docs_require_preflight_and_truthful_distribution(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        matrix = (SKILL / "references" / "capability-matrix.md").read_text(encoding="utf-8")
        claude = (ROOT / "INSTALLERS" / "Claude-Chat-Cowork" / "README.md").read_text(encoding="utf-8")
        checklist = (ROOT / "docs" / "release-checklist.md").read_text(encoding="utf-8")
        self.assertIn("audit a website is at least `RENDERED_DOM`", skill)
        self.assertIn("do not silently replace it", skill.lower())
        self.assertIn("Installing this skill grants no network, browser, DOM, screenshot, or repository access", skill)
        self.assertIn("| Surface | Install path |", matrix)
        self.assertIn("dravux.zip", matrix)
        self.assertIn("Customize > Skills", claude)
        self.assertIn("an ordinary Chat attachment is not an installation", checklist)

    def test_active_package_never_uses_literal_1_01(self):
        forbidden = "1" + "." + "01"
        for path in ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.relative_to(ROOT).parts or "dist-release" in path.relative_to(ROOT).parts or path.suffix.lower() in {".pyc", ".png", ".jpg", ".jpeg", ".webp", ".zip", ".tgz"}:
                continue
            self.assertNotIn(forbidden, path.read_text(encoding="utf-8", errors="ignore"), str(path))

    def test_manual_check_guidance_matches_verified_fail_rule(self):
        text = (SKILL / "references" / "manual-checks.md").read_text(encoding="utf-8")
        self.assertIn("Pending checks block `VERIFIED PASS`", text)
        self.assertIn("do not erase an independently established `VERIFIED FAIL`", text)

    def test_duplicate_detection_uses_linear_counting(self):
        validator = (SKILL / "scripts" / "dravux_contract.py").read_text(encoding="utf-8")
        self.assertIn("Counter(strings)", validator)
        self.assertIn("Counter(ids)", validator)
        self.assertNotIn("strings.count(", validator)
        self.assertNotIn("ids.count(", validator)

    def test_public_package_has_no_private_workspace_markers(self):
        forbidden = [
            "/" + "Users" + "/",
            "/example/" + "private-workspace/",
            "restricted/" + "legal-records",
            "restricted/" + "billing-records",
        ]
        for path in ROOT.rglob("*"):
            if (
                not path.is_file()
                or ".git" in path.relative_to(ROOT).parts
                or "dist-release" in path.relative_to(ROOT).parts
                or "__pycache__" in path.parts
                or path.suffix.lower() in {".pyc", ".png", ".jpg", ".jpeg", ".webp", ".zip", ".tgz"}
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for marker in forbidden:
                self.assertNotIn(marker, text, f"{marker} leaked in {path.relative_to(ROOT)}")

    def test_no_secret_like_values(self):
        patterns = [
            re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
            re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
            re.compile(r"AKIA[0-9A-Z]{16}"),
            re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
        ]
        for path in ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.relative_to(ROOT).parts or "dist-release" in path.relative_to(ROOT).parts or "__pycache__" in path.parts or path.suffix.lower() in {".pyc", ".zip", ".tgz"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in patterns:
                self.assertIsNone(pattern.search(text), f"secret-like value in {path.relative_to(ROOT)}")

    def test_no_nested_git_or_symlinks(self):
        nested = [str(path.relative_to(ROOT)) for path in ROOT.rglob(".git") if path.parent != ROOT]
        self.assertEqual(nested, [], f"nested git repositories present: {nested}")
        self.assertFalse(any(path.is_symlink() for path in ROOT.rglob("*")))

    def test_package_has_no_removed_design_tool_references(self):
        # Forbidden tokens are constructed at runtime so this test file cannot match itself.
        product = "fig" + "ma"
        binary_extension = re.compile(r"\." + "fig" + r"\b", re.IGNORECASE)
        removed_tools = [
            re.compile(r"\b" + "st" + "ark" + r"\b", re.IGNORECASE),
            # Product name only: case-sensitive so ordinary English ("usually able to") is not a hit.
            re.compile(r"\b" + "Ab" + "le" + r"\b"),
            re.compile(r"\b" + "a11y " + "focus " + "orderer" + r"\b", re.IGNORECASE),
            re.compile(r"\b" + "axe for " + "designers" + r"\b", re.IGNORECASE),
        ]
        self.assertFalse((ROOT / "demos" / product).exists(), f"removed demo directory demos/{product} still exists")
        for path in ROOT.rglob("*"):
            if (
                not path.is_file()
                or ".git" in path.relative_to(ROOT).parts
                or "dist-release" in path.relative_to(ROOT).parts
                or "__pycache__" in path.parts
                or path.suffix.lower() in {".pyc", ".png", ".jpg", ".jpeg", ".webp", ".zip", ".tgz"}
            ):
                continue
            relative = str(path.relative_to(ROOT))
            self.assertNotIn(product, relative.lower(), f"removed product name in path: {relative}")
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn(product, text.lower(), f"removed product reference in {relative}")
            self.assertIsNone(binary_extension.search(text), f"proprietary design extension in {relative}")
            for pattern in removed_tools:
                self.assertIsNone(pattern.search(text), f"removed tool reference in {relative}")

    def test_validator_and_all_bundled_schemas_share_exact_supported_input_types(self):
        expected = [
            "WEBSITE",
            "SOURCE_CODE",
            "MARKDOWN",
            "STRUCTURED_CONTENT",
            "SVG",
            "IMAGE_METADATA",
            "PDF",
            "SCREENSHOT",
            "GITHUB_ARTIFACT",
            "UNSUPPORTED",
        ]
        self.assertEqual(sorted(INPUT_TYPES), sorted(expected))
        self.assertEqual(len(INPUT_TYPES), len(expected))
        schema_paths = [
            ROOT / "schemas" / "dravux-report.schema.json",
            ROOT / "schemas" / "finding.schema.json",
            SKILL / "schemas" / "dravux-report.schema.json",
            SKILL / "schemas" / "finding.schema.json",
        ]
        for path in schema_paths:
            with self.subTest(schema=path.relative_to(ROOT)):
                schema = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(schema["$defs"]["inputType"]["enum"], expected)


if __name__ == "__main__":
    unittest.main()
