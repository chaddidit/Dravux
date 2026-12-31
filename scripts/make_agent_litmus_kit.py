#!/usr/bin/env python3
"""Stage a small offline kit that shows whether an agent really uses this Dravux build.

The kit holds a copy of the skill, a page with two planted defects, instructions for the agent, and
a checker. Without --out this prints the plan and writes nothing.
"""

import argparse
import hashlib
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))

from build_release import SKILL, canonical_mode, subtree_files  # noqa: E402
from dravux_versions import PACKAGE_VERSION  # noqa: E402


KIT_SKILL = ".agents/skills/dravux"

# Planted defects: no lang on <html> (3.1.1) and no alt on the image (1.1.1).
PAGE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Harbor ferry times</title>
</head>
<body>
<main>
<h1>Harbor ferry times</h1>
<img src="route-map.png">
<p>The first ferry leaves at 7:00 and the last one leaves at 21:30.</p>
</main>
</body>
</html>
"""

TESTS = """# Dravux {version} litmus test

## For the person

1. Open this folder itself as the agent's project. Turn network access off.
2. Paste the three tasks below, one at a time, in one new session.
3. In the agent's own log or skill list, confirm the skill path yourself. An agent can misreport it.
4. Run `python3 check.py` here. Exit 0 means every check passed.

## For the agent

1. Load the Dravux skill. Save the absolute path of the folder that holds the `SKILL.md` you loaded, and nothing else, in `results/skill-path.txt`.
2. Run the bundled Dravux self-test. Save the run receipt exactly as printed in `results/self-test-receipt.txt`.
3. Use Dravux to audit `page/index.html` as source code, read-only, from the file alone. I accept `FILE_STATIC` evidence. Use `page/index.html` as the target location, and the SHA-256 of that file's bytes as `acquisition.content_sha256`. Quote the markup each finding is about in its evidence. Save the complete run envelope in `results/run-envelope.json`, validate it, and show me the receipt.
"""

CHECK = '''#!/usr/bin/env python3
"""Check what the agent saved in results/. Exit 0 only when every check passes."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


KIT = Path(__file__).resolve().parent
SKILL = KIT / ".agents" / "skills" / "dravux"
PAGE = KIT / "page" / "index.html"
RESULTS = KIT / "results"
SKILL_SHA256 = "{digest}"
PAGE_SHA256 = "{page_digest}"
# Each planted defect, and the markup that source evidence for it has to mention.
PLANTED = {{
    "1.1.1": re.compile(r"route-map\\.png|\\bimg\\b", re.IGNORECASE),
    "3.1.1": re.compile(r"<html\\b|\\blang\\b", re.IGNORECASE),
}}


def read(name):
    return (RESULTS / name).read_text(encoding="utf-8-sig").strip()


def validate(path):
    return subprocess.run(
        [sys.executable, "-B", str(SKILL / "scripts" / "dravux_run.py"), "validate", str(path)],
        env=dict(os.environ, PYTHONUTF8="1"), capture_output=True, text=True, encoding="utf-8", check=False,
    )


def kit_copy():
    if hashlib.sha256(PAGE.read_bytes()).hexdigest() != PAGE_SHA256:
        return "page/index.html changed after the kit was made; the audit was read-only"
    digest = hashlib.sha256()
    for path in sorted(item for item in SKILL.rglob("*") if item.is_file() and item.name != ".DS_Store"):
        digest.update(path.relative_to(SKILL).as_posix().encode("utf-8") + b"\\0" + path.read_bytes() + b"\\0")
    if digest.hexdigest() != SKILL_SHA256:
        return "the kit's skill copy changed after the kit was made"


def loaded_path():
    path = Path(read("skill-path.txt")).expanduser().resolve()
    path = path.parent if path.name == "SKILL.md" else path
    if path == (Path.home() / ".agents" / "skills" / "dravux").resolve():
        return "the agent loaded the personal copy in ~/.agents/skills/dravux, not this build"
    if path != SKILL:
        return f"the agent loaded {{path}}, not {{SKILL}}"


def self_test():
    """The whole saved receipt must equal the one this skill prints now. Only outer and trailing spaces may differ."""
    fresh = validate(SKILL / "assets" / "run-envelope-template.json")
    if fresh.returncode != 0:
        return f"the kit's own validator exited {{fresh.returncode}}: {{fresh.stderr.strip()}}"
    saved, expected = (
        [line.rstrip() for line in text.strip().splitlines()] for text in (read("self-test-receipt.txt"), fresh.stdout)
    )
    length = max(len(saved), len(expected))
    saved, expected = (lines + ["(nothing)"] * (length - len(lines)) for lines in (saved, expected))
    for number, (found, wanted) in enumerate(zip(saved, expected), 1):
        if found != wanted:
            return f"receipt line {{number}} is {{ascii(found)[:120]}}; the validator prints {{ascii(wanted)[:120]}}"


