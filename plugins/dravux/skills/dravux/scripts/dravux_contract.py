#!/usr/bin/env python3
"""Validate Dravux reports with Python's standard library."""

import argparse
from collections import Counter
import datetime
import json
import math
import re
import sys
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Any, Collection, Dict, List

# The skill tree must stay exactly as the release manifest recorded it: never leave bytecode in it.
sys.dont_write_bytecode = True

from dravux_versions import (  # noqa: E402
    MANUAL_CHECK_LABELS,
    MANUAL_CHECK_MINIMUMS,
    REPORT_CONTRACT_VERSION,
    is_manual_check_id,
)


AUTOMATED_RESULTS = {"PASS", "FAIL", "ERROR"}
CONTRACT_VERSION = REPORT_CONTRACT_VERSION
FINAL_STATUSES = {"VERIFIED PASS", "VERIFIED FAIL", "INCOMPLETE", "NOT APPLICABLE"}
INPUT_TYPES = {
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
}
CLASSIFICATIONS = {"NORMATIVE", "ADVISORY"}
SEVERITIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"}
CONFIDENCE = {"HIGH", "MEDIUM", "LOW"}
FINDING_STATUSES = {"OPEN", "REPAIRED", "VERIFIED"}
EVIDENCE_TYPES = {
    "DOM",
    "SOURCE",
    "SCREENSHOT",
    "TOOL_OUTPUT",
    "COMMAND_OUTPUT",
    "MANUAL_OBSERVATION",
    "DOCUMENT_STRUCTURE",
}

MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_JSON_DEPTH = 64
MAX_JSON_CONTAINER_ITEMS = 10_000
MAX_JSON_AGGREGATE_ITEMS = 100_000
MAX_JSON_STRING_CHARACTERS = 256 * 1024
MAX_JSON_NUMBER_CHARACTERS = 128
MAX_JSON_STRUCTURAL_TOKENS = 300_000

# MANUAL_CHECK_MINIMUMS names the checks each input type needs. This floor also covers input types
# without a named set (GITHUB_ARTIFACT) and reports that waive every named check: automation alone
# can never earn VERIFIED PASS.
MINIMUM_BASELINE_MANUAL_CHECKS = 1

# scope.conformance_target -> the WCAG levels that may be filed as NORMATIVE failures.
CONFORMANCE_TARGETS = {
    "WCAG22-A": frozenset({"A"}),
    "WCAG22-AA": frozenset({"A", "AA"}),
    "WCAG22-AAA": frozenset({"A", "AA", "AAA"}),
}
DEFAULT_CONFORMANCE_TARGET = "WCAG22-AA"
WCAG_LEVELS = {"A", "AA", "AAA"}

