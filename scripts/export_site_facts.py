#!/usr/bin/env python3
"""Print the facts the Dravux website states, read from the code that makes them true."""

import argparse
import json
import sys
import unittest
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))

from build_release import SHIPPED_FILES, release_asset_names  # noqa: E402
from dravux_contract import SUPPORTED_WCAG_22_CRITERIA  # noqa: E402
from dravux_installer import PLATFORM_FOLDERS  # noqa: E402
from dravux_versions import PACKAGE_VERSION, REPORT_CONTRACT_VERSION  # noqa: E402


AGENT_NAMES = {
    "claude": "Claude Code",
    "codex": "Codex",
    "antigravity": "Antigravity",
    "grok": "Grok Build",
    "copilot": "GitHub Copilot",
}


def release_test_count():
    """Tests in the modules this release ships. A module that does not load is an error, never a smaller count."""
    modules = [Path(name).stem for name in SHIPPED_FILES if name.startswith("tests/test_")]
    sys.path.insert(0, str(ROOT / "tests"))
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromNames(modules)
    if loader.errors:
        raise SystemExit("FAIL: a release test module did not load, so there is no test count\n" + loader.errors[0])
    return suite.countTestCases()


def site_facts():
    levels = Counter(entry["level"] for entry in SUPPORTED_WCAG_22_CRITERIA.values())
    return {
        "version": PACKAGE_VERSION,
        "contract_version": REPORT_CONTRACT_VERSION,
        "test_count": release_test_count(),
        "wcag_counts": {
            "total": len(SUPPORTED_WCAG_22_CRITERIA),
            **{level: levels[level] for level in ("A", "AA", "AAA")},
        },
        "supported_agents": [
            {"name": name, "flag": f"--{flag}", "folder": f"{PLATFORM_FOLDERS[flag]}/skills/dravux"}
            for flag, name in AGENT_NAMES.items()
        ],
        "cli_commands": [
            "npx --yes dravux setup",
            "npx --yes dravux verify --claude --personal",
            "npx --yes dravux doctor",
            'npx --yes dravux --claude --project-dir "$PWD"',
        ],
        "release_assets": list(release_asset_names(PACKAGE_VERSION)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, help="write the JSON to this file instead of standard output")
    args = parser.parse_args()
    text = json.dumps(site_facts(), indent=2) + "\n"
    if args.out is None:
        sys.stdout.write(text)
        return 0
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"WROTE: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
