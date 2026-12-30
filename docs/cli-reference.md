# CLI reference

Dravux ships one installer and three skill entry points. All of them use Python 3.10+ and the standard
library, and none of them opens a network connection. The npx launcher also needs Node.js 20+.

| Program | Use it to |
|---|---|
| [`dravux`](#dravux-install-verify-and-diagnose) | Install, verify, and diagnose the skill |
| [`dravux_contract.py`](#dravux_contractpy-validate-a-report) | Validate one report |
| [`dravux_run.py`](#dravux_runpy-preflight-validate-or-place-output) | Check a session, validate a whole run, choose an output folder |
| [`dravux_probe.py`](#dravux_probepy-find-places-to-check) | List places in a source file that deserve a check |
| [Repository tools](#repository-tools) | Maintain and release Dravux |

## Artifact integrity gate

Before extracting, uploading, installing, or running a downloaded archive, keep it unopened,
calculate `shasum -a 256 <archive-name>`, and compare its exact entry in `SHA256SUMS.txt`.
Continue only when it matches. Same-channel checksums establish consistency, not publisher identity.
This release has no cryptographic publisher signature.
**Publisher authenticity was not independently verified.** See [SECURITY.md](../SECURITY.md).
From an extracted engineering ZIP or source checkout, run its `sh verify-release.sh` before use;
that file is absent from the npm launcher.

## Locate the scripts

Replace `<skill-root>` below with the installed `dravux` skill folder. In an engineering ZIP or
source checkout it is `plugins/dravux/skills/dravux`; in a project install it is
`.claude/skills/dravux` or `.agents/skills/dravux`.
Do not write reports inside the installed skill, checkout, or release tree.

## `dravux`: install, verify, and diagnose

```text
npx --yes dravux [setup|verify] [host flags] [--personal | --project-dir PATH]
npx --yes dravux doctor [--project-dir PATH]
python3 -B scripts/dravux_installer.py <the same arguments>
```

Every line runs the same Python program; the last needs the engineering ZIP or a source checkout.
`doctor` always checks every host and the home folder, so it refuses host flags and `--personal`. Give
`--personal` or `--project-dir` once; repeating either is a usage error.

| Command | Meaning |
|---|---|
| `setup` | Install. Also the default when only flags are given. In a terminal it asks for anything missing. |
| `verify` | Confirm an installed copy is safe, matches this package byte for byte, and runs on its own. |
| `doctor` | Read-only health check: Python, bundled fixtures, installed copies, detected hosts, extra copies. |

| Flag | Meaning |
|---|---|
| `--claude` | Use `.claude/skills/dravux`. |
| `--agents` | Use `.agents/skills/dravux`. |
| `--codex`, `--antigravity`, `--grok`, `--copilot` | Same folder as `--agents`. |
| `--personal` | Install into the home folder, for every project. |
| `--project-dir PATH` | Install into one existing project folder. |
| `-h`, `--help` | Show help and exit `0`. |

| Exit | Meaning |
|---|---|
| `0` | Done. For `doctor`, every installed copy it found is healthy. |
| `2` | Usage error, or you stopped at a question. |
| `3` | Node.js, Python, home folder, project folder, or bundled skill problem. Nothing was installed. |
| `4` | Unsafe or occupied destination. |
| `5` | Copy, validation, or publication failed; or an installed copy does not verify. |
| `128+n` | Stopped by signal `n`, after cleanup. |

`doctor` counts a host as detected only from a real signal: its command on `PATH`, or a settings file
the host writes. A leftover folder is never enough.

## `dravux_contract.py`: validate a report

```text
python3 -B <skill-root>/scripts/dravux_contract.py [-h] [--json] report
```

There are no subcommands. `report` is a required path to report JSON; `-` reads the complete JSON
from standard input. `--json` emits a machine-readable validation summary. `-h` / `--help` prints
help and exits without validation.

| Exit | Meaning |
|---|---|
| `0` | Report satisfies the contract. This alone does not establish an operational run or certify a target. |
| `1` | JSON loaded but violates the report contract, including hostile structures safely rejected during validation. |
| `2` | File/JSON loading failure, or command-line usage error. |

Successful text output is `VALID Dravux report: <audit_id> | <automated_result> | <final_status>`.
Invalid-report and load diagnostics go to standard error. With `--json`, summaries go to standard
output and contain `valid` and `errors`; loaded-report summaries also contain `audit_id`,
`automated_result` and `final_status`. Load-error JSON includes `exit_code: 2`; loaded-report JSON
has no `exit_code` field, so always read the process exit status.

## `dravux_run.py`: preflight, validate, or place output

```text
python3 -B <skill-root>/scripts/dravux_run.py preflight [-h] [--json] input
python3 -B <skill-root>/scripts/dravux_run.py validate [-h] [--json] input
python3 -B <skill-root>/scripts/dravux_run.py output-dir [-h] [--base BASE] [--audit-id AUDIT_ID] [--strict] [--json]
```

A subcommand is required. `-h` / `--help` is available at the top level and for each subcommand;
help exits `0`, while parser usage errors exit `2`. Put subcommand flags after the subcommand.
There is no separate receipt command: `validate` emits the receipt only after a valid run.

### `preflight`

`input` is a required preflight JSON path; `-` reads standard input. `--json` emits the decision
object instead of the text preflight summary. It validates the declared session and runs the bundled
validator self-test; it does not acquire or audit a target.

| Exit | Status | Meaning |
|---|---|---|
| `0` | `READY` | Valid preflight, bundled validator available, no unacknowledged evidence reduction. |
| `1` | `INVALID` | Contract violation, including a selected evidence mode beyond the declared capability ceiling. |
| `2` | `LOAD_ERROR` | File/JSON loading failure; parser usage errors also exit `2`. |
| `3` | `LIMITATION_ACK_REQUIRED` | Selected mode is weaker than requested and the user has not explicitly accepted it. Stop before acquisition. |
| `4` | `UNSUPPORTED` | Unsupported input, missing code execution/bundled files/validator capability, or failed bundled self-test. No audit result. |

Text prints `DRAVUX PREFLIGHT: <status>`, the validator self-test, and allowed/excluded claims;
contract errors go to standard error. The decision JSON includes `valid`, `status`, `exit_code`,
`validator_self_test`, `validator_detail`, `allowed_claims`, `excluded_claims` and `errors`.
`valid: true` can accompany exits `3` or `4`; it means the preflight is structurally valid, not ready.
A load-error object contains `valid`, `status`, `exit_code` and `errors` only.

### `validate`

`input` is a required operational-run envelope JSON path; `-` reads standard input. `--json` emits
a machine-readable validation result and, only when valid, its receipt. An envelope binds preflight,
acquisition, execution state, report, and an optional second-reviewer record (`roundtable`).

| Exit | Meaning |
|---|---|
| `0` | Run contract valid; emits `DRAVUX RUN RECEIPT` or the JSON receipt. |
| `1` | Run contract invalid, including invalid preflight or hostile structures safely rejected during validation. |
| `2` | File/JSON loading failure, or command-line usage error. |

A valid run can record incomplete execution, automated `ERROR`, or final `INCOMPLETE`; exit `0`
proves the envelope is valid, not that the audit passed. Preflight stops inside an envelope are
validation failures here (exit `1`), not standalone-preflight exits `3` or `4`.
JSON includes `valid`, `exit_code` and `errors`, plus `receipt` only on success. Load errors also
include `status: LOAD_ERROR`. Text errors go to standard error; text receipts go to standard output.
Preflight diagnostics name the JSON path, what was expected and the found value's escaped
representation, cut to 80 characters. Text receipts escape controls and formatting; JSON preserves
the authoritative contract values.

### `output-dir`

Creates a `dravux-audits` directory outside protected Dravux trees. It is the only subcommand here
that creates directories; it neither writes an audit nor validates a report.

| Flag | Meaning |
|---|---|
| `--base BASE` | Starting folder; defaults to the current folder. Paths are expanded and resolved. |
| `--audit-id AUDIT_ID` | Optional per-audit subfolder: 1–64 lowercase ASCII letters, digits or hyphens. |
| `--strict` | Refuse instead of redirecting when the starting folder is inside a protected tree. |
| `--json` | Emit the full placement result instead of a message followed by the output path. |
| `-h`, `--help` | Show subcommand help and exit `0` without creating a directory. |

| Exit | Status | Meaning |
|---|---|---|
| `0` | `CREATED` or `REDIRECTED` | Output directory is ready; it may be an existing safe directory. |
| `2` | `INVALID` | Invalid audit name or starting-folder input; parser usage errors also exit `2`. |
| `5` | `REFUSED` | Protected-tree refusal, unsafe filesystem condition, unsupported directory operations, or creation failure. |

Protected roots are detected by `SKILL.md` or `RELEASE_MANIFEST.json` markers of any type, including
directories and dangling symlinks. By default, a protected starting point redirects beside the
outermost protected root. Refusals fail closed. On text success the last line is the absolute output
path; failure diagnostics go to standard error. JSON fields are `command`, `status`, `exit_code`,
`base`, `guarded`, `guarded_root`, `output_dir`, `created` and `message`. JSON goes to standard output
even on refusal. Check the exit status and `created` before using `output_dir`.

## `dravux_probe.py`: find places to check

```text
python3 -B <skill-root>/scripts/dravux_probe.py [-h] [--json] source
```

`source` is one HTML, JSX, TSX, or CSS file. The file is read as text and never executed. Each line of
output is a lead: a WCAG criterion, a line number, and what to confirm. A lead is not a finding, and
zero leads is not a pass. `--json` emits the same leads as JSON.

| Exit | Meaning |
|---|---|
| `0` | The file was read. The number of leads does not change the exit code. |
| `2` | The file could not be read, or a usage error. |

## Repository tools

These need the engineering ZIP or a source checkout.

| Command | What it does |
|---|---|
| `python3 -B scripts/verify_release.py` | Runs every offline release gate. `sh verify-release.sh` is the same thing on macOS and Linux. |
| `python3 -B scripts/sync_version.py --check` | Fails if any file disagrees with the one package version. |
| `python3 -B scripts/sync_version.py --set X.Y.Z` | Changes the version everywhere it appears. |
| `python3 -B scripts/build_release.py --output-dir DIR` | Builds the release archives in a new folder outside the tree. |
| `python3 -B scripts/export_site_facts.py --out FILE` | Writes version, criteria, and check counts as JSON for a website. |
| `python3 -B scripts/make_agent_litmus_kit.py --out DIR` | Writes a folder for testing Dravux inside another agent. Without `--out` it only lists the contents. |

## Interpretation and limits

Validation exits are separate from accessibility verdicts. Never turn a schema error into a target
failure, or an automated `PASS` into `VERIFIED PASS` while manual checks remain. If the bundled
validator cannot run, label the answer `UNVALIDATED DRAFT — NOT A DRAVUX RESULT`.

All validation stays offline. A hostname resolving to an internal IP can pass a literal URL check;
DNS resolution is permanently outside the validator. Acquisition tooling must enforce the separate
DNS/redirect policy in [SECURITY.md](../SECURITY.md). See [Troubleshooting](troubleshooting.md) for
refusals.