REPORT_REQUIRED = {
    "contract_version",
    "audit_id",
    "target",
    "scope",
    "automated_result",
    "final_status",
    "findings",
    "errors",
    "evidence_log",
    "run",
}
FINDING_REQUIRED = {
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

REPORT_ALLOWED = REPORT_REQUIRED | {"$schema"}
TARGET_KEYS = {"name", "state", "location", "input_type"}
SCOPE_REQUIRED = {"included", "excluded", "required_manual_checks", "manual_checks_completed", "applicability_reason"}
SCOPE_KEYS = SCOPE_REQUIRED | {"conformance_target"}
STANDARD_REQUIRED = {"name", "version", "success_criterion", "url"}
STANDARD_KEYS = STANDARD_REQUIRED | {"level"}
SOURCE_KEYS = {"title", "url"}
EVIDENCE_REQUIRED = {"type", "description", "locator"}
MANUAL_OBSERVATION_METADATA = {"tester", "environment", "viewport", "result"}
MANUAL_OBSERVATION_RESULTS = {"PASS", "FAIL", "INCONCLUSIVE"}
MANUAL_OBSERVATION_KEYS = {"manual_check_id"} | MANUAL_OBSERVATION_METADATA
EVIDENCE_ALLOWED = EVIDENCE_REQUIRED | MANUAL_OBSERVATION_KEYS
ERROR_KEYS = {"code", "message", "stage"}
RUN_KEYS = {"started_at", "completed_at", "tooling", "environment"}

SEMVER_PATTERN = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
ID_PATTERN = re.compile(r"^DRV-[A-Z0-9][A-Z0-9._-]*$")
DATE_TIME_PATTERN = re.compile(
    r"^(?P<base>[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(?:\.(?P<fraction>[0-9]+))?(?P<zone>[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$"
)
# All 86 active WCAG 2.2 success criteria: official name | W3C anchor | level | version introduced.
_WCAG_22_TABLE = """
1.1.1 Non-text Content|non-text-content|A|2.0
1.2.1 Audio-only and Video-only (Prerecorded)|audio-only-and-video-only-prerecorded|A|2.0
1.2.2 Captions (Prerecorded)|captions-prerecorded|A|2.0
1.2.3 Audio Description or Media Alternative (Prerecorded)|audio-description-or-media-alternative-prerecorded|A|2.0
1.2.4 Captions (Live)|captions-live|AA|2.0
1.2.5 Audio Description (Prerecorded)|audio-description-prerecorded|AA|2.0
1.2.6 Sign Language (Prerecorded)|sign-language-prerecorded|AAA|2.0
1.2.7 Extended Audio Description (Prerecorded)|extended-audio-description-prerecorded|AAA|2.0
1.2.8 Media Alternative (Prerecorded)|media-alternative-prerecorded|AAA|2.0
1.2.9 Audio-only (Live)|audio-only-live|AAA|2.0
1.3.1 Info and Relationships|info-and-relationships|A|2.0
1.3.2 Meaningful Sequence|meaningful-sequence|A|2.0
1.3.3 Sensory Characteristics|sensory-characteristics|A|2.0
1.3.4 Orientation|orientation|AA|2.1
1.3.5 Identify Input Purpose|identify-input-purpose|AA|2.1
1.3.6 Identify Purpose|identify-purpose|AAA|2.1
1.4.1 Use of Color|use-of-color|A|2.0
1.4.2 Audio Control|audio-control|A|2.0
1.4.3 Contrast (Minimum)|contrast-minimum|AA|2.0
1.4.4 Resize Text|resize-text|AA|2.0
1.4.5 Images of Text|images-of-text|AA|2.0
1.4.6 Contrast (Enhanced)|contrast-enhanced|AAA|2.0
1.4.7 Low or No Background Audio|low-or-no-background-audio|AAA|2.0
1.4.8 Visual Presentation|visual-presentation|AAA|2.0
1.4.9 Images of Text (No Exception)|images-of-text-no-exception|AAA|2.0
1.4.10 Reflow|reflow|AA|2.1
1.4.11 Non-text Contrast|non-text-contrast|AA|2.1
1.4.12 Text Spacing|text-spacing|AA|2.1
1.4.13 Content on Hover or Focus|content-on-hover-or-focus|AA|2.1
2.1.1 Keyboard|keyboard|A|2.0
2.1.2 No Keyboard Trap|no-keyboard-trap|A|2.0
2.1.3 Keyboard (No Exception)|keyboard-no-exception|AAA|2.0
2.1.4 Character Key Shortcuts|character-key-shortcuts|A|2.1
2.2.1 Timing Adjustable|timing-adjustable|A|2.0
2.2.2 Pause, Stop, Hide|pause-stop-hide|A|2.0
2.2.3 No Timing|no-timing|AAA|2.0
2.2.4 Interruptions|interruptions|AAA|2.0
2.2.5 Re-authenticating|re-authenticating|AAA|2.0
2.2.6 Timeouts|timeouts|AAA|2.1
2.3.1 Three Flashes or Below Threshold|three-flashes-or-below-threshold|A|2.0
2.3.2 Three Flashes|three-flashes|AAA|2.0
2.3.3 Animation from Interactions|animation-from-interactions|AAA|2.1
2.4.1 Bypass Blocks|bypass-blocks|A|2.0
2.4.2 Page Titled|page-titled|A|2.0
2.4.3 Focus Order|focus-order|A|2.0
2.4.4 Link Purpose (In Context)|link-purpose-in-context|A|2.0
2.4.5 Multiple Ways|multiple-ways|AA|2.0
2.4.6 Headings and Labels|headings-and-labels|AA|2.0
2.4.7 Focus Visible|focus-visible|AA|2.0
2.4.8 Location|location|AAA|2.0
2.4.9 Link Purpose (Link Only)|link-purpose-link-only|AAA|2.0
2.4.10 Section Headings|section-headings|AAA|2.0
2.4.11 Focus Not Obscured (Minimum)|focus-not-obscured-minimum|AA|2.2
2.4.12 Focus Not Obscured (Enhanced)|focus-not-obscured-enhanced|AAA|2.2
2.4.13 Focus Appearance|focus-appearance|AAA|2.2
2.5.1 Pointer Gestures|pointer-gestures|A|2.1
2.5.2 Pointer Cancellation|pointer-cancellation|A|2.1
2.5.3 Label in Name|label-in-name|A|2.1
2.5.4 Motion Actuation|motion-actuation|A|2.1
2.5.5 Target Size (Enhanced)|target-size-enhanced|AAA|2.1
2.5.6 Concurrent Input Mechanisms|concurrent-input-mechanisms|AAA|2.1
2.5.7 Dragging Movements|dragging-movements|AA|2.2
2.5.8 Target Size (Minimum)|target-size-minimum|AA|2.2
3.1.1 Language of Page|language-of-page|A|2.0
3.1.2 Language of Parts|language-of-parts|AA|2.0
3.1.3 Unusual Words|unusual-words|AAA|2.0
3.1.4 Abbreviations|abbreviations|AAA|2.0
3.1.5 Reading Level|reading-level|AAA|2.0
3.1.6 Pronunciation|pronunciation|AAA|2.0
3.2.1 On Focus|on-focus|A|2.0
3.2.2 On Input|on-input|A|2.0
3.2.3 Consistent Navigation|consistent-navigation|AA|2.0
3.2.4 Consistent Identification|consistent-identification|AA|2.0
3.2.5 Change on Request|change-on-request|AAA|2.0
3.2.6 Consistent Help|consistent-help|A|2.2
3.3.1 Error Identification|error-identification|A|2.0
3.3.2 Labels or Instructions|labels-or-instructions|A|2.0
3.3.3 Error Suggestion|error-suggestion|AA|2.0
3.3.4 Error Prevention (Legal, Financial, Data)|error-prevention-legal-financial-data|AA|2.0
3.3.5 Help|help|AAA|2.0
3.3.6 Error Prevention (All)|error-prevention-all|AAA|2.0
3.3.7 Redundant Entry|redundant-entry|A|2.2
3.3.8 Accessible Authentication (Minimum)|accessible-authentication-minimum|AA|2.2
3.3.9 Accessible Authentication (Enhanced)|accessible-authentication-enhanced|AAA|2.2
4.1.2 Name, Role, Value|name-role-value|A|2.0
4.1.3 Status Messages|status-messages|AA|2.1
"""
SUPPORTED_WCAG_22_CRITERIA = {
    name: {"fragment": fragment, "level": level, "version_added": version_added}
    for name, fragment, level, version_added in (line.split("|") for line in _WCAG_22_TABLE.split("\n") if line)
}
_LEVEL_BY_NUMBER = {name.split(" ", 1)[0]: entry["level"] for name, entry in SUPPORTED_WCAG_22_CRITERIA.items()}
_CITED_NUMBER = re.compile(
    r"(?:WCAG ?(?:2\.[0-2] )?)?(?:SC |Success Criterion )?([1-4]\.[1-5]\.[0-9]{1,2})(?!\.?[0-9])", re.IGNORECASE
)
OBSOLETE_PARSING_DIAGNOSTIC = (
    "4.1.1 Parsing is obsolete and was removed in WCAG 2.2; report duplicate-ID or broken-ARIA failures "
    "under 1.3.1 Info and Relationships or 4.1.2 Name, Role, Value"
)
WCAG_NAME = "Web Content Accessibility Guidelines"
WCAG_VERSION = "2.2"
URL_HOST_PATTERN = re.compile(r"^[A-Za-z0-9.-]+$")


def _quoted(value: Any) -> str:
    """Render untrusted text as a single-line ASCII JSON literal for a diagnostic.

    Error messages quote attacker-authored key names and list items. Escaping every control
    character and non-ASCII codepoint keeps a hostile value from forging an extra line in the
    validator's own output or reordering the line it sits on.
    """
    return json.dumps(str(value))


def _reject_unknown(obj: Any, allowed: set, label: str, errors: List[str]) -> None:
    if not isinstance(obj, dict):
        return
    unknown = sorted(set(obj) - allowed)
    if unknown:
        errors.append(f"{label} contains unknown properties: {', '.join(_quoted(key) for key in unknown)}")


def _parse_rfc3339_datetime(value: Any):
    if not isinstance(value, str):
        return None
    match = DATE_TIME_PATTERN.fullmatch(value)
    if not match:
        return None
    fraction = match.group("fraction")
    normalized_fraction = f".{fraction[:6].ljust(6, '0')}" if fraction else ""
    zone = "+00:00" if match.group("zone") in "Zz" else match.group("zone")
    candidate = f"{match.group('base')}{normalized_fraction}{zone}"
    try:
        return datetime.datetime.fromisoformat(candidate)
    except ValueError:
        return None


def _is_rfc3339_datetime(value: Any) -> bool:
    return _parse_rfc3339_datetime(value) is not None


def _is_absolute_url(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip() or any(ch.isspace() for ch in value):
        return False
    try:
        parsed = urllib.parse.urlparse(value)
        _ = parsed.hostname
        _ = parsed.port
    except ValueError:
        return False
    return (
        value.startswith(("http://", "https://"))
        and parsed.scheme in {"http", "https"}
        and bool(parsed.netloc)
        and bool(parsed.hostname)
        and bool(URL_HOST_PATTERN.fullmatch(parsed.hostname or ""))
        and parsed.username is None
        and parsed.password is None
    )


def _is_wcag_22_criterion_url(value: Any) -> bool:
    if not _is_absolute_url(value):
        return False
    parsed = urllib.parse.urlparse(value)
    return (
        value.startswith("https://")
        and parsed.scheme == "https"
        and parsed.netloc == "www.w3.org"
        and parsed.port is None
        and parsed.path == "/TR/WCAG22/"
        and not parsed.query
        and bool(parsed.fragment)
    )


def _is_w3c_url(value: Any) -> bool:
    if not _is_absolute_url(value):
        return False
    parsed = urllib.parse.urlparse(value)
    return (
        value.startswith("https://")
        and parsed.scheme == "https"
        and parsed.port is None
        and bool(parsed.path)
        and (parsed.netloc == "w3.org" or parsed.netloc.endswith(".w3.org"))
    )


def _string_set(value: Any) -> set:
    if not isinstance(value, list):
        return set()
    return {item for item in value if isinstance(item, str)}


def _reject_duplicates(value: Any, label: str, errors: List[str]) -> None:
    if not isinstance(value, list):
        return
    strings = [item for item in value if isinstance(item, str)]
    duplicates = sorted(item for item, count in Counter(strings).items() if count > 1)
    if duplicates:
        errors.append(f"{label} contains duplicate entries: {', '.join(_quoted(item) for item in duplicates)}")


# Keep the existing line-break bans as well as C1 and directional controls.
_FORBIDDEN_CODEPOINTS = frozenset(
    list(range(0x20)) + list(range(0x7F, 0xA0))
    + list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A))
    + [0x061C, 0x200E, 0x200F, 0x2028, 0x2029]
)
_SURROGATE_PATTERN = re.compile(r"[\ud800-\udfff]")


