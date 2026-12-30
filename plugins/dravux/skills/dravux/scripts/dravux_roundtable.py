"""Validate and describe a Roundtable: one independent review of a finished Dravux run.

A Roundtable is a second opinion from another session. It is never manual evidence, so agreement
can confirm a result but can never upgrade one.
"""

import sys
from collections import Counter
from typing import Any, Dict, List

sys.dont_write_bytecode = True

from dravux_contract import (  # noqa: E402
    _is_nonempty_string,
    _is_string_member,
    _parse_rfc3339_datetime,
    _quoted,
    _reject_unknown,
    _require_keys,
    _session_key,
    _validate_session_id,
)
from dravux_versions import ROUNDTABLE_REVIEW_VERSION  # noqa: E402


ROUNDTABLE_KEYS = {
    "review_version",
    "reviewer",
    "reviewed_at",
    "independence",
    "outcome",
    "finding_reviews",
    "disagreements",
    "summary",
}
REVIEWER_KEYS = {"provider", "model", "surface", "session_id"}
INDEPENDENCE_KEYS = {"separate_session", "same_model_family", "evidence_access"}
FINDING_REVIEW_KEYS = {"finding_id", "disposition", "note"}
DISAGREEMENT_KEYS = {"finding_id", "topic", "primary_claim", "reviewer_claim", "resolution_needed"}
EVIDENCE_ACCESS = {"SAME_ARTIFACTS", "INDEPENDENT_RECAPTURE"}
OUTCOMES = {"AGREE", "DISAGREE", "PARTIAL_DISAGREE", "UNABLE_TO_VERIFY"}
DISAGREEING_OUTCOMES = {"DISAGREE", "PARTIAL_DISAGREE"}
DISPOSITIONS = {"CONCUR", "DISPUTE_EVIDENCE", "DISPUTE_CRITERION", "DISPUTE_SEVERITY", "NEEDS_MANUAL"}
TOPICS = {
    "VERDICT",
    "FINDING_VALIDITY",
    "CLASSIFICATION",
    "WCAG_MAPPING",
    "SCOPE_COMPLETENESS",
    "EVIDENCE_SUFFICIENCY",
    "MISSING_FINDING",
}


def _object(value: Any, keys: set, label: str, errors: List[str]) -> Dict[str, Any]:
    _require_keys(value, keys, label, errors)
    _reject_unknown(value, keys, label, errors)
    return value if isinstance(value, dict) else {}


def _objects(value: Any, keys: set, label: str, errors: List[str]) -> List[Dict[str, Any]]:
    if not isinstance(value, list):
        errors.append(f"{label} must be an array")
        return []
    return [_object(item, keys, f"{label}[{index}]", errors) for index, item in enumerate(value)]


def _require_text(value: Dict[str, Any], keys: Any, label: str, errors: List[str]) -> None:
    for key in keys:
        if key in value and not _is_nonempty_string(value[key]):
            errors.append(f"{label}.{key} must be a non-empty string")


def _require_choice(value: Dict[str, Any], key: str, choices: set, label: str, errors: List[str]) -> None:
    if key in value and not _is_string_member(value[key], choices):
        errors.append(f"{label}.{key} must be one of: " + ", ".join(sorted(choices)))


def _manual_testers(report: Dict[str, Any]) -> set:
    logs = [report.get("evidence_log")]
    findings = report.get("findings") if isinstance(report.get("findings"), list) else []
    logs.extend(finding.get("evidence") for finding in findings if isinstance(finding, dict))
    return {
        item["tester"].strip().casefold()
        for log in logs
        if isinstance(log, list)
        for item in log
        if isinstance(item, dict) and isinstance(item.get("tester"), str)
    }