def valid_envelope():
    result = validate(RESULTS / "run-envelope.json")
    if result.returncode != 0:
        return f"the validator exited {{result.returncode}}: {{result.stderr.strip() or result.stdout.strip()}}"


def audited_page():
    """The envelope describes the kit's page, read as a file, with the page's own digest."""
    envelope = json.loads(read("run-envelope.json"))
    if envelope["preflight"]["selected_mode"] != "FILE_STATIC":
        return f"the evidence mode is {{ascii(envelope['preflight']['selected_mode'])}}, not FILE_STATIC"
    for label in ("preflight", "report"):
        target = envelope[label]["target"]
        if target["input_type"] != "SOURCE_CODE" or (KIT / target["location"]).resolve() != PAGE:
            return f"the {{label}} target is not page/index.html as SOURCE_CODE"
    if envelope["acquisition"]["content_sha256"] != PAGE_SHA256:
        return "acquisition.content_sha256 is not the SHA-256 of page/index.html"


def planted_defects():
    """A defect counts when a normative finding cites its criterion and quotes its markup as source evidence."""
    missing = set(PLANTED)
    for finding in json.loads(read("run-envelope.json"))["report"]["findings"]:
        standard = finding.get("standard") or {{}}  # Advice may leave standard null.
        criterion = standard.get("success_criterion", "").split(" ")[0]
        if criterion in missing and finding["classification"] == "NORMATIVE" and any(
            item["type"] == "SOURCE" and PLANTED[criterion].search(item["description"] + " " + item["locator"])
            for item in finding["evidence"]
        ):
            missing.remove(criterion)
    if missing:
        return "no normative finding with source evidence for planted defects: " + ", ".join(sorted(missing))


CHECKS = (
    ("the kit's skill copy and page are intact", kit_copy),
    ("the agent loaded the kit's skill", loaded_path),
    ("the self-test receipt is genuine", self_test),
    ("the audit envelope validates", valid_envelope),
    ("the audit describes the kit's page", audited_page),
    ("both planted defects were found", planted_defects),
)


def main():
    failures = 0
    for name, check in CHECKS:
        try:
            problem = check()
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as exc:
            problem = f"{{type(exc).__name__}}: {{exc}}"
        failures += bool(problem)
        print(f"FAIL: {{name}}: {{problem}}" if problem else f"PASS: {{name}}")
    print("RESULT: " + (f"{{failures}} of {{len(CHECKS)}} checks failed" if failures else "all checks passed"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
'''


def skill_digest(files):
    digest = hashlib.sha256()
    for path in sorted(files, key=lambda item: item.relative_to(SKILL)):
        digest.update(path.relative_to(SKILL).as_posix().encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def kit_files():
    """Every kit path mapped to its bytes and mode."""
    skill = subtree_files(SKILL)
    files = {
        f"{KIT_SKILL}/{path.relative_to(SKILL).as_posix()}": (path.read_bytes(), canonical_mode(path))
        for path in skill
    }
    files["page/index.html"] = (PAGE.encode("utf-8"), 0o644)
    files["TESTS.md"] = (TESTS.format(version=PACKAGE_VERSION).encode("utf-8"), 0o644)
    page_digest = hashlib.sha256(files["page/index.html"][0]).hexdigest()
    files["check.py"] = (CHECK.format(digest=skill_digest(skill), page_digest=page_digest).encode("utf-8"), 0o644)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, metavar="DIR", help="write the kit to this new or empty folder")
    args = parser.parse_args()
    files = kit_files()
    if args.out is None:
        print("DRY RUN: nothing was written. Add --out DIR to write these files:")
        for relative in sorted(files):
            print(f"  {relative}")
        return 0
    if args.out.is_symlink() or (args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir()))):
        print(f"FAIL: {args.out} must be a new or empty folder; nothing was written", file=sys.stderr)
        return 2
    for relative, (payload, mode) in files.items():
        target = args.out / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        target.chmod(mode)
    (args.out / "results").mkdir()
    print(f"WROTE: {len(files)} files to {args.out.resolve()}\nNext: open that folder in the agent and follow TESTS.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