def _validate_text_controls(value: Any, label: str, errors: List[str]) -> None:
    if isinstance(value, str):
        for character in value:
            if ord(character) in _FORBIDDEN_CODEPOINTS:
                errors.append(f"{label} contains forbidden control U+{ord(character):04X}")
                break
    elif isinstance(value, dict):
        for key, item in value.items():
            field = key if isinstance(key, str) and (key.isidentifier() or key == "$schema") else f"[{_quoted(key)}]"
            _validate_text_controls(item, f"{label}.{field}" if label else field, errors)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _validate_text_controls(item, f"{label}[{index}]", errors)


# Code points that render as nothing yet are not classed as spaces or format characters.
_BLANK_CODEPOINTS = frozenset({0x115F, 0x1160, 0x2800, 0x3164, 0xFFA0})


def _is_visible(ch: str) -> bool:
    category = unicodedata.category(ch)
    return category[0] not in "ZCM" and ord(ch) not in _BLANK_CODEPOINTS


def _is_nonempty_string(value: Any) -> bool:
    # str.strip() keeps U+200B, U+FEFF and U+2800, so an invisible-only string would count as text.
    if not isinstance(value, str) or not any(_is_visible(ch) for ch in value):
        return False
    return not _SURROGATE_PATTERN.search(value) and not any(ord(ch) in _FORBIDDEN_CODEPOINTS for ch in value)


def _validate_session_id(value: Any, label: str, errors: List[str]) -> None:
    """Refuse every space, control, format, and blank character, wherever it sits in the ID."""
    if isinstance(value, str) and any(
        unicodedata.category(ch)[0] in "ZC" or ord(ch) in _BLANK_CODEPOINTS for ch in value
    ):
        errors.append(f"{label} must not contain a space or an invisible character")


def _session_key(value: Any) -> Any:
    """What two session IDs are compared by: compatibility forms folded, hidden characters and marks dropped."""
    if not isinstance(value, str):
        return value
    return "".join(ch for ch in unicodedata.normalize("NFKC", value) if _is_visible(ch))


