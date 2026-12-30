"""Roundtable rules: a second model may dispute a run and may never upgrade one."""

import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins" / "dravux" / "skills" / "dravux"
sys.path.insert(0, str(SKILL / "scripts"))

import dravux_roundtable as roundtable  # noqa: E402
import dravux_run as run  # noqa: E402


ABSENT = "Roundtable: none recorded (optional independent review)"
FINDING = "DRV-CONTRAST-001"


def template():
    return json.loads((SKILL / "assets" / "run-envelope-template.json").read_text(encoding="utf-8"))


def review(**changes):
    value = {
        "review_version": "2.0.0",
        "reviewer": {"provider": "Other provider", "model": "other-model", "surface": "Chat", "session_id": "review-2"},
        "reviewed_at": "2026-12-29T12:00:00Z",
        "independence": {"separate_session": True, "same_model_family": False, "evidence_access": "SAME_ARTIFACTS"},
        "outcome": "AGREE",
        "finding_reviews": [],
        "disagreements": [],
        "summary": "The evidence supports the recorded result.",
    }
    value.update(changes)
    return value


def disagreement(**changes):
    return {"finding_id": None, "topic": "VERDICT", "primary_claim": "The page passes.",
            "reviewer_claim": "One state was not tested.", "resolution_needed": "Test the error state.", **changes}


def finding_review(finding_id=FINDING, disposition="CONCUR"):
    return {"finding_id": finding_id, "disposition": disposition, "note": "Checked against the source."}


