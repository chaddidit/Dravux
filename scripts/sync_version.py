#!/usr/bin/env python3
"""Keep every derived file in step with its single source, or report the drift.

Sources: VERSION (package version), the skill's Python registries (WCAG criteria and manual-check
IDs), the skill's schemas, and the root legal files. Everything else listed here is a copy.
"""

import argparse
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins" / "dravux" / "skills" / "dravux"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))

from dravux_contract import SUPPORTED_WCAG_22_CRITERIA  # noqa: E402
from dravux_versions import (  # noqa: E402
    CUSTOM_MANUAL_CHECK_PATTERN,
    PACKAGE_VERSION_PATTERN,
    STANDARD_MANUAL_CHECK_IDS,
)


SEMVER = r"[0-9]+\.[0-9]+\.[0-9]+"
SCHEMA_NAMES = (
    "dravux-preflight.schema.json",
    "dravux-report.schema.json",
    "dravux-run.schema.json",
    "finding.schema.json",
)
VERSION_FILES = ("VERSION", "plugins/dravux/skills/dravux/VERSION")
# Manifests whose own "version" field is the package version.
MANIFESTS = (
    "package.json",
    ".claude-plugin/marketplace.json",
    "plugins/dravux/.claude-plugin/plugin.json",
    "plugins/dravux/.codex-plugin/plugin.json",
)
# The npm package page renders these two outside the repository, so their links name one release.
PINNED_DOCUMENTS = ("README.md", "SECURITY.md")
PINNED_REFERENCE = re.compile(
    r"(dravux@|Dravux#v|/tag/v|/blob/v|/tree/v|\[v|Dravux-(?=[0-9.]+\.zip)|dravux-(?=[0-9.]+\.tgz)"
    r"|Dravux (?=[0-9.]+ has no cryptographic))" + SEMVER
)
LEGAL_FILES = ("LICENSE", "THIRD_PARTY_NOTICES.md")


class SyncError(ValueError):
    """A derived file no longer has the shape this script knows how to update."""


def _replace(pattern, replacement, text, relative):
    updated, count = re.subn(pattern, replacement, text)
    if not count:
        raise SyncError(f"{relative} has nothing for sync_version.py to update")
    return updated


def _json_field(field, version, relative):
    text = (ROOT / relative).read_text(encoding="utf-8")
    return _replace(rf'("{field}": "){SEMVER}(")', rf"\g<1>{version}\g<2>", text, relative)


def _manual_check_definition():
    return json.dumps(
        {
            "anyOf": [
                {"enum": list(STANDARD_MANUAL_CHECK_IDS)},
                {"type": "string", "pattern": CUSTOM_MANUAL_CHECK_PATTERN.pattern},
            ]
        }
    )


def _criterion_rows():
    rows = []
    for name, entry in SUPPORTED_WCAG_22_CRITERIA.items():
        properties = {
            "success_criterion": {"const": name},
            "level": {"const": entry["level"]},
            "url": {"const": f"https://www.w3.org/TR/WCAG22/#{entry['fragment']}"},
        }
        rows.append("        " + json.dumps({"properties": properties}))
    return ",\n".join(rows)


def _schema_text(name):
    """The skill schema with its registry-generated definitions rendered from Python."""
    relative = (SKILL / "schemas" / name).relative_to(ROOT).as_posix()
    text = (ROOT / relative).read_text(encoding="utf-8")
    if name != "dravux-run.schema.json":
        text = _replace(
            r'(?m)^    "manualCheckId": \{.*\},$',
            lambda _: f'    "manualCheckId": {_manual_check_definition()},',
            text,
            relative,
        )
    if name == "finding.schema.json":
        text = _replace(
            r'(?s)("wcag22Criterion": \{\n      "oneOf": \[\n).*?(\n)?(      \]\n)',
            lambda match: match.group(1) + _criterion_rows() + "\n" + match.group(3),
            text,
            relative,
        )
    return text


def expected_files(version):
    """Every derived path mapped to the exact text it must contain."""
    files = {relative: version + "\n" for relative in VERSION_FILES}
    for relative in MANIFESTS:
        files[relative] = _json_field("version", version, relative)
    envelopes = [SKILL / "assets" / name for name in ("preflight-template.json", "run-envelope-template.json")]
    envelopes += sorted((ROOT / "fixtures" / "operational").glob("*.json"))
    for path in envelopes:
        relative = path.relative_to(ROOT).as_posix()
        files[relative] = _json_field("package_version", version, relative)
    for relative in PINNED_DOCUMENTS:
        text = (ROOT / relative).read_text(encoding="utf-8")
        files[relative] = _replace(PINNED_REFERENCE, rf"\g<1>{version}", text, relative)
    for name in SCHEMA_NAMES:
        text = _schema_text(name)
        files[(SKILL / "schemas" / name).relative_to(ROOT).as_posix()] = text
        files[f"schemas/{name}"] = text
    for name in LEGAL_FILES:
        text = (ROOT / name).read_text(encoding="utf-8")
        files[f"plugins/dravux/{name}"] = text
        files[f"plugins/dravux/skills/dravux/{name}"] = text
    return files


def drifted_files(version):
    """Derived files whose current text differs from their source, with the text they should have."""
    drift = {}
    for relative, text in expected_files(version).items():
        path = ROOT / relative
        if not path.is_file() or path.read_text(encoding="utf-8", errors="replace") != text:
            drift[relative] = text
    return drift


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--set", metavar="X.Y.Z", help="write this package version and refresh every derived file")
    action.add_argument("--check", action="store_true", help="exit 1 and name each file that drifted from its source")
    args = parser.parse_args()
    version = args.set if args.set is not None else (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not PACKAGE_VERSION_PATTERN.fullmatch(version):
        print(f"FAIL: {json.dumps(version)} is not a version this contract accepts (2.x.y)", file=sys.stderr)
        return 2
    try:
        drift = drifted_files(version)
    except (OSError, UnicodeError, SyncError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    if args.check:
        for relative in sorted(drift):
            print(f"DRIFT: {relative}", file=sys.stderr)
        if drift:
            print(f"FAIL: run python3 -B scripts/sync_version.py --set {version}", file=sys.stderr)
            return 1
        print(f"PASS: every derived file matches Dravux {version}")
        return 0
    for relative, text in drift.items():
        (ROOT / relative).write_bytes(text.encode("utf-8"))
        print(f"UPDATED: {relative}")
    print(f"SET: Dravux {version} ({len(drift)} file(s) changed); rebuild RELEASE_MANIFEST.json next")
    return 0


if __name__ == "__main__":
    sys.exit(main())
