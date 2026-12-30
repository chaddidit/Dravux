"""Single source for Dravux versions, runtime floors, and manual-check vocabulary.

The package version lives in the sibling VERSION file; scripts/sync_version.py copies it everywhere
else. Contract versions change only when the machine contract changes, so they are declared here.
"""

import re
import sys
from pathlib import Path


MINIMUM_PYTHON = (3, 10)
if sys.version_info < MINIMUM_PYTHON:
    print("ERROR: Dravux requires Python 3.10 or newer; this is " + sys.version.split()[0], file=sys.stderr)
    raise SystemExit(2)


def __getattr__(name):
    """Read PACKAGE_VERSION only when asked, so sync_version.py can import this file and restore a lost VERSION."""
    if name != "PACKAGE_VERSION":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return (Path(__file__).resolve().parents[1] / "VERSION").read_text(encoding="utf-8").strip()


# Every 2.x package reads every 2.x envelope; the contract versions below gate the payload shape.
PACKAGE_VERSION_PATTERN = re.compile(r"^2\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")

REPORT_CONTRACT_VERSION = "2.0.0"
PREFLIGHT_VERSION = "2.0.0"
RUN_CONTRACT_VERSION = "2.0.0"
ROUNDTABLE_REVIEW_VERSION = "2.0.0"

# Canonical ID -> the plain-English label printed in receipts and in references/manual-checks.md.
MANUAL_CHECK_LABELS = {
    "keyboard-navigation": "Use every control with only a keyboard",
    "focus-order-and-visibility": "Follow keyboard focus and confirm its order and visibility",
    "pointer-and-touch-inputs": "Try taps, drags, and gestures, including the single-pointer alternatives",
    "forms-errors-and-auth": "Complete the forms, trigger their errors, and sign in",
    "screen-reader-semantics": "Listen to the page with a screen reader",
    "bypass-and-navigation-consistency": "Skip repeated blocks and compare navigation across pages",
    "contrast-and-color-use": "Check contrast and color use in every rendered state",
    "zoom-reflow-and-text-spacing": "Zoom, reflow, and widen the text spacing without losing content",
    "motion-timing-and-flashing": "Check motion, time limits, and flashing",
    "time-based-media": "Play the audio and video with captions, transcripts, and descriptions",
    "content-purpose-and-alternatives": "Judge whether the text alternatives match what the content means",
    "cognitive-clarity-and-i18n": "Check that wording, instructions, and languages are clear",
    "pdf-structure-and-at": "Read the PDF with assistive technology and check its structure",
    "svg-and-visual-equivalence": "Compare the graphic with its text equivalent",
    "design-intent-vs-production": "Compare the design's intent with the shipped page",
    "disabled-user-testing": "Test with disabled people",
}
STANDARD_MANUAL_CHECK_IDS = tuple(MANUAL_CHECK_LABELS)
CUSTOM_MANUAL_CHECK_PATTERN = re.compile(r"^custom:[a-z0-9]+(?:-[a-z0-9]+)*$")

# The checks a VERIFIED PASS needs for each input type, unless scope.excluded waives one with a reason.
MANUAL_CHECK_MINIMUMS = {
    "WEBSITE": frozenset({
        "keyboard-navigation",
        "focus-order-and-visibility",
        "screen-reader-semantics",
        "contrast-and-color-use",
        "zoom-reflow-and-text-spacing",
        "content-purpose-and-alternatives",
    }),
    "SOURCE_CODE": frozenset({"keyboard-navigation", "screen-reader-semantics"}),
    "MARKDOWN": frozenset({"content-purpose-and-alternatives"}),
    "STRUCTURED_CONTENT": frozenset({"content-purpose-and-alternatives"}),
    "SVG": frozenset({"svg-and-visual-equivalence", "content-purpose-and-alternatives"}),
    "IMAGE_METADATA": frozenset({"svg-and-visual-equivalence", "content-purpose-and-alternatives"}),
    "PDF": frozenset({"pdf-structure-and-at", "content-purpose-and-alternatives"}),
}


def is_manual_check_id(value):
    """True for one of the canonical IDs or a target-specific custom:<slug>."""
    return isinstance(value, str) and (
        value in MANUAL_CHECK_LABELS or bool(CUSTOM_MANUAL_CHECK_PATTERN.fullmatch(value))
    )


def manual_check_label(value):
    """Plain-English label for a canonical or custom manual-check ID."""
    if value in MANUAL_CHECK_LABELS:
        return MANUAL_CHECK_LABELS[value]
    return "Custom check: " + str(value).partition(":")[2].replace("-", " ")