class RoundtableTests(unittest.TestCase):
    def setUp(self):
        self.preflight = {"surface": {"session_id": "primary-1"}}
        self.report = json.loads((ROOT / "fixtures" / "failing" / "known-fail.json").read_text(encoding="utf-8"))

    def errors(self, value):
        return roundtable.validate_roundtable(value, self.preflight, self.report)

    def assertProblem(self, value, text):
        errors = self.errors(value)
        self.assertTrue(any(text in error for error in errors), errors)

    def test_valid_reviews_of_every_outcome(self):
        for value in (
            review(finding_reviews=[finding_review()]),
            review(finding_reviews=[finding_review(disposition="NEEDS_MANUAL")]),
            review(outcome="DISAGREE", disagreements=[disagreement(finding_id=FINDING, topic="FINDING_VALIDITY")],
                   finding_reviews=[finding_review(disposition="DISPUTE_EVIDENCE")]),
            review(outcome="PARTIAL_DISAGREE", disagreements=[disagreement()]),
            review(outcome="UNABLE_TO_VERIFY"),
        ):
            with self.subTest(outcome=value["outcome"]):
                self.assertEqual(self.errors(value), [])

    def test_the_reviewer_must_be_a_separate_later_session(self):
        value = review()
        value["reviewer"]["session_id"] = "primary-1"
        self.assertProblem(value, "session_id must differ from preflight.surface.session_id")
        for separate in (False, None, "true", 1):
            value = review()
            value["independence"]["separate_session"] = separate
            self.assertProblem(value, "separate_session must be true")
        self.assertProblem(review(reviewed_at="2020-01-01T00:00:00Z"), "must not be earlier than report.run.completed_at")
        self.assertProblem(review(reviewed_at="yesterday"), "must be an RFC 3339 date-time")

    def test_padding_cannot_turn_one_session_into_two(self):
        differ = "session_id must differ from preflight.surface.session_id"
        for padded in (" primary-1", "primary-1 ", "\u00a0primary-1", "primary-1\u3000", "primary-1\u200b", "\ufeffprimary-1"):
            with self.subTest(padded=ascii(padded)):
                self.setUp()
                value = review()
                value["reviewer"]["session_id"] = padded
                self.assertProblem(value, "roundtable.reviewer.session_id must not contain a space")
                self.assertProblem(value, differ)
                # The auditor's own ID gets the same rule, in the envelope and in a preflight by itself.
                self.preflight["surface"]["session_id"] = padded
                value["reviewer"]["session_id"] = "primary-1"
                self.assertProblem(value, differ)
                envelope = template()
                envelope["preflight"]["surface"]["session_id"] = padded
                rule = "preflight.surface.session_id must not contain a space"
                self.assertTrue(any(rule in error for error in run.validate_preflight(envelope["preflight"])))
                self.assertTrue(run.validate_run(envelope))
        # The IDs are opaque: case still counts.
        self.setUp()
        value = review()
        value["reviewer"]["session_id"] = "Primary-1"
        self.assertEqual(self.errors(value), [])

    def test_invisible_and_compatibility_characters_cannot_spoof_a_second_session(self):
        differ = "session_id must differ from preflight.surface.session_id"
        rule = "session_id must not contain a space or an invisible character"
        for character in ("\u200b", "\u00ad", "\u00a0", "\u200d", "\u2060", "\ue000", " ", "\u3164"):
            spoofed = f"primary{character}-1"
            with self.subTest(character=ascii(character)):
                value = review()
                value["reviewer"]["session_id"] = spoofed
                self.assertProblem(value, "roundtable.reviewer." + rule)
                self.assertProblem(value, differ)
                profile = template()["preflight"]
                profile["surface"]["session_id"] = spoofed
                self.assertTrue(any("preflight.surface." + rule in error for error in run.validate_preflight(profile)))
        for look_alike in ("\uff50rimary-1", "primary-\u2460", "primary-\u00b9", "primary\ufe0f-1", "primary\u034f-1"):
            with self.subTest(look_alike=ascii(look_alike)):
                value = review()
                value["reviewer"]["session_id"] = look_alike
                self.assertProblem(value, differ)

    def test_schemas_refuse_spaces_and_invisible_characters_in_session_ids(self):
        preflight, envelope = (
            json.loads((SKILL / "schemas" / f"dravux-{name}.schema.json").read_text(encoding="utf-8"))
            for name in ("preflight", "run")
        )
        for node in (
            preflight["properties"]["surface"]["properties"]["session_id"],
            envelope["$defs"]["roundtable"]["properties"]["reviewer"]["properties"]["session_id"],
        ):
            safe, solid = node["allOf"]
            self.assertEqual(safe, {"$ref": "#/$defs/safeString"})
            for value in ("a", "review-2", "0198f3c2-7b1e-7000-8000-1f2e3d4c5b6a"):
                self.assertRegex(value, solid["pattern"])
            for value in ("", " ", " a", "a ", "two words", "\u00a0a", "a\u3000", "\ufeffa", "a\u200bb", "a\u00adb",
                          "a\u200db", "a\u2060b", "a\ue000b", "a\u3164b"):
                self.assertNotRegex(value, solid["pattern"])

    def test_a_reviewer_cannot_be_the_human_tester(self):
        for place in ("evidence_log", "finding"):
            for name in ("other-model", " Other-Model ", "Other provider", "review-2"):
                with self.subTest(place=place, name=name):
                    self.setUp()
                    observation = {"type": "MANUAL_OBSERVATION", "manual_check_id": "keyboard-navigation",
                                   "description": "Observed.", "locator": "notes", "tester": name}
                    target = self.report["evidence_log"] if place == "evidence_log" else self.report["findings"][0]["evidence"]
                    target.append(observation)
                    self.assertProblem(review(), "peer review is not manual evidence")

    def test_phantom_and_repeated_findings_are_refused(self):
        self.assertProblem(review(finding_reviews=[finding_review("DRV-INVENTED-001")]), "not in report.findings")
        self.assertProblem(
            review(outcome="DISAGREE", disagreements=[disagreement(finding_id="DRV-INVENTED-002")]), '"DRV-INVENTED-002"')
        self.assertProblem(review(finding_reviews=[finding_review(), finding_review()]), "reviews a finding twice")

    def test_the_outcome_must_match_what_was_recorded(self):
        self.assertProblem(review(disagreements=[disagreement()]), "AGREE cannot list disagreements")
        for disposition in ("DISPUTE_EVIDENCE", "DISPUTE_CRITERION", "DISPUTE_SEVERITY"):
            self.assertProblem(review(finding_reviews=[finding_review(disposition=disposition)]),
                               "AGREE cannot carry a DISPUTE_ disposition")
        for outcome in ("DISAGREE", "PARTIAL_DISAGREE"):
            self.assertProblem(review(outcome=outcome), f"{outcome} requires at least one disagreement")

    def test_disagreement_blocks_verified_pass_and_agreement_changes_nothing(self):
        self.report = json.loads((ROOT / "fixtures" / "passing" / "known-pass.json").read_text(encoding="utf-8"))
        self.assertEqual(self.errors(review()), [])
        for outcome in ("DISAGREE", "PARTIAL_DISAGREE"):
            self.assertProblem(review(outcome=outcome, disagreements=[disagreement()]), f"{outcome} blocks VERIFIED PASS")
        envelope = template()
        before = run.build_receipt(envelope)
        envelope["roundtable"] = review()
        self.assertEqual(run.validate_run(envelope), [])
        after = run.build_receipt(envelope)
        for key in ("final_status", "automated_result", "manual_checks_remaining_details"):
            self.assertEqual(after[key], before[key])
        # Agreement cannot stand in for the human checks: claiming a pass still fails.
        envelope["report"]["final_status"] = "VERIFIED PASS"
        self.assertTrue(run.validate_run(envelope))

    def test_any_recorded_dispute_blocks_verified_pass_whatever_the_outcome(self):
        problem = "blocks VERIFIED PASS until"
        self.report["final_status"] = "VERIFIED PASS"
        self.assertEqual(self.errors(review(outcome="UNABLE_TO_VERIFY")), [])
        needs_manual = [finding_review(disposition="NEEDS_MANUAL")]
        self.assertEqual(self.errors(review(outcome="UNABLE_TO_VERIFY", finding_reviews=needs_manual)), [])
        self.assertProblem(review(outcome="UNABLE_TO_VERIFY", disagreements=[disagreement()]), problem)
        for disposition in ("DISPUTE_EVIDENCE", "DISPUTE_CRITERION", "DISPUTE_SEVERITY"):
            with self.subTest(disposition=disposition):
                self.report["final_status"] = "VERIFIED PASS"
                value = review(outcome="UNABLE_TO_VERIFY", finding_reviews=[finding_review(disposition=disposition)])
                self.assertProblem(value, problem)
                self.report["final_status"] = "INCOMPLETE"
                self.assertEqual(self.errors(value), [])

    def test_malformed_blocks_are_reported_without_a_crash(self):
        for value in ({}, [], "AGREE", 4, True):
            with self.subTest(value=value):
                self.assertTrue(self.errors(value))
        for key in sorted(roundtable.ROUNDTABLE_KEYS):
            for bad in (None, 4, [None], {"x": 1}):
                with self.subTest(key=key, value=bad):
                    self.assertTrue(self.errors(review(**{key: bad})))
            value = review()
            del value[key]
            self.assertProblem(value, key)
        self.assertProblem(review(extra=1), "unknown properties")
        self.assertProblem(review(summary="a\u202eb"), "roundtable.summary")

    def test_schema_and_validator_agree_on_shape_and_vocabulary(self):
        schema = json.loads((SKILL / "schemas" / "dravux-run.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("roundtable", schema["required"])
        node = schema["$defs"]["roundtable"]
        fields = node["properties"]
        for keys, item in (
            (roundtable.ROUNDTABLE_KEYS, node),
            (roundtable.REVIEWER_KEYS, fields["reviewer"]),
            (roundtable.INDEPENDENCE_KEYS, fields["independence"]),
            (roundtable.FINDING_REVIEW_KEYS, fields["finding_reviews"]["items"]),
            (roundtable.DISAGREEMENT_KEYS, fields["disagreements"]["items"]),
        ):
            self.assertEqual(set(item["required"]), keys)
            self.assertEqual(set(item["properties"]), keys)
            self.assertFalse(item["additionalProperties"])
        for choices, item in (
            (roundtable.OUTCOMES, fields["outcome"]),
            (roundtable.EVIDENCE_ACCESS, fields["independence"]["properties"]["evidence_access"]),
            (roundtable.DISPOSITIONS, fields["finding_reviews"]["items"]["properties"]["disposition"]),
            (roundtable.TOPICS, fields["disagreements"]["items"]["properties"]["topic"]),
        ):
            self.assertEqual(set(item["enum"]), choices)


class RoundtableReceiptTests(unittest.TestCase):
    def receipt(self, envelope):
        result = subprocess.run(
            [sys.executable, "-B", str(SKILL / "scripts" / "dravux_run.py"), "validate", "-"],
            input=json.dumps(envelope), capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_receipt_always_has_a_roundtable_line(self):
        envelope = template()
        self.assertIn(ABSENT, self.receipt(envelope))
        envelope["roundtable"] = None
        self.assertIn(ABSENT, self.receipt(envelope))
        envelope["roundtable"] = review()
        self.assertIn("Roundtable: AGREE by Other provider/other-model (cross-family, SAME_ARTIFACTS)", self.receipt(envelope))
        envelope["roundtable"]["independence"]["same_model_family"] = True
        self.assertIn("(same model family, SAME_ARTIFACTS)", self.receipt(envelope))

    def test_receipt_prints_every_disagreement_on_one_line(self):
        envelope = template()
        envelope["roundtable"] = review(outcome="PARTIAL_DISAGREE", disagreements=[disagreement(), disagreement(topic="WCAG_MAPPING")])
        text = self.receipt(envelope)
        lines = [line for line in text.splitlines() if line.startswith("Roundtable disagreement: ")]
        self.assertEqual(len(lines), 2)
        self.assertIn("VERDICT on whole report: primary says The page passes. | reviewer says One state was not tested.", lines[0])


if __name__ == "__main__":
    unittest.main()
