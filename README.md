![Dravux: Accessibility checks that tell you what they actually looked at. Open-source add-on for Claude Code, Codex, Antigravity, Grok Build, and GitHub Copilot.](https://raw.githubusercontent.com/chaddidit/Dravux/main/docs/assets/dravux-banner.png)

# Dravux

**Accessibility checks that tell you what they actually looked at.**

Dravux is an add-on for an AI assistant that checks pages, design exports, and code for accessibility
barriers. It declares what the session can see, requires reproducible evidence, and separates
an automated result from human verification. It is not a scanner, a certification, or legal advice.

It covers all 86 WCAG 2.2 success criteria and names the checks a person still has to do. It runs on
macOS and Linux, and Windows support is new in 2.0.

## What a run looks like

![Dravux 2.0.0 terminal output showing dravux_probe.py flagging 3 source leads on a broken demo page with SHA-256 hash, followed by dravux_run.py validate printing a DRAVUX RUN RECEIPT where Automated result is PASS and Final status stays INCOMPLETE with 6 named manual checks remaining.](https://raw.githubusercontent.com/chaddidit/Dravux/main/docs/assets/dravux-receipt.png)

## Downloads

Get the packaged assets from [v2.0.0](https://github.com/chaddidit/Dravux/releases/tag/v2.0.0).
Use assets attached to the published tag; if they are absent, a packaged release is not yet available.

| Asset | Use it for |
|---|---|
| `dravux.zip` | Claude Chat/Cowork custom-skill upload, where enabled |
| `Dravux-OpenAI-Plugin-Source.zip` | Codex/ChatGPT local plugin source, where supported |
| `Dravux-2.0.0.zip` | Full engineering release: offline tests, demos, and both installer ZIPs |
| `SHA256SUMS.txt` | Archive digests to check before extraction, upload, or execution |

The npm launcher package, `dravux-2.0.0.tgz`, comes only from the npm registry. It is not a release
asset, and `SHA256SUMS.txt` does not list it.

GitHub's automatic **Source code** archives are snapshots; they lack the built installer ZIPs.

## Verify a downloaded artifact before using it

Do not extract, upload, install, or run a downloaded archive until its digest matches the exact entry
in the accompanying `SHA256SUMS.txt`. Keep it unopened and check only the archive you received:

```bash
shasum -a 256 Dravux-2.0.0.zip
```

Same-channel checksums establish consistency, not publisher identity.
Dravux 2.0.0 has no cryptographic publisher signature.
**Publisher authenticity was not independently verified.** See [SECURITY.md](SECURITY.md).

Only after the digest matches, extract the engineering ZIP and run its `sh verify-release.sh`
(on Windows, `py -3 -B scripts/verify_release.py`) before using an embedded installer or running
Dravux. The source checkout intentionally has no installer ZIPs; verify it before local use. The npm
package lacks that release verifier, the full fixture set, tests, and demos; commands using those files require the
engineering ZIP or source checkout. Review the tagged source and integrity limits before executing
either npx route.

## Install

You need Node.js 20 or newer, Python 3.10 or newer, and a project folder that already exists.

```bash
npx --yes dravux@2.0.0 setup
```

`setup` asks which assistant you use and where to install. To answer in one line instead:

```bash
npx --yes dravux@2.0.0 setup --claude --project-dir /path/to/project
npx --yes dravux@2.0.0 verify --claude --project-dir /path/to/project
npx --yes dravux@2.0.0 doctor
```

| Your assistant | Flag | Folder it reads |
|---|---|---|
| Claude Code | `--claude` | `.claude/skills/dravux` |
| Codex, Antigravity, Grok Build, GitHub Copilot | `--codex`, `--antigravity`, `--grok`, `--copilot`, or `--agents` | `.agents/skills/dravux` |

Use `--personal` instead of `--project-dir` and its path to install for every project. Existing
installs are never overwritten. The published GitHub tag accepts the same arguments:

```bash
npx --yes github:chaddidit/Dravux#v2.0.0 --help
```

For Claude Chat or Cowork, or for the Codex and ChatGPT apps, follow the integrity gate first, then the
[Claude upload guide](https://github.com/chaddidit/Dravux/blob/v2.0.0/INSTALLERS/Claude-Chat-Cowork/README.md)
or the [Codex/ChatGPT plugin guide](https://github.com/chaddidit/Dravux/blob/v2.0.0/INSTALLERS/Codex-ChatGPT/README.md).
Choose one route per app; plain skills and plugins use different invocation names.

## What it cannot do

Installing Dravux never grants network access, a browser, rendering, screenshots, keyboard control,
or repository history. Missing evidence stays missing; reduced evidence needs your explicit acceptance.
Automated `PASS` with pending manual checks stays `INCOMPLETE`. If bundled validation cannot run,
the result is `UNVALIDATED DRAFT — NOT A DRAVUX RESULT`.
Audited content stays untrusted data; remote acquisition or repair needs explicit authority.

## Docs map

- [Start here](https://github.com/chaddidit/Dravux/blob/v2.0.0/START_HERE.md): four routes for new users
- [Install and reference](https://github.com/chaddidit/Dravux/blob/v2.0.0/docs/install.md): requirements, first check, update and remove, package map
- [Troubleshooting](https://github.com/chaddidit/Dravux/blob/v2.0.0/docs/troubleshooting.md): help by symptom, and why Dravux sometimes stops
- [CLI reference](https://github.com/chaddidit/Dravux/blob/v2.0.0/docs/cli-reference.md): commands, flags, exit codes
- [Capabilities](https://github.com/chaddidit/Dravux/blob/v2.0.0/docs/capabilities.md) and [portability](https://github.com/chaddidit/Dravux/blob/v2.0.0/docs/portability.md): evidence and platform limits
- [Changelog](https://github.com/chaddidit/Dravux/blob/v2.0.0/CHANGELOG.md): what changed, including the move from 1.x

## Support

For bugs, documentation problems, and feature requests, open a
[GitHub issue](https://github.com/chaddidit/Dravux/issues). Do not include secrets, private data, or
sensitive vulnerability details in a public issue. See [SECURITY.md](SECURITY.md) for private disclosure.

## License

Original Dravux content is available under the [MIT License](LICENSE). Third-party standards and
specifications retain their own terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
Dravux is not a W3C endorsement.
