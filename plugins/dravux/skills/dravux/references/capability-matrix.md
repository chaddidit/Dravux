# Capability Matrix

What each surface can and cannot do, carried inside the skill so a standalone upload stays complete.

## The rule behind every row

Installing, uploading, or invoking this skill lets an assistant find the instructions. It cannot grant network access, a browser, a rendered page, a DOM or accessibility tree, computed styles, screenshots, keyboard or pointer control, repository metadata, credentials, or a connector. Those come from the host product and from what the user has enabled. Declare what the session has demonstrated, never what the surface can usually do.

Keep three layers separate in every statement:

- **A. Running the skill:** discovery, bundled files, code execution, validator execution.
- **B. Repository evidence:** files, history, pull requests, issues.
- **C. Live pages:** rendering, DOM, styles, screenshots, scripted interaction.

A fact about one layer never answers a question about another.

## Evidence modes

| Mode | Minimum evidence | Allowed conclusion |
|---|---|---|
| `CONTRACT_ONLY` | A supplied report and the bundled validator | Report structure only; no claim about a target |
| `FILE_STATIC` | A supplied file and a parser that can read it | Static observations within the parser's limits |
| `SOURCE_TEXT` | Converted text or Markdown | Potential advisory hypotheses only; always `INCOMPLETE` |
| `RAW_SOURCE` | Exact HTML or source with an acquisition receipt | Static markup findings; no rendered or interaction claim |
| `RENDERED_BROWSER` | A rendered page and recorded screenshots | Visual observations; no unrecorded DOM semantics |
| `RENDERED_DOM` | Rendered DOM, accessibility tree, or computed styles | Tool-supported rendered checks; manual checks remain |
| `INTERACTIVE` | Rendered DOM and scripted interaction | Scripted behavior only; not human or assistive-technology proof |

## Choose the mode

Apply in order, without deliberating:

1. Set `requested_mode` from the request. A website audit is at least `RENDERED_DOM`; preflight rejects less for a `WEBSITE` target.
2. Set the ceiling from the demonstrated acquisition capability: `NONE` -> `CONTRACT_ONLY`, `FILES_ONLY` -> `FILE_STATIC`, `CONVERTED_TEXT` -> `SOURCE_TEXT`, `RAW_SOURCE` -> `RAW_SOURCE`, `RENDERED_BROWSER` -> `RENDERED_BROWSER`, `RENDERED_DOM` -> `RENDERED_DOM`, `INTERACTIVE_BROWSER` -> `INTERACTIVE`.
3. Set `selected_mode` to the strongest mode at or below both. Selecting above the ceiling returns `INVALID` (exit `1`).
4. Missing code execution, bundled files, or validator execution returns `UNSUPPORTED` (exit `4`), whatever the acquisition capability.
5. A selected mode below the requested one, without the user's acknowledgement, returns `LIMITATION_ACK_REQUIRED` (exit `3`).
6. Otherwise the result is `READY` (exit `0`).

## When preflight stops

For `LIMITATION_ACK_REQUIRED`, tell the user five things before asking:

- the requested mode;
- the selected mode, and the capability that is missing;
- what the selected mode can support;
- the claims and manual checks it leaves open;
- that this correct capability stop is not a failed audit, and nothing has been claimed about the target.

Offer both next actions: accept the reduced mode and its limits, or move the audit to a surface with the missing capability. Without acceptance, do not acquire the target or produce a report. Never set the acknowledgement for the user.

For `UNSUPPORTED`, return `UNVALIDATED DRAFT — NOT A DRAVUX RESULT` and the exact next action.

## Values

- **Works:** available with the normal setup for that surface.
- **Connect:** the user must enable or connect something first; until then, declare it absent.
- **No -> `STATUS`:** unavailable; `STATUS` is the preflight result the user will see.

## Layer A: running the skill

