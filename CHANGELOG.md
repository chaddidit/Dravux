# Changelog

## 2.0.0 — 2026-12-29

A rebuilt release. The verdict rules are the same as before: a failure needs reproducible evidence, and a pass needs a person.

### Breaking changes

- Report, preflight, and run contracts are all version `2.0.0`. Reports and envelopes made by 1.x are refused with both version numbers in the error. Keep the 1.x copy to re-validate them, or run the audit again.
- Every finding that cites a WCAG criterion names its `standard.level`. The new optional `scope.conformance_target` is `WCAG22-A`, `WCAG22-AA` (the default), or `WCAG22-AAA`; a finding above it is recorded as `ADVISORY` and cannot fail the audit.
- `scope.required_manual_checks` takes 16 fixed check IDs, or `custom:` followed by a short name, instead of free text. Most input types have a required minimum before `VERIFIED PASS` is possible, and no `SCREENSHOT` target can reach it.
- `VERIFIED PASS` is refused while an unresolved finding cites a WCAG criterion inside the conformance target, even one filed as `ADVISORY`, and when `evidence_log` holds only screenshots and manual observations.
- Python 3.10 and Node.js 20 are the oldest supported versions. The npx launcher checks both before it does anything.
- `install.sh`, `verify-install.sh`, and `scripts/run_tests.py` are gone. Use `npx dravux setup`, `npx dravux verify`, and `scripts/verify_release.py`.

### Accessibility coverage

- The registry holds all 86 WCAG 2.2 success criteria: 31 A, 24 AA, and 31 AAA. `4.1.1 Parsing` is refused under any standard name because WCAG 2.2 removed it.
- New `dravux_probe.py` lists places in an HTML, JSX, or CSS file that deserve a check, including `popover`, `<dialog>`, `<details name>`, `inert`, and removed focus outlines. A lead is not a finding.
- The skill includes snippets for checks that need a rendered page: target size, focus hidden behind sticky content, reflow, and text spacing.
- Each manual observation names the check it completes with `manual_check_id`, and can add the tester, environment, viewport, and result.
- An optional second-reviewer record, the Roundtable, can sit in the run envelope. The reviewer needs a separate session, may cite only findings in the report, and can block a pass but never upgrade a result. Session IDs contain no space or invisible character.

### Installer

- One Python installer for macOS, Linux, and Windows, with `setup`, `verify`, and `doctor`. The npx launcher only finds Python and hands over.
- New host flags `--agents`, `--antigravity`, `--grok`, and `--copilot`, all using `.agents/skills/dravux`.
- `setup` asks which app and which folder when you do not say. `doctor` checks an existing setup without changing it.
- Installing works under a `umask` of 002, and a root entry in a private group no longer blocks an install.
- `setup` now refuses a setuid, setgid, or sticky bit on `.claude`, `.agents`, or `skills`, as `verify` does, and prints the `chmod` that removes it.
- Warnings name older Dravux copies that an app could load instead.

### Skill and documentation

- `SKILL.md` is one ordered checklist with a clear end for each step, and reference files load only when a branch needs them. Eight reference files became seven.
- The quickstart, tracked-work, and manual-verification pages, and the per-host adapter pages, were merged into the guides that repeated them.

### Release engineering

- The package version lives in one file. `scripts/sync_version.py` updates every copy and fails when one drifts.
- CI covers Python 3.10 and 3.13 on Linux and Windows, macOS, and one run under `umask 002`. npm publication uses trusted publishing with provenance, stores no token, skips prereleases, and waits for that whole matrix to pass on the release commit.
- `scripts/export_site_facts.py` writes the facts a website needs. `scripts/make_agent_litmus_kit.py` writes a folder for testing the skill inside another agent.

## 1.0.4 — 2026-11-04

### Packaging and documentation

