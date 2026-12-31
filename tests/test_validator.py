"""Validator rules: WCAG registry, conformance target, manual checks, text policy, and diagnostics."""

import copy
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins" / "dravux" / "skills" / "dravux"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

import dravux_contract as contract  # noqa: E402
import dravux_fs as fs  # noqa: E402
import dravux_run as run  # noqa: E402
import dravux_versions as versions  # noqa: E402


def template(name):
    return json.loads((SKILL / "assets" / name).read_text(encoding="utf-8"))


def fixture(name):
    return json.loads((ROOT / "fixtures" / name).read_text(encoding="utf-8"))


def schema(name):
    return json.loads((SKILL / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))


def cite(finding, criterion, level=None):
    """Point a finding at another criterion, with the registry's anchor and level."""
    entry = contract.SUPPORTED_WCAG_22_CRITERIA[criterion]
    url = f"https://www.w3.org/TR/WCAG22/#{entry['fragment']}"
    finding["standard"].update(success_criterion=criterion, level=level or entry["level"], url=url)
    finding["source"]["url"] = url


def observed(check, **extra):
    return {"type": "MANUAL_OBSERVATION", "manual_check_id": check, "description": "Observed by a person.",
            "locator": "session notes", **extra}


def passing(input_type="SOURCE_CODE", checks=("keyboard-navigation", "screen-reader-semantics")):
    report = fixture("passing/known-pass.json")
    report["target"]["input_type"] = input_type
    report["scope"]["required_manual_checks"] = list(checks)
    report["scope"]["manual_checks_completed"] = list(checks)
    report["evidence_log"] = report["evidence_log"][:1] + [observed(check) for check in checks]
    return report


def advisory(criterion, **changes):
    """A complete open ADVISORY finding that cites one WCAG criterion."""
    finding = copy.deepcopy(fixture("failing/known-fail.json")["findings"][0])
    finding.update({"finding_id": "DRV-ADVICE-001", "classification": "ADVISORY", "status": "OPEN", **changes})
    cite(finding, criterion)
    return finding


class ReportCase(unittest.TestCase):
    def assertProblem(self, report, text):
        errors = contract.validate_report(report)
        self.assertTrue(any(text in error for error in errors), errors)