def validate_roundtable(roundtable: Any, preflight: Dict[str, Any], report: Dict[str, Any]) -> List[str]:
    """Return every contract violation in one non-null run.roundtable block."""
    errors: List[str] = []
    review = _object(roundtable, ROUNDTABLE_KEYS, "roundtable", errors)
    if not review:
        return errors
    if review.get("review_version") != ROUNDTABLE_REVIEW_VERSION:
        errors.append(f"roundtable.review_version must be {ROUNDTABLE_REVIEW_VERSION}")
    _require_text(review, ("summary",), "roundtable", errors)
    _require_choice(review, "outcome", OUTCOMES, "roundtable", errors)

    reviewer = _object(review.get("reviewer"), REVIEWER_KEYS, "roundtable.reviewer", errors)
    _require_text(reviewer, sorted(REVIEWER_KEYS), "roundtable.reviewer", errors)
    surface = preflight.get("surface") if isinstance(preflight.get("surface"), dict) else {}
    session = reviewer.get("session_id")
    _validate_session_id(session, "roundtable.reviewer.session_id", errors)
    # Session IDs are opaque and case-sensitive, but a look-alike can never turn one session into two.
    if "session_id" in surface and _session_key(surface["session_id"]) == _session_key(session):
        errors.append("roundtable.reviewer.session_id must differ from preflight.surface.session_id")

    independence = _object(review.get("independence"), INDEPENDENCE_KEYS, "roundtable.independence", errors)
    if independence.get("separate_session") is not True:
        errors.append("roundtable.independence.separate_session must be true")
    if not isinstance(independence.get("same_model_family"), bool):
        errors.append("roundtable.independence.same_model_family must be boolean")
    _require_choice(independence, "evidence_access", EVIDENCE_ACCESS, "roundtable.independence", errors)

    reviewed_at = _parse_rfc3339_datetime(review.get("reviewed_at"))
    run = report.get("run") if isinstance(report.get("run"), dict) else {}
    completed_at = _parse_rfc3339_datetime(run.get("completed_at"))
    if reviewed_at is None:
        errors.append("roundtable.reviewed_at must be an RFC 3339 date-time with timezone")
    elif completed_at is not None and reviewed_at < completed_at:
        errors.append("roundtable.reviewed_at must not be earlier than report.run.completed_at")

    finding_reviews = _objects(
        review.get("finding_reviews"), FINDING_REVIEW_KEYS, "roundtable.finding_reviews", errors
    )
    for index, item in enumerate(finding_reviews):
        label = f"roundtable.finding_reviews[{index}]"
        _require_text(item, ("finding_id", "note"), label, errors)
        _require_choice(item, "disposition", DISPOSITIONS, label, errors)
    disagreements = _objects(review.get("disagreements"), DISAGREEMENT_KEYS, "roundtable.disagreements", errors)
    for index, item in enumerate(disagreements):
        label = f"roundtable.disagreements[{index}]"
        _require_text(item, ("primary_claim", "reviewer_claim", "resolution_needed"), label, errors)
        _require_choice(item, "topic", TOPICS, label, errors)
        if item.get("finding_id") is not None and not _is_nonempty_string(item["finding_id"]):
            errors.append(f"{label}.finding_id must be null or a non-empty string")

    findings = report.get("findings") if isinstance(report.get("findings"), list) else []
    known = {
        item["finding_id"] for item in findings if isinstance(item, dict) and isinstance(item.get("finding_id"), str)
    }
    reviewed = [item["finding_id"] for item in finding_reviews if isinstance(item.get("finding_id"), str)]
    cited = reviewed + [item["finding_id"] for item in disagreements if isinstance(item.get("finding_id"), str)]
    phantoms = sorted(set(cited) - known)
    if phantoms:
        errors.append(
            "roundtable cites finding IDs that are not in report.findings: " + ", ".join(map(_quoted, phantoms))
        )
    repeated = sorted(item for item, count in Counter(reviewed).items() if count > 1)
    if repeated:
        errors.append("roundtable.finding_reviews reviews a finding twice: " + ", ".join(map(_quoted, repeated)))

    outcome = review.get("outcome")
    disputes = [item for item in finding_reviews if str(item.get("disposition")).startswith("DISPUTE_")]
    if outcome == "AGREE":
        if disagreements:
            errors.append("roundtable AGREE cannot list disagreements")
        if disputes:
            errors.append("roundtable AGREE cannot carry a DISPUTE_ disposition")
    disagrees = _is_string_member(outcome, DISAGREEING_OUTCOMES)
    if disagrees and not disagreements:
        errors.append(f"roundtable {outcome} requires at least one disagreement")
    if report.get("final_status") == "VERIFIED PASS" and (disagrees or disagreements or disputes):
        cause = outcome if disagrees else "disagreement or DISPUTE_ disposition"
        errors.append(f"roundtable {cause} blocks VERIFIED PASS until the disagreement is resolved")

    # A model reviewing the run cannot also be the person who performed its manual checks.
    names = {
        reviewer[key].strip().casefold()
        for key in ("provider", "model", "session_id")
        if isinstance(reviewer.get(key), str)
    }
    if names & _manual_testers(report):
        errors.append("a MANUAL_OBSERVATION tester cannot be the Roundtable reviewer; peer review is not manual evidence")
    return errors


def roundtable_receipt(roundtable: Any) -> Any:
    """The validated facts a receipt discloses, or None when no Roundtable was recorded."""
    if roundtable is None:
        return None
    return {
        "outcome": roundtable["outcome"],
        "reviewer": f"{roundtable['reviewer']['provider']}/{roundtable['reviewer']['model']}",
        "same_model_family": roundtable["independence"]["same_model_family"],
        "evidence_access": roundtable["independence"]["evidence_access"],
        "summary": roundtable["summary"],
        "disagreements": roundtable["disagreements"],
    }


def roundtable_lines(receipt: Any) -> List[str]:
    """Unescaped receipt lines. The caller escapes each one before printing it."""
    if receipt is None:
        return ["Roundtable: none recorded (optional independent review)"]
    family = "same model family" if receipt["same_model_family"] else "cross-family"
    lines = [f"Roundtable: {receipt['outcome']} by {receipt['reviewer']} ({family}, {receipt['evidence_access']})"]
    for item in receipt["disagreements"]:
        subject = item["finding_id"] or "whole report"
        lines.append(
            f"Roundtable disagreement: {item['topic']} on {subject}: primary says {item['primary_claim']} | "
            f"reviewer says {item['reviewer_claim']} | needed: {item['resolution_needed']}"
        )
    return lines