def _is_string_member(value: Any, allowed: Collection[str]) -> bool:
    return isinstance(value, str) and value in allowed


def _require_keys(obj: Any, required: set, label: str, errors: List[str]) -> None:
    if not isinstance(obj, dict):
        errors.append(f"{label} must be an object")
        return
    missing = sorted(required - set(obj))
    if missing:
        errors.append(f"{label} missing required fields: {', '.join(missing)}")


def _validate_string_list(value: Any, label: str, errors: List[str], minimum: int = 0) -> None:
    if not isinstance(value, list):
        errors.append(f"{label} must be an array")
        return
    if len(value) < minimum:
        errors.append(f"{label} must contain at least {minimum} item(s)")
    for index, item in enumerate(value):
        if not _is_nonempty_string(item):
            errors.append(f"{label}[{index}] must be a non-empty string")


def _validate_evidence(value: Any, label: str, errors: List[str], minimum: int = 1) -> None:
    if not isinstance(value, list):
        errors.append(f"{label} must be an array")
        return
    if len(value) < minimum:
        errors.append(f"{label} must contain at least {minimum} item(s)")
    for index, item in enumerate(value):
        item_label = f"{label}[{index}]"
        _require_keys(item, EVIDENCE_REQUIRED, item_label, errors)
        _reject_unknown(item, EVIDENCE_ALLOWED, item_label, errors)
        if not isinstance(item, dict):
            continue
        if not _is_string_member(item.get("type"), EVIDENCE_TYPES):
            errors.append(f"{item_label}.type is invalid")
        for key in ("description", "locator"):
            if not _is_nonempty_string(item.get(key)):
                errors.append(f"{item_label}.{key} must be a non-empty string")
        if item.get("type") == "MANUAL_OBSERVATION":
            if not _is_nonempty_string(item.get("manual_check_id")):
                errors.append(f"{item_label}.manual_check_id is required for MANUAL_OBSERVATION evidence")
            for key in ("tester", "environment", "viewport"):
                if key in item and not _is_nonempty_string(item[key]):
                    errors.append(f"{item_label}.{key} must be a non-empty string when present")
            if "result" in item and not _is_string_member(item["result"], MANUAL_OBSERVATION_RESULTS):
                errors.append(f"{item_label}.result must be PASS, FAIL, or INCONCLUSIVE when present")
        else:
            for key in sorted(MANUAL_OBSERVATION_KEYS & set(item)):
                errors.append(f"{item_label}.{key} is allowed only for MANUAL_OBSERVATION evidence")


def _validate_manual_check_ids(value: Any, label: str, errors: List[str]) -> None:
    """Free-text check names once let any invented label satisfy the manual gate; only known IDs count."""
    unknown = sorted(item for item in _string_set(value) if not is_manual_check_id(item))
    if unknown:
        errors.append(
            f"{label} contains unknown manual check IDs: {', '.join(_quoted(item) for item in unknown)}; "
            "use a canonical ID from references/manual-checks.md or custom:<slug>"
        )


def waived_manual_checks(scope: Any) -> set:
    """Canonical checks that scope.excluded waives as '<check-id>: <reason>'. A bare ID waives nothing."""
    waived = set()
    for entry in _string_set(scope.get("excluded")) if isinstance(scope, dict) else set():
        check, _, reason = entry.partition(": ")
        if check in MANUAL_CHECK_LABELS and _is_nonempty_string(reason):
            waived.add(check)
    return waived


def _cited_number(standard: Any) -> str:
    """The WCAG criterion number a standard cites, however its name or criterion is spelled, or ''."""
    criterion = standard.get("success_criterion") if isinstance(standard, dict) else None
    if not isinstance(criterion, str):
        return ""
    match = _CITED_NUMBER.match(" ".join(re.findall(r"[\w.]+", unicodedata.normalize("NFKC", criterion))))
    return match.group(1) if match else ""


def _validate_wcag_citation(
    finding: Dict[str, Any], standard: Dict[str, Any], label: str, target: str, errors: List[str]
) -> None:
    """A WCAG 2.2 citation must name a real criterion, its anchor, and its level."""
    criterion = standard.get("success_criterion")
    supported = _is_string_member(criterion, SUPPORTED_WCAG_22_CRITERIA)
    if not supported:
        errors.append(f"{label}.standard.success_criterion must use a supported WCAG 2.2 criterion")
    url = standard.get("url")
    if _is_nonempty_string(url):
        if not _is_wcag_22_criterion_url(url):
            errors.append(f"{label}.standard.url must be a W3C WCAG 2.2 criterion URL")
        elif supported and urllib.parse.urlparse(url).fragment != SUPPORTED_WCAG_22_CRITERIA[criterion]["fragment"]:
            errors.append(f"{label}.standard.url fragment must match the declared WCAG criterion")
    if not supported:
        return
    level = SUPPORTED_WCAG_22_CRITERIA[criterion]["level"]
    if standard.get("level") != level:
        errors.append(f"{label}.standard.level must be {level} for {criterion}")
    if finding.get("classification") == "NORMATIVE" and level not in CONFORMANCE_TARGETS[target]:
        errors.append(
            f"{label}.classification must be ADVISORY: {criterion} is Level {level}, "
            f"above scope.conformance_target {target}"
        )