class RegistryTests(ReportCase):
    def test_registry_holds_all_86_criteria_with_the_published_split(self):
        registry = contract.SUPPORTED_WCAG_22_CRITERIA
        self.assertEqual(len(registry), 86)
        self.assertEqual(Counter(entry["level"] for entry in registry.values()), {"A": 31, "AA": 24, "AAA": 31})
        self.assertEqual(Counter(entry["version_added"] for entry in registry.values()), {"2.0": 60, "2.1": 17, "2.2": 9})
        fragments = [entry["fragment"] for entry in registry.values()]
        self.assertEqual(len(set(fragments)), 86)
        for name, entry in registry.items():
            self.assertRegex(name, r"^[1-4]\.[1-5]\.[0-9]{1,2} \S")
            self.assertRegex(entry["fragment"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
        numbers = [tuple(map(int, name.split(" ", 1)[0].split("."))) for name in registry]
        self.assertEqual(numbers, sorted(set(numbers)))
        self.assertFalse(any(name.startswith("4.1.1") for name in registry))

    def test_criteria_new_in_2_2_have_their_published_levels(self):
        added = {name.split(" ", 1)[0]: entry["level"] for name, entry in contract.SUPPORTED_WCAG_22_CRITERIA.items()
                 if entry["version_added"] == "2.2"}
        self.assertEqual(added, {"2.4.11": "AA", "2.4.12": "AAA", "2.4.13": "AAA", "2.5.7": "AA", "2.5.8": "AA",
                                 "3.2.6": "A", "3.3.7": "A", "3.3.8": "AA", "3.3.9": "AAA"})

    def test_reference_map_matches_the_registry_row_for_row(self):
        text = (SKILL / "references" / "wcag-2.2-map.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| ([1-4]\.\d\.\d+ [^|]+) \| (A{1,3}) \| `([^`]+)` \| ([^|]+) \|$", text, re.MULTILINE)
        expected = [(name, entry["level"], entry["fragment"]) for name, entry in contract.SUPPORTED_WCAG_22_CRITERIA.items()]
        self.assertEqual([row[:3] for row in rows], expected)
        self.assertTrue(all(row[3].strip() for row in rows))

    def test_schema_lists_the_same_criteria(self):
        rows = [row["properties"] for row in schema("finding")["$defs"]["wcag22Criterion"]["oneOf"]]
        self.assertEqual(
            [(row["success_criterion"]["const"], row["level"]["const"], row["url"]["const"]) for row in rows],
            [(name, entry["level"], f"https://www.w3.org/TR/WCAG22/#{entry['fragment']}")
             for name, entry in contract.SUPPORTED_WCAG_22_CRITERIA.items()],
        )

    def test_every_criterion_validates_at_its_own_level_and_no_other(self):
        report = fixture("failing/known-fail.json")
        report["scope"]["conformance_target"] = "WCAG22-AAA"
        for name, entry in contract.SUPPORTED_WCAG_22_CRITERIA.items():
            with self.subTest(criterion=name):
                cite(report["findings"][0], name)
                self.assertEqual(contract.validate_report(report), [])
                cite(report["findings"][0], name, level="A" if entry["level"] != "A" else "AA")
                self.assertProblem(report, f"standard.level must be {entry['level']} for {name}")

    def test_parsing_is_refused_with_a_route_to_the_right_criterion(self):
        for name in ("4.1.1 Parsing", "4.1.1", "4.1.1 Parsing (Obsolete and removed)"):
            for classification in ("NORMATIVE", "ADVISORY"):
                with self.subTest(name=name, classification=classification):
                    report = fixture("failing/known-fail.json")
                    report["findings"][0]["classification"] = classification
                    report["findings"][0]["standard"].update(
                        success_criterion=name, level="A", url="https://www.w3.org/TR/WCAG22/#parsing")
                    self.assertProblem(report, contract.OBSOLETE_PARSING_DIAGNOSTIC)
        for name, version in (("WCAG", "2.2"), ("Web Content Accessibility Guidelines", "2.1"), ("House rules", "7")):
            with self.subTest(standard=name, version=version):
                report = fixture("ambiguous/advisory-only.json")
                self.assertEqual(contract.validate_report(report), [])
                report["findings"][0]["standard"] = {
                    "name": name, "version": version, "success_criterion": "4.1.1 Parsing",
                    "url": "https://www.w3.org/TR/WCAG21/#parsing"}
                self.assertProblem(report, contract.OBSOLETE_PARSING_DIAGNOSTIC)
        self.assertIn("1.3.1", contract.OBSOLETE_PARSING_DIAGNOSTIC)
        self.assertIn("4.1.2", contract.OBSOLETE_PARSING_DIAGNOSTIC)

    def test_invented_criteria_and_wrong_anchors_are_refused(self):
        report = fixture("failing/known-fail.json")
        report["findings"][0]["standard"]["success_criterion"] = "1.4.3 Contrast"
        self.assertProblem(report, "must use a supported WCAG 2.2 criterion")
        report = fixture("failing/known-fail.json")
        report["findings"][0]["standard"]["url"] = "https://www.w3.org/TR/WCAG22/#non-text-content"
        self.assertProblem(report, "standard.url fragment must match the declared WCAG criterion")


class ConformanceTargetTests(ReportCase):
    def test_a_normative_finding_may_not_exceed_the_target(self):
        examples = {"A": "1.1.1 Non-text Content", "AA": "1.4.3 Contrast (Minimum)", "AAA": "1.4.6 Contrast (Enhanced)"}
        allowed = {None: {"A", "AA"}, "WCAG22-A": {"A"}, "WCAG22-AA": {"A", "AA"}, "WCAG22-AAA": {"A", "AA", "AAA"}}
        for target, levels in allowed.items():
            for level, criterion in examples.items():
                with self.subTest(target=target, level=level):
                    report = fixture("failing/known-fail.json")
                    if target is not None:
                        report["scope"]["conformance_target"] = target
                    cite(report["findings"][0], criterion)
                    if level in levels:
                        self.assertEqual(contract.validate_report(report), [])
                    else:
                        self.assertProblem(report, f"must be ADVISORY: {criterion} is Level {level}")

    def test_an_aaa_barrier_is_advice_at_aa_and_cannot_fail_the_target(self):
        report = passing()
        finding = copy.deepcopy(fixture("failing/known-fail.json")["findings"][0])
        finding["classification"] = "ADVISORY"
        cite(finding, "1.4.6 Contrast (Enhanced)")
        report["findings"] = [finding]
        self.assertEqual(contract.validate_report(report), [])
        report["automated_result"], report["final_status"] = "FAIL", "VERIFIED FAIL"
        self.assertProblem(report, "VERIFIED FAIL requires reproducible normative evidence")

    def test_an_in_target_failure_filed_as_advice_blocks_verified_pass(self):
        problem = "VERIFIED PASS cannot leave a WCAG failure inside scope.conformance_target unresolved"
        report = fixture("passing/known-pass.json")
        self.assertEqual(contract.validate_report(report), [])
        report["findings"] = [advisory("1.1.1 Non-text Content", severity="CRITICAL")]
        self.assertEqual(report["findings"][0]["standard"]["level"], "A")
        self.assertProblem(report, problem)
        # Neither the standard's name nor a loose spelling of the criterion hides the citation.
        for changes in ({"name": "WCAG"}, {"name": "House rules", "version": "7"},
                        {"name": "WCAG", "success_criterion": "1.1.1"},
                        {"name": "WCAG", "success_criterion": "WCAG 2.2 SC 1.1.1 non-text content"},
                        {"name": "WCAG", "success_criterion": "Success Criterion 1.1.1: Non-text Content"}):
            with self.subTest(standard=changes):
                report["findings"] = [advisory("1.1.1 Non-text Content")]
                report["findings"][0]["standard"].update(changes)
                self.assertProblem(report, problem)
        # A repair that nobody has confirmed is still unresolved.
        report["findings"] = [advisory("1.1.1 Non-text Content", status="REPAIRED")]
        self.assertProblem(report, problem)
        report["findings"] = [advisory("1.1.1 Non-text Content", status="VERIFIED")]
        self.assertEqual(contract.validate_report(report), [])

    def test_the_conformance_target_decides_which_advice_blocks_a_pass(self):
        examples = {"A": "1.1.1 Non-text Content", "AA": "1.4.3 Contrast (Minimum)", "AAA": "1.4.6 Contrast (Enhanced)"}
        for target, levels in contract.CONFORMANCE_TARGETS.items():
            for level, criterion in examples.items():
                with self.subTest(target=target, level=level):
                    report = passing()
                    report["scope"]["conformance_target"] = target
                    report["findings"] = [advisory(criterion)]
                    self.assertEqual(bool(contract.validate_report(report)), level in levels)
        report = passing()
        report["findings"] = [advisory("1.1.1 Non-text Content")]
        report["findings"][0]["standard"] = None
        self.assertEqual(contract.validate_report(report), [], "advice that cites no criterion may stay")

    def test_unknown_targets_and_levels_are_refused(self):
        for value in ("WCAG21-AA", "AA", "", None, ["WCAG22-AA"]):
            with self.subTest(target=value):
                report = passing()
                report["scope"]["conformance_target"] = value
                self.assertProblem(report, "scope.conformance_target must be one of")
        for value in ("AAAA", "aa", None, 2):
            with self.subTest(level=value):
                report = fixture("failing/known-fail.json")
                report["findings"][0]["standard"]["level"] = value
                self.assertProblem(report, "standard.level must be")
        report = fixture("failing/known-fail.json")
        del report["findings"][0]["standard"]["level"]
        self.assertTrue(contract.validate_report(report))

    def test_schema_lists_the_same_targets_and_leaves_the_field_optional(self):
        scope = schema("dravux-report")["$defs"]["scope"]
        self.assertEqual(set(scope["properties"]["conformance_target"]["enum"]), set(contract.CONFORMANCE_TARGETS))
        self.assertNotIn("conformance_target", scope["required"])
        self.assertEqual(contract.DEFAULT_CONFORMANCE_TARGET, "WCAG22-AA")
        envelope = template("run-envelope-template.json")
        for target in contract.CONFORMANCE_TARGETS:
            envelope["report"]["scope"]["conformance_target"] = target
            self.assertEqual(run.validate_run(envelope), [])


class ManualCheckTests(ReportCase):
    def test_reference_lists_the_16_ids_labels_and_minimums(self):
        text = (SKILL / "references" / "manual-checks.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| `([a-z0-9-]+)` \| ([^|]+) \| [^|]+ \|$", text, re.MULTILINE)
        self.assertEqual(dict(rows), versions.MANUAL_CHECK_LABELS)
        self.assertEqual(len(rows), 16)
        table = text.split("## Minimum for `VERIFIED PASS`", 1)[1].split("\n## ", 1)[0]
        documented = {}
        for left, right in re.findall(r"^\| ((?:`[A-Z_]+`(?:, )?)+) \| (`[a-z].*) \|$", table, re.MULTILINE):
            for input_type in re.findall(r"`([A-Z_]+)`", left):
                documented[input_type] = set(re.findall(r"`([a-z0-9-]+)`", right))
        self.assertEqual(documented, {key: set(value) for key, value in versions.MANUAL_CHECK_MINIMUMS.items()})
        self.assertEqual(set(run.WEBSITE_MANUAL_CHECKS), set(versions.MANUAL_CHECK_MINIMUMS["WEBSITE"]))

    def test_schemas_accept_the_same_ids(self):
        for name in ("finding", "dravux-report", "dravux-preflight"):
            with self.subTest(schema=name):
                listed, custom = schema(name)["$defs"]["manualCheckId"]["anyOf"]
                self.assertEqual(listed["enum"], list(versions.STANDARD_MANUAL_CHECK_IDS))
                self.assertEqual(custom["pattern"], versions.CUSTOM_MANUAL_CHECK_PATTERN.pattern)

    def test_custom_ids_have_one_strict_shape(self):
        for value in ("custom:checkout", "custom:checkout-with-saved-card", "custom:step-2"):
            self.assertTrue(versions.is_manual_check_id(value), value)
        self.assertEqual(versions.manual_check_label("custom:saved-card"), "Custom check: saved card")
        for value in ("keyboard", "custom:", "custom:A", "custom:a--b", "custom:-a", "custom:a_b", "custom:a\n",
                      "Custom:a", "custom: a", None, 4, ["custom:a"]):
            self.assertFalse(versions.is_manual_check_id(value), repr(value))

    def test_invented_ids_are_refused_in_reports_and_preflights(self):
        for value in ("keyboard", "looks-fine", "custom:Bad"):
            with self.subTest(value=value):
                report = passing(checks=("keyboard-navigation", "screen-reader-semantics", value))
                self.assertProblem(report, f'contains unknown manual check IDs: "{value}"')
                profile = template("preflight-template.json")
                profile["required_manual_checks"].append(value)
                self.assertTrue(any("required_manual_checks" in error and value in error
                                    for error in run.validate_preflight(profile)))

    def test_each_input_type_needs_its_minimum_for_a_verified_pass(self):
        for input_type, minimum in versions.MANUAL_CHECK_MINIMUMS.items():
            with self.subTest(input_type=input_type):
                self.assertEqual(contract.validate_report(passing(input_type, sorted(minimum))), [])
                for missing in sorted(minimum):
                    checks = sorted(minimum - {missing}) or ["disabled-user-testing"]
                    self.assertProblem(passing(input_type, checks), missing)
                    report = passing(input_type, checks)
                    report["scope"]["excluded"].append(f"{missing}: the target has no such content")
                    self.assertEqual(contract.validate_report(report), [])
                    for bare in (missing, f"{missing}:", f"{missing}: ", f"{missing}:no space"):
                        report["scope"]["excluded"][-1] = bare
                        self.assertTrue(contract.validate_report(report), bare)

    def test_waiving_everything_still_needs_one_human_check(self):
        report = passing(checks=())
        report["scope"]["excluded"] += [f"{check}: not present" for check in versions.MANUAL_CHECK_MINIMUMS["SOURCE_CODE"]]
        self.assertProblem(report, "automation alone cannot verify a pass")

    def test_a_screenshot_never_reaches_verified_pass(self):
        report = passing("SCREENSHOT", versions.STANDARD_MANUAL_CHECK_IDS)
        self.assertProblem(report, "SCREENSHOT input cannot end VERIFIED PASS")
        report["final_status"] = "INCOMPLETE"
        self.assertEqual(contract.validate_report(report), [])

    def test_a_pass_needs_target_evidence_beyond_pictures_and_people(self):
        problem = "VERIFIED PASS requires evidence_log to hold target evidence other than"
        for input_type in ("GITHUB_ARTIFACT", "SOURCE_CODE"):
            for kind in ("SCREENSHOT", None):
                with self.subTest(input_type=input_type, kind=kind):
                    report = passing(input_type)
                    if kind is None:
                        del report["evidence_log"][0]
                    else:
                        report["evidence_log"][0]["type"] = kind
                    self.assertProblem(report, problem)
                    report["final_status"] = "INCOMPLETE"
                    self.assertEqual(contract.validate_report(report), [])
        for kind in sorted(contract.EVIDENCE_TYPES - {"SCREENSHOT", "MANUAL_OBSERVATION"}):
            with self.subTest(kind=kind):
                report = passing("GITHUB_ARTIFACT")
                report["evidence_log"][0]["type"] = kind
                self.assertEqual(contract.validate_report(report), [])

    def test_observation_metadata_is_optional_checked_and_never_borrowed(self):
        report = passing()
        report["evidence_log"][1].update(tester="Sam, keyboard user", environment="Firefox", viewport="1280x800", result="PASS")
        self.assertEqual(contract.validate_report(report), [])
        for result in ("FAIL", "INCONCLUSIVE"):
            report["evidence_log"][1]["result"] = result
            self.assertProblem(report, "cannot rest on a MANUAL_OBSERVATION whose result is not PASS")
            incomplete = copy.deepcopy(report)
            incomplete["final_status"] = "INCOMPLETE"
            self.assertEqual(contract.validate_report(incomplete), [])
        report["evidence_log"][1]["result"] = "pass"
        self.assertProblem(report, "result must be PASS, FAIL, or INCONCLUSIVE")
        for key in ("tester", "environment", "viewport"):
            report = passing()
            report["evidence_log"][1][key] = " "
            self.assertProblem(report, f"{key} must be a non-empty string when present")
            report = passing()
            report["evidence_log"][0][key] = "value"
            self.assertProblem(report, f"{key} is allowed only for MANUAL_OBSERVATION evidence")

    def test_receipt_prints_each_pending_label_with_its_id(self):
        envelope = template("run-envelope-template.json")
        envelope["report"]["scope"]["excluded"].append("time-based-media: the page has no audio or video")
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "dravux_run.py"), "validate", "-"],
            input=json.dumps(envelope), capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for check in versions.MANUAL_CHECK_MINIMUMS["WEBSITE"]:
            self.assertIn(f"{versions.MANUAL_CHECK_LABELS[check]} [{check}]", result.stdout)
        self.assertIn(f"{versions.MANUAL_CHECK_LABELS['time-based-media']} [time-based-media]", result.stdout)


