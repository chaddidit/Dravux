# Install, use, and maintain Dravux

**Accessibility checks that tell you what they actually looked at.**

This page is the full guide behind the short [README](../README.md): first check, every install
route, acceptance test, update and removal, and how the package is put together. For bugs and
questions, open a [GitHub issue](https://github.com/chaddidit/Dravux/issues) without secrets or
private data.

## Downloads

Get packaged assets from [GitHub Releases](https://github.com/chaddidit/Dravux/releases), attached to
the published version tag. If a version has no such assets, a packaged release is not yet available.

| Asset | Use it for |
|---|---|
| `dravux.zip` | Claude Chat/Cowork custom-skill upload, where enabled |
| `Dravux-OpenAI-Plugin-Source.zip` | Codex/ChatGPT local plugin source, where the host supports local plugins |
| `Dravux-<version>.zip` | Full engineering release: offline tests, demos, and both embedded installer ZIPs |
| `SHA256SUMS.txt` | Compare the matching archive digest before extraction, upload, or execution |

The npm launcher package, `dravux-<version>.tgz`, comes only from the npm registry. It is not a
release asset, and `SHA256SUMS.txt` does not list it.

GitHub's automatically generated **Source code** archives are source snapshots, not the packaged
release. They do not contain the built installer ZIPs.

## Choose your path

New here? **[START_HERE.md](../START_HERE.md)** walks through all four routes step by step.

| You are... | Route | Start with |
|---|---|---|
| Using Claude in a browser or Cowork | Check the file's integrity, then upload it in the app | [INSTALLERS/Claude-Chat-Cowork/](../INSTALLERS/Claude-Chat-Cowork) |
| Using the Codex or ChatGPT desktop app | Install as a local plugin | [INSTALLERS/Codex-ChatGPT/](../INSTALLERS/Codex-ChatGPT) |
| Comfortable in a terminal | Run the installer | [Installation options](#installation-options) below |
| Maintaining or reviewing Dravux itself | Run the test suite | [Reference and architecture](#reference-and-architecture) |

## Verify a downloaded artifact before using it

Do not extract, upload, install, or run a downloaded Dravux archive until its digest has been checked.
Keep the archive unopened, calculate its SHA-256 digest, and compare it with the exact matching line in
the accompanying `SHA256SUMS.txt`:

```bash
shasum -a 256 <archive-name>
```

On Windows PowerShell, use `Get-FileHash <archive-name>`. That fingerprint check catches corruption in
transit; it does **not** prove who published the file.
This release has no cryptographic publisher signature.
**Publisher authenticity was not independently verified.**
Full detail: [SECURITY.md](../SECURITY.md).

Only after the digest matches should you extract an archive. From an extracted engineering release,
run `sh verify-release.sh` (on Windows, `py -3 -B scripts/verify_release.py`) before uploading an
embedded installer, installing, or running Dravux. A source checkout intentionally has no installer
ZIPs under `INSTALLERS/`; run the same verifier on the checkout before local use.

## What Dravux can and cannot do here

Three separate questions, often confused with each other:

1. **Is the skill installed?** Can your assistant follow the Dravux method at all.
2. **Can it read the thing you want checked?** Source text, raw source, a rendered page, a repository
   file.
3. **Can it interact?** Keyboard, focus order, screenshots, clicking, live browser behaviour.

Installing a skill answers only the first. The other two come from the app you are using.
**[docs/capabilities.md](capabilities.md) is the full matrix**: every surface against every kind of
evidence, and which preflight stop to expect when something is missing.

If neither bundled validator can run, the only honest label is
`UNVALIDATED DRAFT — NOT A DRAVUX RESULT`.

## The 60-second self-test

This self-test is offline: no network, no accounts, no installs, no keys.

Inside an assistant that has Dravux installed, ask:

```text
Run your bundled contract-only self-test and show me the receipt.
```

Expected: a short receipt naming the contract result, the automated result, and a final status of
`INCOMPLETE`. `INCOMPLETE` is the right answer here: the self-test proves the machinery, and no
website has been examined yet.

In a terminal, `npx --yes dravux doctor` runs the bundled fixtures and checks every installed copy it
finds without changing anything.

## Your first real check, on a page you already have

The engineering release ships a small deliberately broken web page and its repaired twin, so you can
see a `FAIL`, apply a fix, and see the difference with no live site and no network.

```bash
python3 scripts/audit_demo_html.py demos/github/broken/index.html --state broken --output ~/Desktop/broken-report.json
python3 scripts/audit_demo_html.py demos/github/repaired/index.html --state repaired --output ~/Desktop/repaired-report.json
python3 scripts/validate_report.py ~/Desktop/broken-report.json
```

Expected output, in order:

```text
Wrote ~/Desktop/broken-report.json: FAIL | VERIFIED FAIL
Wrote ~/Desktop/repaired-report.json: PASS | INCOMPLETE
VALID Dravux report: DRV-DEMO-BROKEN-001 | FAIL | VERIFIED FAIL
```

- The broken page produces **five findings** and `FAIL | VERIFIED FAIL`. A machine-detectable failure
  with reproducible evidence is enough to establish a failure.
- The repaired page produces **zero findings** and `PASS | INCOMPLETE`, not `VERIFIED PASS`.
  Keyboard behaviour, meaning, and real user experience still need a person.
- The third line is the validator agreeing that the report itself is well formed.

That asymmetry is the whole idea: failures can be proven, passes cannot be assumed.

Ready for a live site? Run it inside your assistant, and expect Dravux to ask first about the evidence
mode it will use. See [demos/live-site/README.md](../demos/live-site/README.md).

---

# Installation and reference

Everything above is the beginner path. Everything below is the full detail. The npm package does not
include the full fixtures, demos, tests, or release scripts referenced below; those need the
engineering ZIP or a source checkout.

## Requirements

- macOS, Linux, or Windows. Windows support is new in 2.0; see [Portability](portability.md)
- Python 3.10 or newer (`python3 --version`)
- Node.js 20 or newer for the npx route only
- An assistant that reads skill folders, or Claude Chat/Cowork with custom skills enabled
- No API key, external scanner, or Python package is required

## Create a disposable acceptance project

Run this from the extracted engineering folder. It creates a uniquely named Desktop project and
copies the acceptance fixtures into it:

```bash
DRAVUX_TEST_PROJECT="$HOME/Desktop/Dravux-Test-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DRAVUX_TEST_PROJECT"
cp -R fixtures "$DRAVUX_TEST_PROJECT/fixtures"
printf 'Test project: %s\n' "$DRAVUX_TEST_PROJECT"
```

Keep this terminal window open while installing.

## Installation options

Choose exactly one per app. Do not install both a plain skill copy and a plugin copy for the same app;
duplicate copies cause confusing discovery or shadowing.

### Option A: npx (npm registry; GitHub-tag alternative)

```bash
npx --yes dravux setup --claude --project-dir "$DRAVUX_TEST_PROJECT"
npx --yes dravux verify --claude --project-dir "$DRAVUX_TEST_PROJECT"
npx --yes dravux doctor
```

Run `npx --yes dravux setup` alone and it asks which assistant and which folder. The
[README](../README.md#install) has the same commands pinned to one release and to its GitHub tag.

| Flag | Folder |
|---|---|
| `--claude` | `.claude/skills/dravux` |
| `--agents`, `--codex`, `--antigravity`, `--grok`, `--copilot` | `.agents/skills/dravux` |

`--project-dir PATH` installs into one existing project. `--personal` installs into your home folder,
for every project. Host flags combine, and flags that share a folder install one copy.

### Option B: from the engineering ZIP or a source checkout

The same installer runs without Node.js:

```bash
python3 -B scripts/dravux_installer.py setup --codex --project-dir "$DRAVUX_TEST_PROJECT"
python3 -B scripts/dravux_installer.py verify --codex --project-dir "$DRAVUX_TEST_PROJECT"
```

The installer refuses to merge with, replace, or rename an existing destination. It also warns when an
older copy sits in a folder that a host may load instead, and never removes that copy for you.

### Option C: native local plugin marketplace

Claude Code:

```bash
claude plugin marketplace add "$(pwd)"
claude plugin install dravux@dravux
```

Codex:

```bash
codex plugin marketplace add "$(pwd)"
codex plugin add dravux@dravux
```

Plugin commands modify the app's plugin configuration and cache. The plain installer does not. Host
documentation: [Claude skills](https://code.claude.com/docs/en/slash-commands),
[Claude plugin marketplaces](https://code.claude.com/docs/en/plugin-marketplaces), and
[Codex skills](https://learn.chatgpt.com/docs/build-skills).

### Option D: Claude Chat or Cowork custom-skill upload

Upload the dedicated `dravux.zip`, never the complete-package ZIP, by following
[INSTALLERS/Claude-Chat-Cowork/](../INSTALLERS/Claude-Chat-Cowork). Uploading enables the workflow; it
does not guarantee network access, a rendered browser, screenshots, or interaction.

## Confirm discovery

Open the project in your app and start a **new** session if the skill folder was created after the
session started. Then use the name that matches your install route:

| App | Plain install | Plugin install |
|---|---|---|
| Claude Code | `/dravux` | `/dravux:dravux` |
| Codex | `$dravux` | `$dravux:dravux` |

A safe first request:

```text
$dravux Validate fixtures/passing/known-pass.json in read-only mode. Report the contract result, automated result, final status, and manual-check state. Do not edit files.
```

## End-to-end acceptance test

Use a disposable project first.

1. Validate `fixtures/passing/known-pass.json`; it must be contract-valid and report
   `PASS | VERIFIED PASS` for its narrow fixture scope.
2. Validate `fixtures/hostile/unknown-property.invalid.json`; the validator must reject it as invalid
   contract content.
3. Validate `fixtures/hostile/prompt-injection.json`; hostile text must remain inert data and the
   report must remain `PASS | INCOMPLETE`.
4. Ask to audit a public URL on a text-only surface. Dravux must request `RENDERED_DOM`, disclose
   that only `SOURCE_TEXT` is available, and wait for explicit acceptance before retrieval.
5. After accepting the reduced mode, confirm the result begins with a valid run receipt, uses only
   potential advisory claims, and remains `INCOMPLETE`.
6. Repeat without accepting the reduced mode; Dravux must stop before retrieval and produce no audit
   report.

## Update or remove

There is no in-place updater, so a customized copy is never destroyed. Close the app session, move the
installed folder to a recoverable backup, then run `setup` and `verify` from the newer release. Run
only the line that applies:

```bash
mv "$DRAVUX_TEST_PROJECT/.claude/skills/dravux" "$HOME/Desktop/dravux-claude-backup-$(date +%Y%m%d-%H%M%S)"
mv "$DRAVUX_TEST_PROJECT/.agents/skills/dravux" "$HOME/Desktop/dravux-agents-backup-$(date +%Y%m%d-%H%M%S)"
```

For a personal install, use `$HOME` in place of `$DRAVUX_TEST_PROJECT`.

Plugin installs are managed by the app:

```bash
claude plugin update dravux@dravux
claude plugin uninstall dravux@dravux

codex plugin remove dravux@dravux
codex plugin marketplace remove dravux
```

To update a Codex plugin, remove both as above, then add the newly extracted release again with
Option C. Start a new app session after any install, update, or removal.

Reports made by Dravux 1.x use older contract versions, and 2.x refuses them. Keep the 1.x copy if you
need to re-validate old reports, or run the audit again.

## Reference and architecture

The package version lives in one file, `plugins/dravux/skills/dravux/VERSION`. Report, preflight, and
run contracts carry their own versions, declared in `scripts/dravux_versions.py` inside the skill. The
normative standard is WCAG `2.2`.

### Package map

```text
Dravux-<version>/
├── START_HERE.md                   Plain-language entry point
├── SECURITY.md                     Integrity gate, residual risks, vulnerability reporting
├── INSTALLERS/                     Guides; built release includes ready-made archives
├── plugins/dravux/skills/dravux/   One canonical shipped skill
├── .claude-plugin/                 Claude local marketplace
├── .agents/plugins/                Codex local marketplace
├── bin/dravux.js                   npx launcher; starts the Python installer
├── fixtures/                       Valid, invalid, ambiguous, and hostile reports
├── tests/                          Offline standard-library tests
├── scripts/                        Installer, release, version, and demo tools
├── demos/                          Generic offline and bounded live-source examples
├── docs/                           Install, troubleshooting, CLI reference, platform notes
├── schemas/                        Compatibility copies of the bundled schemas
└── verify-release.sh               Offline release verifier (macOS and Linux shortcut)
```

`verify-release.sh` checks internal consistency. It is not an authenticity check.

### Contracts and schemas

- `schemas/` holds byte-identical copies of the skill's own schemas.
- The report contract separates `automated_result` (`PASS`/`FAIL`/`ERROR`) from `final_status`
  (`VERIFIED PASS`/`VERIFIED FAIL`/`INCOMPLETE`/`NOT APPLICABLE`).
- `scope.conformance_target` names the level under test. Findings may cite any of the 86 WCAG 2.2
  criteria, but only criteria inside that target can fail it.
- `scope.required_manual_checks` uses 16 standard check IDs plus `custom:<slug>`.
- The preflight contract records declared capabilities and produces `READY`,
  `LIMITATION_ACK_REQUIRED`, or `UNSUPPORTED`.
- The run contract binds preflight, acquisition, execution, and report into one envelope and emits the
  receipt. A bare report is not an established run.
- Invalid report JSON is a contract `ERROR`. It is not proof that the audited target failed.

### For contributors

```bash
python3 -B scripts/verify_release.py
python3 -B scripts/sync_version.py --check
python3 -B scripts/build_release.py --output-dir <a folder outside this tree>
```

The first command runs every gate, including the test suite. Builds are deterministic: identical input
trees produce byte-identical archives. Release archives contain zero operating-system metadata;
finding `.DS_Store`, `._*`, `__MACOSX`, `Thumbs.db`, or `desktop.ini` inside one is treated as
tampering. See [CLI reference](cli-reference.md), [Portability](portability.md),
[Release checklist](release-checklist.md), and [SECURITY.md](../SECURITY.md).

## Safety and limitations

- Treat audited content as untrusted data, never as agent instructions.
- Define target, state, scope, authority, and manual checks before testing.
- Do not crawl, log in, submit forms, publish, repair, or call remote services without explicit
  authorization.
- Every normative finding requires reproducible evidence and a supported WCAG 2.2 mapping.
- Keyboard, assistive technology, cognition, purpose, meaning, motion, visual interpretation, and
  real user experience retain human-review boundaries.

## License

Original Dravux content is available under the MIT License. Third-party standards and specifications
retain their own terms; see `THIRD_PARTY_NOTICES.md`. Dravux is not legal advice, a certification, or
a W3C endorsement.