def _validate_finding(finding: Any, index: int, target: str, errors: List[str]) -> None:
    label = f"findings[{index}]"
    _require_keys(finding, FINDING_REQUIRED, label, errors)
    _reject_unknown(finding, FINDING_REQUIRED, label, errors)
    if not isinstance(finding, dict):
        return
    for key in ("finding_id", "target_and_state", "title", "user_impact", "recommended_repair"):
        if not _is_nonempty_string(finding.get(key)):
            errors.append(f"{label}.{key} must be a non-empty string")
    if _is_nonempty_string(finding.get("finding_id")) and not ID_PATTERN.match(finding["finding_id"]):
        errors.append(f"{label}.finding_id must match the DRV- uppercase ID pattern")
    if not _is_string_member(finding.get("input_type"), INPUT_TYPES):
        errors.append(f"{label}.input_type is invalid")
    if not _is_string_member(finding.get("classification"), CLASSIFICATIONS):
        errors.append(f"{label}.classification is invalid")
    if not _is_string_member(finding.get("severity"), SEVERITIES):
        errors.append(f"{label}.severity is invalid")
    if not _is_string_member(finding.get("confidence"), CONFIDENCE):
        errors.append(f"{label}.confidence is invalid")
    if not _is_string_member(finding.get("status"), FINDING_STATUSES):
        errors.append(f"{label}.status is invalid")
    if not isinstance(finding.get("manual_review_required"), bool):
        errors.append(f"{label}.manual_review_required must be boolean")

    standard = finding.get("standard")
    if finding.get("classification") == "NORMATIVE" and not isinstance(standard, dict):
        errors.append(f"{label}.standard is required for normative findings")
    if standard is not None:
        _require_keys(standard, STANDARD_REQUIRED, f"{label}.standard", errors)
        _reject_unknown(standard, STANDARD_KEYS, f"{label}.standard", errors)
        if isinstance(standard, dict):
            for key in ("name", "version", "success_criterion", "url"):
                if not _is_nonempty_string(standard.get(key)):
                    errors.append(f"{label}.standard.{key} must be a non-empty string")
            if "level" in standard and not _is_string_member(standard["level"], WCAG_LEVELS):
                errors.append(f"{label}.standard.level must be A, AA, or AAA")
            if _is_nonempty_string(standard.get("url")) and not _is_absolute_url(standard.get("url")):
                errors.append(f"{label}.standard.url must be an absolute HTTP(S) URL")
            normative = finding.get("classification") == "NORMATIVE"
            if normative:
                if standard.get("name") != WCAG_NAME:
                    errors.append(f"{label}.standard.name must identify WCAG for normative findings")
                if standard.get("version") != WCAG_VERSION:
                    errors.append(f"{label}.standard.version must be 2.2 for normative findings")
            if _cited_number(standard) == "4.1.1":
                errors.append(f"{label}.standard.success_criterion {OBSOLETE_PARSING_DIAGNOSTIC}")
            elif normative or (standard.get("name") == WCAG_NAME and standard.get("version") == WCAG_VERSION):
                _validate_wcag_citation(finding, standard, label, target, errors)

    source = finding.get("source")
    _require_keys(source, SOURCE_KEYS, f"{label}.source", errors)
    _reject_unknown(source, SOURCE_KEYS, f"{label}.source", errors)
    if isinstance(source, dict):
        for key in ("title", "url"):
            if not _is_nonempty_string(source.get(key)):
                errors.append(f"{label}.source.{key} must be a non-empty string")
        if _is_nonempty_string(source.get("url")) and not _is_absolute_url(source.get("url")):
            errors.append(f"{label}.source.url must be an absolute HTTP(S) URL")
        if (
            finding.get("classification") == "NORMATIVE"
            and _is_nonempty_string(source.get("url"))
            and not _is_w3c_url(source.get("url"))
        ):
            errors.append(f"{label}.source.url must use an authoritative W3C source for normative findings")

    _validate_evidence(finding.get("evidence"), f"{label}.evidence", errors)
    _validate_string_list(finding.get("reproduction_steps"), f"{label}.reproduction_steps", errors, 1)
    _validate_string_list(finding.get("verification_steps"), f"{label}.verification_steps", errors, 1)