class DiagnosticTests(unittest.TestCase):
    def validate_cli(self, envelope, machine=False):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "dravux_run.py"), "validate", "-"] + (["--json"] if machine else []),
            input=json.dumps(envelope), capture_output=True, text=True, check=False,
        )

    def messages(self, envelope):
        """The errors `validate - --json` prints, from the same main() without a child process."""
        out = io.StringIO()
        source = SimpleNamespace(buffer=io.BytesIO(json.dumps(envelope).encode("utf-8")))
        with mock.patch.object(sys, "stdin", source), redirect_stdout(out):
            code = run.main(["validate", "-", "--json"])
        self.assertEqual(code, 1, out.getvalue())
        payload = json.loads(out.getvalue())
        self.assertEqual(set(payload), {"valid", "exit_code", "errors"})
        return payload["errors"]

    def test_preflight_problem_names_path_expectation_and_bounded_value(self):
        envelope = template("run-envelope-template.json")
        value = "false\nFORGED\u202e" + "x" * 100
        envelope["preflight"]["capabilities"]["screenshots"] = value
        for machine in (False, True):
            with self.subTest(machine=machine):
                result = self.validate_cli(envelope, machine)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                if machine:
                    payload = json.loads(result.stdout)
                    self.assertEqual(set(payload), {"valid", "exit_code", "errors"})
                    messages = payload["errors"]
                else:
                    messages = result.stderr.splitlines()
                diagnostic = next(
                    (line for line in messages if "preflight.capabilities.screenshots" in line and "boolean" in line), "")
                self.assertIn("expected", diagnostic)
                self.assertIn("found " + repr(value)[:80], diagnostic)
                self.assertNotIn("x" * 81, diagnostic)
                self.assertNotIn("\u202e", diagnostic)
                self.assertNotIn("Traceback", result.stderr)

    def test_every_preflight_error_has_context(self):
        def replace(*path, value):
            def change(envelope):
                destination = envelope
                for key in path[:-1]:
                    destination = destination[key]
                destination[path[-1]] = value
            return change

        def repeat(envelope):
            checks = envelope["preflight"]["required_manual_checks"]
            checks.append(checks[0])

        cases = (
            (replace("preflight", value=None), "preflight", "object"),
            (replace("preflight", value={}), "preflight", "required fields"),
            (replace("preflight", "target", "input_type", value="bogus"), "preflight.target.input_type", "WEBSITE"),
            (replace("preflight", "selected_mode", value="bogus"), "preflight.selected_mode", "CONTRACT_ONLY"),
            (replace("preflight", "required_manual_checks", 0, value=""), "preflight.required_manual_checks[0]", "non-empty string"),
            (repeat, "preflight.required_manual_checks", "unique"),
            (replace("preflight", "selected_mode", value="INTERACTIVE"), "preflight.selected_mode", "must not exceed"),
            (replace("preflight", "required_manual_checks", value=[]), "preflight.required_manual_checks", "keyboard-navigation"),
            (replace("preflight", "unknown\nforged", value=True), "preflight", "unknown properties"),
            (replace("preflight", "target", "location", value="http://127.0.0.1/"), "preflight.target.location", "non-global"),
        )
        for index, (change, path, expected) in enumerate(cases):
            with self.subTest(case=index, path=path):
                envelope = template("run-envelope-template.json")
                change(envelope)
                messages = self.messages(envelope)
                matching = [line for line in messages if path in line and expected in line]
                self.assertTrue(any("expected" in line and "found " in line for line in matching), messages)
                for message in messages:
                    if "preflight" in message:
                        self.assertIn("expected", message)
                        self.assertIn("found ", message)
                        self.assertNotIn("\n", message)

    def test_disagreement_between_preflight_and_report_has_context(self):
        observation = observed("keyboard-navigation")
        cases = (
            (("report", "target", "input_type"), "PDF", "preflight.target.input_type"),
            (("report", "target", "location"), "https://elsewhere.example.org/", "preflight.target.location"),
            (("acquisition", "requested_location"), "https://elsewhere.example.org/", "preflight.target.location"),
            (("preflight", "required_manual_checks"), sorted(run.WEBSITE_MANUAL_CHECKS) + ["custom:extra"],
             "preflight.required_manual_checks"),
            (("report", "scope", "manual_checks_completed"), ["keyboard-navigation"], "preflight.capabilities.manual_evidence"),
            (("report", "evidence_log"), [observation], "preflight.capabilities.manual_evidence"),
        )
        for path, value, label in cases:
            with self.subTest(path=path):
                envelope = template("run-envelope-template.json")
                destination = envelope
                for key in path[:-1]:
                    destination = destination[key]
                destination[path[-1]] = value
                messages = self.messages(envelope)
                self.assertTrue(
                    any(label in line and "expected" in line and "found " in line for line in messages), messages)

    def test_hostile_preflight_types_keep_their_diagnostics(self):
        paths = [("preflight_version",), ("package_version",), ("surface",), ("target",), ("capabilities",),
                 ("requested_mode",), ("selected_mode",), ("limitation_acknowledged",), ("required_manual_checks",),
                 ("next_action",)]
        for group, keys in (("surface", run.SURFACE_KEYS), ("target", run.TARGET_KEYS), ("capabilities", run.CAPABILITY_KEYS)):
            paths += [(group, key) for key in sorted(keys)]
        for path in paths:
            for value in (None, {}, [], 42):
                with self.subTest(path=path, value=value):
                    envelope = template("run-envelope-template.json")
                    destination = envelope["preflight"]
                    for key in path[:-1]:
                        destination = destination[key]
                    destination[path[-1]] = value
                    messages = self.messages(envelope)
                    label = "preflight." + ".".join(path)
                    self.assertTrue(
                        any(label in line and "expected" in line and "found " in line for line in messages), messages)
                    self.assertFalse(any("safely rejected hostile structure" in line for line in messages))