- The skill folder now carries `LICENSE` and `THIRD_PARTY_NOTICES.md`, so the Claude upload `dravux.zip`, the OpenAI plugin source, the npm package and every plain install include them. The npm package grows from 32 to 34 files.
- The README is a short front door. Installation options, discovery, acceptance testing, update and removal, the package map and contributor detail moved to `docs/install.md` and `docs/troubleshooting.md`.
- New `docs/cli-reference.md` documents every `dravux_run.py` and `dravux_contract.py` command, flag and exit code (#7).
- README and SECURITY.md links that point outside the npm package are pinned to the `v1.0.4` tag, so they work on the npm page.
- `npx --yes dravux@1.0.4` is the primary install route; `npx --yes github:chaddidit/Dravux#v1.0.4` is the alternative.

### Security hardening

- The installer refuses install-path folders owned by anyone other than you or root. `verify-install.sh` fails on installed files you do not own and on setuid, setgid or sticky bits.
- A group-writable (0775) `~/.claude`, `~/.agents` or `skills` folder is accepted only when you own it, its group is your primary group, and no other account is a member of that group or uses it as its primary group. Any other group-writable or world-writable folder is refused with the reason and the `chmod` fix. On macOS the shared `staff` group stays refused.
- On Linux with glibc older than 2.28, the installer calls the `renameat2` system call directly, still refusing to replace an existing install. Unsupported systems refuse instead of falling back to a replacing rename.
- `validate` names the JSON path, what was expected and what was found for each preflight error.
- Contract text fields refuse all C0 controls (including tab, line feed and carriage return), DEL, C1 controls and text-direction controls, even next to visible text. ZWJ, ZWNJ and soft hyphen stay allowed. The error names the field and the code point.
- `output-dir` treats a `SKILL.md` or `RELEASE_MANIFEST.json` marker of any type, including a folder or a broken symlink, as Dravux files, and refuses to write there.

## 1.0.3 — 2026-11-02

- Added a dependency-free npx launcher for installation and verification with the existing Claude/Codex personal and project flags; bundled the hardened installer safety helper.
- Kept local release output out of source inventories while retaining strict checks on extracted releases, and excluded Git internals and binary npm artifacts from package text checks.

### Also shipped in 1.0.3 (previously listed under Unreleased)

- Matched preflight website URL checks to acquisition policy and escaped terminal controls/bidi formatting in text receipts while preserving JSON values.
- Required an OPEN manually evidenced normative finding for a manual override of automated PASS/ERROR.
- Added source/staging special-file rejection and atomic no-replace installer finalization on Linux/macOS.
- Rejected ZIP file/descendant conflicts, Windows-invalid characters, and superscript reserved device names.
- Added a README download table, explicit source-snapshot distinction, and accurate platform limits.

- Removed the unpublished project-website link from the README front door; GitHub remains the public home until a site is intentionally published.
- Added root `SECURITY.md` as the canonical integrity, residual-risk, and vulnerability-reporting page; operator guides keep the short disclosure and link there.
- Added `docs/portability.md` describing the OS-agnostic validator core, POSIX installer path, and Windows-via-CI testing model for maintainers without a Windows machine.
- Scoped Windows CI to portable contract/preflight/run tests; full packaging and installer gates remain Linux/macOS. Safe output-directory creation refuses unsupported directory-descriptor platforms.
- Added GitHub issue templates for bugs, docs, and features so public feedback has a clear path.

### Security hardening

- `output-dir` refuses a `--base`, and any folder path it is about to report, that contains line breaks, control characters, text-direction controls, a byte-order mark or surrogates; the refusal names the character (for example U+202E). Zero-width joiners, non-joiners and soft hyphens stay allowed, so emoji, Persian and Urdu folder names work. The text is checked before and after the path is resolved and again just before the folder is reported, so the printed folder line cannot be spoofed.
- `output-dir` holds the `dravux-audits` folder and the new audit folder open and asks the kernel where each one is. If a rename moved either into Dravux's own files, the run refuses and removes only the folders it created, and only while they are still the same empty folders; the `dravux-audits` folder is created, checked and removed through a parent folder the run holds open. When the system cannot report a folder's location, the run refuses instead of guessing.
- `output-dir` says so plainly when a folder name is not valid UTF-8.
- `install.sh` and `verify-install.sh` refuse a symlinked `--project-dir`, also when it is written with a trailing slash, and confirm after entering it that the folder entered is the folder that was checked. A project or HOME path that ends in a newline, or whose physical location contains line breaks, control characters, text-direction controls, a byte-order mark or surrogates, is refused, so installer receipt lines cannot be forged.
- The installer removes its staging folder if binding it to the install directories fails, and exits after cleanup when interrupted.
- The run validator requires a content hash for every successful acquisition and a 2xx or 3xx status for websites.
- Text fields no longer count as filled in when they hold only spaces or invisible, format, combining-mark, private-use or unassigned characters. Text containing a lone surrogate is refused.

## 1.0.2 — 2026-07-28

- Added the Dravux project website and a public GitHub Issues route for bugs, documentation problems, and feature requests, with a warning not to disclose private or sensitive information publicly.
- Replaced private workspace taxonomy in the privacy regression fixture with generic synthetic markers and removed an internal development-only reference from the public README.
- Refreshed active fixture tooling/provenance labels to Dravux 1.0.2 so current contract fixtures no longer present themselves as 1.0.1 output; historical 1.0.1 changelog entries remain unchanged.
- Migrated the report contract from `0.1.0` to `0.2.0` and the operational run contract from `1.1.0` to `1.2.0`; package version `1.0.2` and preflight contract `1.0.0` remain unchanged. Live fixtures, templates, schemas, tools, and tests use only the current contracts, while explicit unsupported-version fixtures preserve rejection coverage rather than legacy acceptance.
- Added the required `execution` object recording whether the audit itself completed, which stage failed, and why. A page that was acquired successfully but whose audit then failed must report an automated `ERROR`, a final `INCOMPLETE`, and a structured `EXECUTION_FAILED` error. No incomplete execution can coexist with an automated `PASS` or a final `VERIFIED PASS`.
- Bound each `MANUAL_OBSERVATION` to an exact, case-sensitive `manual_check_id`; the check must be declared and completed, every completed check needs an observation, and free-text matching no longer establishes the relationship.
- Made unsupported preflight deterministic, narrowed genuine `NOT APPLICABLE` to completed supported-target runs, required report `PASS` to have no errors, distinguished all `ERROR` receipt meanings, and required screenshot capability for `RENDERED_BROWSER`.
- Narrowed `CONTRACT_ONLY` runs to structure-only `PASS | INCOMPLETE` with no findings or errors and a receipt that says only the contract structure was validated; required `selected_mode` to equal the weaker of the requested mode and the demonstrated acquisition ceiling (an acknowledgement accepts a lower ceiling and never authorizes a voluntarily weaker mode); required at least one `SCREENSHOT` evidence item for a completed `RENDERED_BROWSER` run (a browser acquisition that failed is not asked for a picture it cannot have); restricted `CONTRACT_ONLY` runs and failed acquisitions to `TOOL_OUTPUT`/`COMMAND_OUTPUT` diagnostic evidence with no findings, so a report can no longer cite `SOURCE`, `DOM`, `SCREENSHOT`, or other target evidence for a target that was never acquired; gave every valid `VERIFIED FAIL` receipt its own meaning (automated `FAIL`, automated `PASS` overridden by a bound manual failure, automated `ERROR` with a bound manual failure); shipped the bounded `fixtures/operational/decorative-spacer.svg` asset that the genuine `NOT APPLICABLE` fixture records; and rejected archive member and inventory names that collide after combined Unicode NFC normalization and case folding.
- Added strict bounded JSON ingress for file and stdin input, including byte, UTF-8, nesting, container, aggregate-item, string/key, numeric-token, and structural-token limits while retaining duplicate-key and non-finite-number rejection.
- Hardened release construction and verification with an authoritative shared inventory, duplicate manifest/attestation-path rejection, pre-CRC ZIP metadata and resource budgets, safe archive-name normalization and collision checks, and one-line escaped diagnostics for malformed or hostile input.
- Validated every recorded website redirect hop against literal special-address and metadata-host rules. Acquisition guidance now requires DNS resolution before the initial request and every redirect hop, fails closed unless every A/AAAA address is global, and states explicitly that the offline validator performs no DNS and cannot eliminate DNS rebinding.
- Hardened personal-path canonicalization, installer and installed-copy parent traversal, and audit-output directory creation against symlink/alias redirection without changing modes on pre-existing directories.
- Pinned both GitHub workflows to immutable official action commits with read-only permissions, disabled checkout credentials, bounded job time, bytecode/UTF-8 guards, and explicit Ubuntu Python 3.8, Ubuntu Python 3.13, and macOS Python 3.13 root coverage.
- Put archive digest checks before extraction, upload, installation, or execution throughout the operator guides, while stating that same-channel checksums and internal records prove consistency only and that this release has no cryptographic publisher signature.
- Renamed the builder's unsigned console label from `ATTESTED:` to `RECORDED:`; the internal record filename remains stable.
- Added a `dravux_run.py output-dir` subcommand that resolves where audit artifacts belong. Audit output is always written to a `dravux-audits` directory outside the installed skill, the source checkout, and any extracted release, so a verified tree stays verified. `--strict` refuses instead of redirecting; `--audit-id` separates runs.
- Added `START_HERE.md` and restructured `README.md` so a plain-language explanation and four clearly labelled routes come before any architecture, followed by a 60-second self-test, a first offline website test with expected outcomes, and troubleshooting organised by what the reader saw on screen.
- Documented that a `LIMITATION_ACK_REQUIRED` stop is a correct capability stop with a defined next action, not a failed audit.
- Added a top-level `INSTALLERS/` folder to the engineering archive: one folder per app, each with instructions and a ready-made archive injected at build time and byte-identical to the standalone download. `SHA256SUMS.txt` lists both so the match can be checked.
- Made the operating-system metadata policy explicit: release archives contain none at any depth, `Thumbs.db` and `desktop.ini` join the excluded set, loose copies in an extracted tree now produce a plain-language warning instead of a failure, and the same entries inside an archive are treated as tampering.
- Rejected control characters in contract string fields, closing a path that could forge lines in the run receipt.
- Rejected duplicate JSON keys when loading a report, so on-disk text can no longer disagree with the validated verdict.
- Required the baseline manual checks to be declared before `VERIFIED PASS`, closing a path where a report declaring no manual checks earned a verified pass from automation alone.
- Made release archives byte-reproducible regardless of the builder's umask.
- Stopped the test suite from rewriting `RELEASE_MANIFEST.json` as a side effect of running, and exercised the manifest-drift detector for real.
- Corrected the test suite so it passes in an ordinary git checkout, not only in an exported release tree.
- Removed the hard-pinned package-version literal from release verification; the installer and verifier now report the actual version.
- Declared the shipped-file inventory explicitly in the release verifier. The manifest is regenerated from the tree at build time, so a file deleted or added before a build used to ship unnoticed; verification now fails closed on any difference from the declared list.
- Reported a missing required release file and invalid JSON anywhere in the tree (including the manifest and attestation) as plain `FAIL:` lines instead of Python tracebacks.
- Rejected symlink and special-file members during archive verification, alongside the existing unsafe-path and operating-system-metadata checks.
- Pointed the offline demo runbook at a disposable copy of the demo page so the documented demo no longer rewrites a manifest-verified file.
- Moved the canonical shipped skill from `skill/dravux/` to `plugins/dravux/skills/dravux/` inside the plugin layout, and added `install.sh`, `verify-install.sh`, and `verify-release.sh`; the 1.0.1 path `skill/dravux/scripts/...` no longer exists.
- Quoted attacker-authored key names and list items in validator diagnostics as escaped single-line literals, so a hostile file can no longer print a forged verdict line or terminal escape through the validator's own error output.
- Applied the control-character exclusion to every free-text field of the published preflight and run schemas and to `scope.applicability_reason`, matching what the bundled validator already enforces.
- Stopped the repo-level entry points (`scripts/validate_report.py`, `scripts/audit_demo_html.py`, `scripts/run_tests.py`, the verifier's archive rebuild) from writing `__pycache__` into the verified tree on stock CPython.
- Made `install.sh` set the installed modes itself (`0755` directories, `0644` files, independent of the caller's umask, including the top-level folder) and made `verify-install.sh` fail on group- or world-writable entries and on executable-bit drift.
- Ran the shell entry points' Python version probe with `-B`, so a relative `HOME` can no longer make Apple's Python write a bytecode cache into the directory `verify-release.sh`, `install.sh`, or `verify-install.sh` was run from.
- Required an unsuccessful acquisition to carry no content hash or HTTP status, and a final location that differs from the requested one to come with a recorded redirect chain.
- Bounded RFC 3339 offsets in the validator itself (`±[00-23]:[00-59]`) instead of inheriting the interpreter's behaviour.
- Required `manual_checks_completed` to be non-empty for `VERIFIED PASS` in the published report schema, matching the validator.
- Printed the requested mode in the run receipt and reported the limitation acknowledgement as "not required" when the requested mode was available, instead of echoing an idle flag as "accepted".
- Turned two `skipTest` guards into hard assertions, asserted the published execution invariants structurally, and declared the expected test count so a deleted test module or method can no longer pass silently; fixtures are now judged through the strict loader, and nested duplicate keys are tested.

## 1.0.1 — 2026-07-20

- Added a deterministic capability preflight and operational run contract without changing report contract 0.1.0.
- Required explicit acknowledgement before a website audit is reduced to converted text, raw source, or another lower evidence mode.
- Added acquisition receipts and a plain-language run receipt for every established audit.
- Added dedicated Claude custom-skill and pre-publication OpenAI plugin-source archives.
- Corrected cross-surface installation guidance: ordinary Chat attachments are context, not native installation.
- Bundled valid and hostile self-test fixtures so direct skill uploads can verify themselves without project files.
- Rejected hidden deterministic normative failures labeled automated `PASS` and unsupported manual-check completion.

## 1.0.0 — 2026-07-20

- First public portable release.
- Self-contained Agent Skill with bundled schemas and standard-library validator.
- Separate automated and verified verdict layers with explicit manual-review boundaries.
- Hostile, malformed, ambiguity, false-positive, and portability regression fixtures.
- Safe raw installation for Claude and Codex personal or project skill locations.
- Local plugin marketplace metadata for Claude and Codex.
- Offline release, installer, archive, privacy, and contract verification.