def validate_report(report: Any) -> List[str]:
    """Return all contract violations. An empty list means valid."""
    errors: List[str] = []
    _require_keys(report, REPORT_REQUIRED, "report", errors)
    if not isinstance(report, dict):
        return errors
    _validate_text_controls(report, "", errors)
    _reject_unknown(report, REPORT_ALLOWED, "report", errors)
    if "$schema" in report and not _is_nonempty_string(report.get("$schema")):
        errors.append("report.$schema must be a non-empty string when present")

    for key in ("contract_version", "audit_id"):
        if not _is_nonempty_string(report.get(key)):
            errors.append(f"report.{key} must be a non-empty string")
    if _is_nonempty_string(report.get("contract_version")):
        if not SEMVER_PATTERN.match(report["contract_version"]):
            errors.append("report.contract_version must be a semantic version (MAJOR.MINOR.PATCH)")
        elif report["contract_version"] != CONTRACT_VERSION:
            errors.append(f"report.contract_version must be the supported version {CONTRACT_VERSION}")
    if _is_nonempty_string(report.get("audit_id")) and not ID_PATTERN.match(report["audit_id"]):
        errors.append("report.audit_id must match the DRV- uppercase ID pattern")

    target = report.get("target")
    _require_keys(target, TARGET_KEYS, "target", errors)
    _reject_unknown(target, TARGET_KEYS, "target", errors)
    if isinstance(target, dict):
        for key in ("name", "state", "location"):
            if not _is_nonempty_string(target.get(key)):
                errors.append(f"target.{key} must be a non-empty string")
        if not _is_string_member(target.get("input_type"), INPUT_TYPES):
            errors.append("target.input_type is invalid")

    scope = report.get("scope")
    _require_keys(scope, SCOPE_REQUIRED, "scope", errors)
    _reject_unknown(scope, SCOPE_KEYS, "scope", errors)
    conformance_target = DEFAULT_CONFORMANCE_TARGET
    if isinstance(scope, dict):
        if _is_string_member(scope.get("conformance_target", conformance_target), CONFORMANCE_TARGETS):
            conformance_target = scope.get("conformance_target", conformance_target)
        else:
            errors.append("scope.conformance_target must be one of: " + ", ".join(CONFORMANCE_TARGETS))
        _validate_string_list(scope.get("included"), "scope.included", errors, 1)
        _validate_string_list(scope.get("excluded"), "scope.excluded", errors)
        _validate_string_list(scope.get("required_manual_checks"), "scope.required_manual_checks", errors)
        _validate_string_list(scope.get("manual_checks_completed"), "scope.manual_checks_completed", errors)
        _reject_duplicates(scope.get("required_manual_checks"), "scope.required_manual_checks", errors)
        _reject_duplicates(scope.get("manual_checks_completed"), "scope.manual_checks_completed", errors)
        _validate_manual_check_ids(scope.get("required_manual_checks"), "scope.required_manual_checks", errors)
        reason = scope.get("applicability_reason")
        if reason is not None and not _is_nonempty_string(reason):
            errors.append("scope.applicability_reason must be null or a non-empty string without control characters")
        required = scope.get("required_manual_checks")
        completed = scope.get("manual_checks_completed")
        if isinstance(required, list) and isinstance(completed, list):
            unknown = sorted(_string_set(completed) - _string_set(required))
            if unknown:
                errors.append(
                    "scope.manual_checks_completed includes undeclared checks: "
                    + ", ".join(_quoted(item) for item in unknown)
                )

    automated = report.get("automated_result")
    final = report.get("final_status")
    if not _is_string_member(automated, AUTOMATED_RESULTS):
        errors.append("report.automated_result is invalid")
    if not _is_string_member(final, FINAL_STATUSES):
        errors.append("report.final_status is invalid")

    findings = report.get("findings")
    if not isinstance(findings, list):
        errors.append("report.findings must be an array")
        findings = []
    for index, finding in enumerate(findings):
        _validate_finding(finding, index, conformance_target, errors)

    ids = [f.get("finding_id") for f in findings if isinstance(f, dict) and _is_nonempty_string(f.get("finding_id"))]
    duplicates = sorted(item for item, count in Counter(ids).items() if count > 1)
    if duplicates:
        errors.append(f"finding IDs must be unique: {', '.join(_quoted(item) for item in duplicates)}")

    error_items = report.get("errors")
    if not isinstance(error_items, list):
        errors.append("report.errors must be an array")
        error_items = []
    for index, item in enumerate(error_items):
        label = f"errors[{index}]"
        _require_keys(item, ERROR_KEYS, label, errors)
        _reject_unknown(item, ERROR_KEYS, label, errors)
        if isinstance(item, dict):
            for key in ("code", "message", "stage"):
                if not _is_nonempty_string(item.get(key)):
                    errors.append(f"{label}.{key} must be a non-empty string")

    _validate_evidence(report.get("evidence_log"), "evidence_log", errors)

    manual_observations = [
        item
        for item in (report.get("evidence_log") if isinstance(report.get("evidence_log"), list) else [])
        if isinstance(item, dict) and item.get("type") == "MANUAL_OBSERVATION"
    ] + [
        item
        for finding in findings
        if isinstance(finding, dict) and isinstance(finding.get("evidence"), list)
        for item in finding["evidence"]
        if isinstance(item, dict) and item.get("type") == "MANUAL_OBSERVATION"
    ]
    required_manual = _string_set(scope.get("required_manual_checks")) if isinstance(scope, dict) else set()
    completed_manual = _string_set(scope.get("manual_checks_completed")) if isinstance(scope, dict) else set()
    bound_manual = {
        item.get("manual_check_id")
        for item in manual_observations
        if _is_nonempty_string(item.get("manual_check_id"))
    }
    for manual_id in sorted(bound_manual):
        if manual_id not in required_manual:
            errors.append(f"MANUAL_OBSERVATION manual_check_id is not declared: {_quoted(manual_id)}")
        if manual_id not in completed_manual:
            errors.append(f"MANUAL_OBSERVATION manual_check_id is not completed: {_quoted(manual_id)}")
    unbound_completed = sorted(completed_manual - bound_manual)
    if unbound_completed:
        errors.append(
            "each completed manual check requires matching MANUAL_OBSERVATION evidence: "
            + ", ".join(_quoted(item) for item in unbound_completed)
        )

    run = report.get("run")
    _require_keys(run, RUN_KEYS, "run", errors)
    _reject_unknown(run, RUN_KEYS, "run", errors)
    if isinstance(run, dict):
        for key in ("started_at", "completed_at", "environment"):
            if not _is_nonempty_string(run.get(key)):
                errors.append(f"run.{key} must be a non-empty string")
        for key in ("started_at", "completed_at"):
            if _is_nonempty_string(run.get(key)) and not _is_rfc3339_datetime(run[key]):
                errors.append(f"run.{key} must be an RFC 3339 date-time with timezone")
        started = _parse_rfc3339_datetime(run.get("started_at"))
        completed = _parse_rfc3339_datetime(run.get("completed_at"))
        if started is not None and completed is not None and completed < started:
            errors.append("run.completed_at must not be earlier than run.started_at")
        _validate_string_list(run.get("tooling"), "run.tooling", errors, 1)

    normative = [f for f in findings if isinstance(f, dict) and f.get("classification") == "NORMATIVE"]
    if automated == "FAIL" and not normative:
        errors.append("automated FAIL requires at least one normative finding")
    if automated == "PASS" and normative and final != "VERIFIED FAIL":
        errors.append(
            "automated PASS cannot contain normative findings unless final status is "
            "VERIFIED FAIL backed by completed manual evidence"
        )
    if automated == "FAIL" and not _is_string_member(final, {"VERIFIED FAIL", "INCOMPLETE"}):
        errors.append("automated FAIL can only map to VERIFIED FAIL or INCOMPLETE")
    if automated == "ERROR" and not error_items:
        errors.append("automated ERROR requires at least one structured error")
    if automated == "PASS" and error_items:
        errors.append("automated PASS cannot contain structured errors")
    if automated == "ERROR" and not _is_string_member(final, {"VERIFIED FAIL", "INCOMPLETE", "NOT APPLICABLE"}):
        errors.append("automated ERROR can only map to VERIFIED FAIL, INCOMPLETE, or NOT APPLICABLE")
    if isinstance(target, dict) and target.get("input_type") == "UNSUPPORTED":
        if automated != "ERROR":
            errors.append("UNSUPPORTED input requires automated ERROR")
        if final != "INCOMPLETE":
            errors.append("UNSUPPORTED input can only end INCOMPLETE")
    if final == "VERIFIED FAIL" and not normative:
        errors.append("VERIFIED FAIL requires reproducible normative evidence")
    if final == "VERIFIED FAIL" and not any(finding.get("status") == "OPEN" for finding in normative):
        errors.append("VERIFIED FAIL requires at least one OPEN normative finding")
    if final == "VERIFIED FAIL" and _is_string_member(automated, {"PASS", "ERROR"}):
        completed_checks = _string_set(scope.get("manual_checks_completed")) if isinstance(scope, dict) else set()
        manual_normative = [
            finding
            for finding in normative
            if finding.get("status") == "OPEN"
            and finding.get("manual_review_required") is True
            and any(
                isinstance(item, dict) and item.get("type") == "MANUAL_OBSERVATION"
                for item in (finding.get("evidence") if isinstance(finding.get("evidence"), list) else [])
            )
        ]
        if not completed_checks or not manual_normative:
            errors.append(
                "VERIFIED FAIL after automated PASS or ERROR requires a completed manual check "
                "and normative MANUAL_OBSERVATION evidence"
            )
    if final == "VERIFIED PASS":
        if automated != "PASS":
            errors.append("VERIFIED PASS requires automated PASS")
        if error_items:
            errors.append("VERIFIED PASS cannot contain errors")
        if normative:
            errors.append(
                "VERIFIED PASS cannot contain normative findings; preserve resolved history in a separate before report"
            )
        # Filing a real failure as advice must not buy a pass, whatever the standard is called.
        for index, finding in enumerate(findings):
            number = _cited_number(finding.get("standard")) if isinstance(finding, dict) else ""
            level = _LEVEL_BY_NUMBER.get(number)
            if level in CONFORMANCE_TARGETS[conformance_target] and finding.get("status") != "VERIFIED":
                errors.append(
                    "VERIFIED PASS cannot leave a WCAG failure inside scope.conformance_target unresolved: "
                    f"findings[{index}] cites {number} (Level {level}), and a failure inside the target must be NORMATIVE"
                )
        evidence_log = report.get("evidence_log")
        if not any(
            isinstance(item, dict)
            and _is_string_member(item.get("type"), EVIDENCE_TYPES - {"SCREENSHOT", "MANUAL_OBSERVATION"})
            for item in (evidence_log if isinstance(evidence_log, list) else [])
        ):
            errors.append(
                "VERIFIED PASS requires evidence_log to hold target evidence other than SCREENSHOT and MANUAL_OBSERVATION"
            )
        if any(item.get("result", "PASS") != "PASS" for item in manual_observations):
            errors.append("VERIFIED PASS cannot rest on a MANUAL_OBSERVATION whose result is not PASS")
        input_type = target.get("input_type") if isinstance(target, dict) else None
        if input_type == "SCREENSHOT":
            errors.append(
                "SCREENSHOT input cannot end VERIFIED PASS; a picture carries no DOM, keyboard, or "
                "assistive-technology evidence"
            )
        if isinstance(scope, dict):
            minimum = MANUAL_CHECK_MINIMUMS.get(input_type, frozenset()) if isinstance(input_type, str) else frozenset()
            undeclared = sorted(minimum - required_manual - waived_manual_checks(scope))
            if undeclared:
                errors.append(
                    f"VERIFIED PASS for {input_type} requires these manual checks, or a scope.excluded entry "
                    "'<check-id>: <reason>' for each one left out: " + ", ".join(undeclared)
                )
            required = _string_set(scope.get("required_manual_checks"))
            completed = _string_set(scope.get("manual_checks_completed"))
            pending = sorted(required - completed)
            if pending:
                errors.append(
                    "VERIFIED PASS requires completed manual checks: " + ", ".join(_quoted(item) for item in pending)
                )
            if len(required) < MINIMUM_BASELINE_MANUAL_CHECKS:
                errors.append(
                    "VERIFIED PASS requires at least "
                    f"{MINIMUM_BASELINE_MANUAL_CHECKS} declared manual check(s) in "
                    "scope.required_manual_checks; automation alone cannot verify a pass"
                )
    if final == "NOT APPLICABLE":
        reason = scope.get("applicability_reason") if isinstance(scope, dict) else None
        if not _is_nonempty_string(reason):
            errors.append("NOT APPLICABLE requires scope.applicability_reason")
        if automated != "ERROR":
            errors.append("NOT APPLICABLE requires automated ERROR")
        if not error_items or any(item.get("code") != "NOT_APPLICABLE" for item in error_items if isinstance(item, dict)):
            errors.append("NOT APPLICABLE requires only structured NOT_APPLICABLE errors")
        if findings:
            errors.append("NOT APPLICABLE cannot contain findings")
    return errors


