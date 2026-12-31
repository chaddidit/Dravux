# Start here

Dravux checks websites and web content for accessibility problems — the barriers that stop people
who use screen readers, keyboards, magnification, captions, or reduced motion from using a page.

It works as an add-on for an AI assistant. You describe what you want checked, and Dravux keeps the
assistant honest: it states up front what it can and cannot see, it separates "the automated check
passed" from "a person verified this", and it refuses to invent evidence.

**Dravux is not a scanner you point at a URL and walk away from.** It is a discipline for an
assistant you already use. If the assistant cannot reach a page, Dravux says so instead of guessing.

## Pick the description that sounds like you

| You are... | Go to | Time |
|---|---|---|
| Using Claude in a browser or in Cowork, uploading after a short integrity check | [Path 1](#path-1--claude-chat-or-cowork-upload-after-verification) | 10 minutes |
| Using the Codex or ChatGPT desktop app, mostly clicking, plus two short commands to paste | [Path 2](#path-2--codex-or-chatgpt-desktop-app-mostly-clicking) | 10 minutes |
| Comfortable in Terminal, using Claude Code or the Codex command line | [Path 3](#path-3--claude-code-or-codex-command-line) | 5 minutes |
| Maintaining, packaging, or reviewing Dravux itself | [Path 4](#path-4--maintainer-or-developer) | 15 minutes |

The bundled validators and self-tests are offline and need no password, card, or API key.
The npx route downloads the published launcher; installing copies the skill into your chosen project
or personal folder.

## Verify the artifact before any route

Do not extract, upload, install, or run a downloaded archive first. Keep it unopened, calculate its
SHA-256 digest with `shasum -a 256 <archive-name>`, and compare the result with that archive's exact
line in the accompanying `SHA256SUMS.txt`. Only after it matches should you extract or use it. From an
extracted engineering release, run `sh verify-release.sh` (on Windows,
`py -3 -B scripts/verify_release.py`) before uploading an embedded installer, installing, or running
Dravux.

That fingerprint check catches corruption in transit; it does **not** prove who published the file.
This release has no cryptographic publisher signature.
**Publisher authenticity was not independently verified.**
Details: [SECURITY.md](SECURITY.md).

A source checkout intentionally contains no installer ZIPs. Run `sh verify-release.sh` before local
use, and obtain the separately published `dravux.zip` or OpenAI plugin-source ZIP for a route that
needs an archive. Maintainers can generate release candidates outside the source tree with
`python3 -B scripts/build_release.py --output-dir <outside folder>`.

---

## Path 1 — Claude Chat or Cowork (upload after verification)

**What you need:** a Claude account where you can turn on code execution.

**First:** complete [the integrity check above](#verify-the-artifact-before-any-route). It uses a
couple of commands in a terminal. The upload itself happens in the Claude app.

**What to open:** the folder `INSTALLERS/Claude-Chat-Cowork/` inside this package. It contains one
file to upload, `dravux.zip`, and a short page of instructions in an extracted published release.
In a source checkout the folder intentionally contains only the guide; obtain the separately
published `dravux.zip` instead.

**Before you start:** some organization plans and admin settings turn custom skills or code execution
off entirely, and if yours does the upload option may be missing or greyed out — this is an account
setting Dravux cannot change, so ask whoever administers your Claude account to enable custom skills
and code execution.

**What to do:**

1. In Claude, open **Customize > Skills** — the screen where skills are uploaded. Depending on your
   version it may sit under Settings and be labelled Capabilities; look for the skills screen.
2. Make sure code execution is turned on for your account. Dravux checks its own work by running a
   small bundled program, so without it there is nothing to upload into.
3. Choose **+ > Create skill > Upload a skill**.
4. Upload `dravux.zip`, switch Dravux on, and start a new conversation.
5. In that new conversation, type: `Run your bundled contract-only self-test and show me the result.`

**What success looks like:** Dravux replies with a short receipt naming the contract result, the
automated result, and the final status. The final status will say `INCOMPLETE` — that is correct.
A self-test proves the machinery works; it does not certify a website.

**Where reports go:** into the conversation, and into files you download yourself. Dravux never
writes into its own installed folder.

**Honest limit:** uploading the skill gives Claude the Dravux method. It does not give Claude a web
browser, a screen reader, screenshots, or the ability to click things on a live page. Dravux checks
what the session can actually do before every audit and tells you what it found.

---

## Path 2 — Codex or ChatGPT desktop app (mostly clicking)

**What you need:** the Codex or ChatGPT desktop app with plugin support.

**What to open:** the folder `INSTALLERS/Codex-ChatGPT/` inside this package.

**What to do:** follow the short page in that folder. It walks you through adding this package as a
local plugin source and installing Dravux from it — two short commands to copy into a terminal —
then starting a fresh session so the app notices the new plugin.

**What success looks like:** typing `$dravux` in the app offers Dravux. Ask it for the bundled
self-test first, before any real website.

**Where reports go:** into the conversation, and into a folder you choose. See
[Where did my report go?](docs/troubleshooting.md#where-did-my-report-go) if you cannot find one.

**Honest limit:** ordinary ChatGPT Chat has no plugin route at all. Attaching these files to a chat
gives the assistant reading material, not a working Dravux installation, and any answer produced
that way is an unvalidated draft.

---

## Path 3 — Claude Code or Codex command line

**What you need:** Python 3.10 or newer, Node.js 20 or newer, and a terminal on macOS, Linux, or Windows.

**What to do:** create your project folder first, then run:

```bash
npx --yes dravux setup --claude --project-dir "$HOME/Desktop/Dravux-Test"
npx --yes dravux verify --claude --project-dir "$HOME/Desktop/Dravux-Test"
```

Swap `--claude` for `--codex`, `--antigravity`, `--grok`, or `--copilot`. Or run
`npx --yes dravux setup` alone and answer its questions. Setup refuses to overwrite anything that
already exists.

**What success looks like:** installation succeeds and verification confirms the installed copy
matches the shipped copy byte for byte. To pin one release or use its GitHub tag instead, copy the
commands in the [README](README.md#install).
From a verified engineering ZIP or source checkout, run `python3 -B scripts/dravux_installer.py setup`
with the same flags. That package's earlier `sh verify-release.sh` gate ends with a line that starts
`VERIFIED: Dravux`. The npm package does not include that release verifier.

If something looks wrong later, `npx --yes dravux doctor` checks this computer without changing it.

**Where reports go:** a `dravux-audits` folder outside the installed skill and outside this package.
Ask for the exact location with:

```bash
python3 <skill-root>/scripts/dravux_run.py output-dir
```

**Read next:** [Install and reference](docs/install.md#the-60-second-self-test) for the
60-second self-test and the first website test (engineering ZIP or source checkout).

---

## Path 4 — Maintainer or developer

Run the distribution verifier, the derived-file check, and the full offline suite with one command:

```bash
python3 -B scripts/verify_release.py
```

Then read, in order: [Install and reference](docs/install.md#reference-and-architecture),
[docs/portability.md](docs/portability.md), [docs/release-checklist.md](docs/release-checklist.md),
[SECURITY.md](SECURITY.md), and [docs/capabilities.md](docs/capabilities.md) for exactly which surface
can do which kind of acquisition.

Release archives are built with `scripts/build_release.py`. Builds are deterministic: the same tree
produces byte-identical archives every time.

---

## If something stops you

Go to [Troubleshooting](docs/troubleshooting.md). It is organised by what you saw on
screen, not by what the internals are called. The most common surprise —
`LIMITATION_ACK_REQUIRED`, where Dravux stops and asks before auditing — is Dravux working
correctly, not an error.