**Before you upload anything to Claude Chat or Cowork:** some organization plans and admin settings turn custom skills or code execution off entirely. If yours does, the upload option may be missing or greyed out, and with code execution off Dravux stops at `UNSUPPORTED`. Dravux cannot change that setting. Ask whoever administers the Claude account to enable custom skills and code execution.

| Surface | Install path | Code execution | Bundled validators |
|---|---|---|---|
| Claude Chat / Cowork | Upload `dravux.zip` in the skills settings screen (Settings > Capabilities > Skills, labeled Customize > Skills in some versions) | Connect: custom skills require code execution | Works once code execution is on |
| Claude Code | `.claude/skills/dravux/`, `~/.claude/skills/dravux/`, or plugin | Works | Works |
| Claude Code + connected browser | As Claude Code, plus a connected browser capability | Works | Works |
| Claude in Chrome | Not a skill host; adds live pages to a host Claude surface | Inherited from the host | Inherited; if the host cannot run them, No -> `UNSUPPORTED` |
| Codex / ChatGPT desktop | Local plugin marketplace, or `.agents/skills/dravux/` | Works in Codex mode; varies in Work mode | Works wherever code execution works |
| Codex CLI | `.agents/skills/dravux/` or `~/.agents/skills/dravux/` | Works | Works |
| Antigravity, Grok Build, GitHub Copilot | `.agents/skills/dravux/` or `~/.agents/skills/dravux/` | Varies by host; declare what the session shows | Works wherever code execution works |

ChatGPT on the web can use Dravux only after the plugin is shared to that workspace or publicly published; the plugin-source ZIP is not a one-click web installer. Ordinary ChatGPT Chat has no plugin route. An attached folder there is conversation context only, so return `UNVALIDATED DRAFT — NOT A DRAVUX RESULT` when the bundled validators cannot run.

## Layer B: repository evidence

| Surface | Selected repository files | Commit history, pull requests, issues |
|---|---|---|
| Claude Chat / Cowork | Connect: GitHub integration, file names and contents only | No -> `LIMITATION_ACK_REQUIRED` |
| Claude Code, Codex, and other local agents | Works from a local checkout | Connect: the user's own clone, authorized CLI, or connector |
| Claude in Chrome | Works as rendered pages | Connect: readable as rendered pages, never as repository metadata |

Read [live-url-and-github.md](live-url-and-github.md) before promising any repository evidence.

## Layer C: live website acquisition

| Surface | `SOURCE_TEXT` | `RAW_SOURCE` | `RENDERED_BROWSER`, `RENDERED_DOM`, `INTERACTIVE`, screenshots |
|---|---|---|---|
| Claude Chat / Cowork | Connect (account and policy dependent) | Connect (only if a session tool returns unconverted source) | Connect with a browser capability; else No -> `LIMITATION_ACK_REQUIRED` |
| Claude Code | Connect (permitted fetch tool) | Connect for remote; local files always | No -> `LIMITATION_ACK_REQUIRED` |
| Claude Code + connected browser | Works | Works | Works; confirm in every session |
| Claude in Chrome | Works | Works | Works |
| Codex / ChatGPT desktop, Codex CLI | Connect (sandbox network is off by default) | Connect (same condition) | No -> `LIMITATION_ACK_REQUIRED` |
| Antigravity, Grok Build, GitHub Copilot | Connect (declare only what the session shows) | Connect (same condition) | Connect with a browser capability; else No -> `LIMITATION_ACK_REQUIRED` |

Official product references:

- Custom skills in Claude: <https://support.claude.com/en/articles/12512180-use-skills-in-claude>
- Claude in Chrome: <https://support.claude.com/en/articles/12012173-get-started-with-claude-in-chrome>
- Claude Code skills: <https://code.claude.com/docs/en/slash-commands>
- Codex and ChatGPT skills: <https://learn.chatgpt.com/docs/build-skills>
- Codex and ChatGPT plugins: <https://learn.chatgpt.com/docs/build-plugins>