def _reject_duplicate_keys(pairs: List[Any]) -> Dict[str, Any]:
    """Build an object from JSON key/value pairs, rejecting any repeated key.

    Repeated keys let a report display one verdict to a human reader while the last
    occurrence silently decides the parsed value.
    """
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {_quoted(key)}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"invalid JSON constant: {value}")


def _parse_json_integer(token: str) -> int:
    if len(token) > MAX_JSON_NUMBER_CHARACTERS:
        raise ValueError(
            f"JSON number exceeds the {MAX_JSON_NUMBER_CHARACTERS}-character limit"
        )
    return int(token)


def _parse_json_float(token: str) -> float:
    if len(token) > MAX_JSON_NUMBER_CHARACTERS:
        raise ValueError(
            f"JSON number exceeds the {MAX_JSON_NUMBER_CHARACTERS}-character limit"
        )
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("JSON number must be finite")
    return value


def _enforce_json_lexical_limits(text: str) -> None:
    """Bound nesting and structural work before the standard parser allocates objects."""
    depth = 0
    structural_tokens = 0
    in_string = False
    escaped = False
    for character in text:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
            continue
        if character in "{}[],:":
            structural_tokens += 1
            if structural_tokens > MAX_JSON_STRUCTURAL_TOKENS:
                raise ValueError(
                    "JSON input exceeds the "
                    f"{MAX_JSON_STRUCTURAL_TOKENS}-structural-token limit"
                )
        if character in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ValueError(f"JSON input exceeds the depth limit of {MAX_JSON_DEPTH}")
        elif character in "]}":
            depth -= 1