class OutputGuardTests(unittest.TestCase):
    def test_refusal_and_suggestion_escape_a_hostile_home(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            (base / "SKILL.md").touch()
            hostile_home = str(base / "home\nFORGED\u202e")
            for strict, guard in ((True, [base]), (False, [Path(base.anchor)])):
                with self.subTest(strict=strict):
                    with mock.patch.dict(os.environ, {"HOME": hostile_home, "USERPROFILE": hostile_home}), \
                            mock.patch.object(run, "guarded_roots", return_value=guard):
                        result = run.resolve_output_dir(base, strict=strict)
                    self.assertEqual(result["exit_code"], 5)
                    self.assertFalse(result["created"])
                    self.assertIn(contract._quoted(Path(hostile_home) / run.OUTPUT_DIR_NAME), result["message"])
                    text = io.StringIO()
                    with redirect_stderr(text):
                        run._print_output_dir(result, False)
                    self.assertEqual(text.getvalue().splitlines(), [result["message"]])
                    self.assertNotIn("\u202e", text.getvalue())

    @unittest.skipIf(os.name == "nt", "symlinks and FIFOs need POSIX or extra Windows privileges")
    def test_every_marker_type_guards_its_descendants(self):
        for marker in fs.GUARD_MARKERS:
            for kind in ("file", "directory", "file-link", "directory-link", "dangling-link", "fifo"):
                with self.subTest(marker=marker, kind=kind), tempfile.TemporaryDirectory() as directory:
                    base = Path(directory).resolve()
                    tree = base / "tree"
                    nested = tree / "nested"
                    nested.mkdir(parents=True)
                    path, destination = tree / marker, base / "destination"
                    if kind == "file":
                        path.touch()
                    elif kind == "directory":
                        path.mkdir()
                    elif kind == "fifo":
                        os.mkfifo(str(path))
                    else:
                        if kind == "file-link":
                            destination.touch()
                        elif kind == "directory-link":
                            destination.mkdir()
                        path.symlink_to(destination, target_is_directory=kind == "directory-link")
                    self.assertIn(tree, run.guarded_roots(nested))
                    result = run.resolve_output_dir(nested, strict=True)
                    self.assertEqual(result["exit_code"], 5, result)
                    self.assertFalse(result["created"])
                    self.assertFalse((nested / run.OUTPUT_DIR_NAME).exists())

    def test_an_unreadable_marker_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            original = Path.lstat
            for failure in (PermissionError("denied"), OSError("I/O error")):
                def denied(path):
                    if path == base / "SKILL.md":
                        raise failure
                    return original(path)
                with self.subTest(failure=failure), mock.patch.object(Path, "lstat", denied):
                    self.assertIn(base, run.guarded_roots(base))

    def test_website_checks_never_resolve_a_host_name(self):
        profile = template("preflight-template.json")
        profile["target"]["location"] = "https://public-looking.example.org/"
        forbidden = AssertionError("DNS forbidden")
        with mock.patch.object(socket, "getaddrinfo", side_effect=forbidden), \
                mock.patch.object(socket, "gethostbyname", side_effect=forbidden):
            self.assertEqual(run.validate_preflight(profile), [])
            self.assertFalse(run._website_location_problem(profile["target"]["location"]))


class TextPolicyTests(unittest.TestCase):
    def assertText(self, text, accepted):
        with self.subTest(text=ascii(text)):
            self.assertEqual(contract._is_nonempty_string(text), accepted)

    def test_controls_are_refused_beside_visible_text_and_named(self):
        codepoints = (list(range(0x20)) + list(range(0x7F, 0xA0)) + list(range(0x202A, 0x202F))
                      + list(range(0x2066, 0x206A)) + [0x061C, 0x200E, 0x200F, 0x2028, 0x2029])
        for point in codepoints:
            with self.subTest(codepoint=hex(point)):
                value = "visible" + chr(point) + "text"
                self.assertFalse(contract._is_nonempty_string(value))
                report = template("report-template.json")
                report["target"]["name"] = value
                messages = contract.validate_report(report)
                self.assertTrue(any("target.name" in line and f"U+{point:04X}" in line for line in messages), messages)
                profile = template("preflight-template.json")
                profile["surface"]["product"] = value
                messages = run.validate_preflight(profile)
                self.assertTrue(
                    any("preflight.surface.product" in line and f"U+{point:04X}" in line for line in messages), messages)

    def test_controls_in_every_kind_of_field_name_the_field(self):
        for path, label in (
            (("report", "scope", "included", 0), "report: scope.included[0]"),
            (("report", "target", "location"), "report: target.location"),
            (("preflight", "required_manual_checks", 0), "preflight.required_manual_checks[0]"),
            (("acquisition", "tool"), "acquisition.tool"),
            (("execution", "error"), "execution.error"),
        ):
            with self.subTest(path=path):
                envelope = template("run-envelope-template.json")
                value = envelope
                for key in path[:-1]:
                    value = value[key]
                value[path[-1]] = "visible\u202etext"
                self.assertTrue(any(label in line and "U+202E" in line for line in run.validate_run(envelope)))

    def test_joiners_and_soft_hyphen_are_allowed_with_visible_text(self):
        for character in ("\u200d", "\u200c", "\u00ad"):
            value = "visible" + character + "text"
            self.assertText(value, True)
            report = template("report-template.json")
            report["target"]["name"] = value
            self.assertEqual(contract.validate_report(report), [])
            envelope = template("run-envelope-template.json")
            envelope["preflight"]["surface"]["product"] = value
            self.assertEqual(run.validate_run(envelope), [])

    def test_invisible_text_does_not_fill_a_string(self):
        # Zs, Zl, Zp, Cc, Cf, Cs, Co, Cn, Mn, Mc, Me respectively, then a mixture.
        for text in ("\u00a0", "\u2028", "\u2029", "\u009b", "\u200b", "\ud800", "\ue000", "\u0378", "\u0301",
                     "\u0903", "\u20dd", " \u0301\ue000\u0378\u200b\u2800\ufe0f"):
            self.assertText(text, False)
        for codepoint in ([0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x2800, 0x3164, 0xFFA0] + list(range(0x180B, 0x1810))
                          + list(range(0xFE00, 0xFE10)) + list(range(0xE0100, 0xE01F0))):
            self.assertText(chr(codepoint), False)

    def test_visible_bases_allow_marks_and_ignorable_characters(self):
        for text in ("e\u0301", "\u0301e", "\u0915\u0903", "x\u20dd", "\u2764\ufe0f", "x\U000e0100", "a\u200b",
                     "\u4e2d", "\U0001f600"):
            self.assertText(text, True)

    def test_surrogates_are_refused_even_beside_visible_text(self):
        for codepoint in (0xD800, 0xDBFF, 0xDC00, 0xDFFF):
            for text in (chr(codepoint), "visible" + chr(codepoint), chr(codepoint) + "visible"):
                self.assertText(text, False)

    def test_reports_preflights_and_runs_share_the_policy(self):
        for text in ("\u0301", "\ue000", "\u0378", "name\ud800"):
            with self.subTest(text=ascii(text)):
                report = template("report-template.json")
                report["target"]["name"] = text
                self.assertIn("target.name must be a non-empty string", contract.validate_report(report))
                profile = template("preflight-template.json")
                profile["surface"]["product"] = text
                self.assertTrue(any(line.startswith("preflight.surface.product must be a non-empty string")
                                    for line in run.validate_preflight(profile)))
                envelope = template("run-envelope-template.json")
                envelope["report"]["target"]["name"] = text
                self.assertIn("report: target.name must be a non-empty string", run.validate_run(envelope))

    def test_loader_refuses_surrogates_at_any_depth_and_accepts_pairs(self):
        for text in ("\ud800", "value\udbff", "\udc00value", "value\udfff"):
            for value in (text, {"nested": [text]}, {text: "value"}, [{"nested": {text: 1}}]):
                with self.subTest(value=ascii(value)), self.assertRaisesRegex(ValueError, "surrogate"):
                    contract.strict_json_load(io.BytesIO(json.dumps(value).encode("ascii")))
        expected = {"\U0001f600": "e\u0301\U0001f600"}
        for ensure_ascii in (True, False):
            payload = json.dumps(expected, ensure_ascii=ensure_ascii).encode("utf-8")
            self.assertEqual(contract.strict_json_load(io.BytesIO(payload)), expected)

    def test_command_lines_refuse_surrogates_without_tracebacks(self):
        for script, arguments, name in (
            ("dravux_contract.py", ["-", "--json"], "report-template.json"),
            ("dravux_run.py", ["preflight", "-", "--json"], "preflight-template.json"),
            ("dravux_run.py", ["validate", "-", "--json"], "run-envelope-template.json"),
        ):
            with self.subTest(script=script, arguments=arguments):
                value = template(name)
                value["$schema"] = "schema\ud800"
                result = subprocess.run(
                    [sys.executable, "-B", str(SCRIPTS / script)] + arguments,
                    input=json.dumps(value), capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertFalse(json.loads(result.stdout)["valid"])
                self.assertIn("surrogate", result.stdout)
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