def _enforce_json_value_limits(value: Any) -> None:
    """Validate decoded values iteratively so hostile nesting cannot recurse here."""
    aggregate_items = 0
    stack = [(value, 0)]
    while stack:
        current, depth = stack.pop()
        if depth > MAX_JSON_DEPTH:
            raise ValueError(f"JSON input exceeds the depth limit of {MAX_JSON_DEPTH}")
        if isinstance(current, str):
            if len(current) > MAX_JSON_STRING_CHARACTERS:
                raise ValueError(
                    "JSON string exceeds the "
                    f"{MAX_JSON_STRING_CHARACTERS}-character limit"
                )
            if _SURROGATE_PATTERN.search(current):
                raise ValueError("JSON string contains a lone surrogate")
            continue
        if isinstance(current, dict):
            size = len(current)
            if size > MAX_JSON_CONTAINER_ITEMS:
                raise ValueError(
                    f"JSON object exceeds the {MAX_JSON_CONTAINER_ITEMS}-item limit"
                )
            aggregate_items += size
            if aggregate_items > MAX_JSON_AGGREGATE_ITEMS:
                raise ValueError(
                    "JSON input exceeds the "
                    f"{MAX_JSON_AGGREGATE_ITEMS}-aggregate-item limit"
                )
            for key, item in current.items():
                if len(key) > MAX_JSON_STRING_CHARACTERS:
                    raise ValueError(
                        "JSON object key exceeds the "
                        f"{MAX_JSON_STRING_CHARACTERS}-character limit"
                    )
                if _SURROGATE_PATTERN.search(key):
                    raise ValueError("JSON object key contains a lone surrogate")
                stack.append((item, depth + 1))
            continue
        if isinstance(current, list):
            size = len(current)
            if size > MAX_JSON_CONTAINER_ITEMS:
                raise ValueError(
                    f"JSON array exceeds the {MAX_JSON_CONTAINER_ITEMS}-item limit"
                )
            aggregate_items += size
            if aggregate_items > MAX_JSON_AGGREGATE_ITEMS:
                raise ValueError(
                    "JSON input exceeds the "
                    f"{MAX_JSON_AGGREGATE_ITEMS}-aggregate-item limit"
                )
            stack.extend((item, depth + 1) for item in current)


def _read_json_bytes(handle: Any) -> bytes:
    payload = handle.read(MAX_JSON_BYTES + 1)
    if isinstance(payload, str):
        payload = payload.encode("utf-8", "strict")
    if not isinstance(payload, bytes):
        raise ValueError("JSON input stream did not return bytes")
    if len(payload) > MAX_JSON_BYTES:
        raise ValueError(f"JSON input exceeds the {MAX_JSON_BYTES}-byte limit")
    return payload


def strict_json_load(handle: Any) -> Any:
    """Parse JSON from an open handle under the single strict ingress policy.

    Rejects duplicate object keys and the non-standard NaN/Infinity constants.
    Every external JSON ingress point must route through this function so one
    entry point cannot be more permissive than another.
    """
    payload = _read_json_bytes(handle)
    text = payload.decode("utf-8", "strict")
    _enforce_json_lexical_limits(text)
    value = json.loads(
        text,
        object_pairs_hook=_reject_duplicate_keys,
        parse_int=_parse_json_integer,
        parse_float=_parse_json_float,
        parse_constant=_reject_json_constant,
    )
    _enforce_json_value_limits(value)
    return value


def load_json_path(path: Path) -> Any:
    """Strictly load JSON from a filesystem path, or from stdin when path is '-'."""
    if str(path) == "-":
        return strict_json_load(getattr(sys.stdin, "buffer", sys.stdin))
    with path.open("rb") as handle:
        return strict_json_load(handle)


def load_report(path: Path) -> Dict[str, Any]:
    return load_json_path(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate a Dravux report contract.")
    parser.add_argument("report", type=Path, help="Path to a Dravux report JSON file, or - to read JSON from stdin")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit a machine-readable validation summary")
    return parser


def main(argv: List[str] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = load_report(args.report)
    except (OSError, ValueError, RecursionError) as exc:
        if args.json_output:
            print(json.dumps({"valid": False, "exit_code": 2, "errors": [str(exc)]}, indent=2))
        else:
            print(f"ERROR: could not load report: {exc}", file=sys.stderr)
        return 2

    try:
        violations = validate_report(report)
    except (AttributeError, RecursionError, TypeError, ValueError) as exc:
        violations = [f"validator safely rejected hostile structure: {type(exc).__name__}: {exc}"]
    report_fields = report if isinstance(report, dict) else {}
    if args.json_output:
        print(
            json.dumps(
                {
                    "valid": not violations,
                    "audit_id": report_fields.get("audit_id"),
                    "automated_result": report_fields.get("automated_result"),
                    "final_status": report_fields.get("final_status"),
                    "errors": violations,
                },
                indent=2,
            )
        )
    elif violations:
        print("INVALID Dravux report:", file=sys.stderr)
        for violation in violations:
            print(f"- {violation}", file=sys.stderr)
    else:
        print(
            f"VALID Dravux report: {report.get('audit_id')} | "
            f"{report.get('automated_result')} | {report.get('final_status')}"
        )
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
