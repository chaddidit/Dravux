# Release Checklist

Every box is a release-time gate. Do not inherit a check mark from an earlier source tree or from the
builder's own review; record fresh evidence after the final edit and require independent verification.

## Artifact order and authenticity

Canonical policy: [SECURITY.md](../SECURITY.md). Release gates below must stay consistent with it.

- [ ] Before extracting, uploading, installing, or running any downloaded archive, calculate its SHA-256 digest and compare it with the exact matching entry in the accompanying `SHA256SUMS.txt`; stop on mismatch
- [ ] Confirm the same-channel checksum, embedded manifest, and internal release record are described only as corruption/internal-consistency checks, never publisher authentication
- [ ] Record that this release has no cryptographic publisher signature
- [ ] Record this disclosure for every route without an independently trusted digest, signature, or provenance: Publisher authenticity was not independently verified.
- [ ] Only after the outer archive digest matches, extract it and run `sh verify-release.sh` before any embedded installer is uploaded, installed, or run
- [ ] Confirm the source checkout contains guides but no installer ZIPs; only a built engineering release injects them

## Quick self-test

From the source checkout or extracted release root, run:

```bash
sh verify-release.sh
```

Fully offline; no credentials, network access, or package installs are required. Exit code `0` is
success, and the last line starts with `VERIFIED: Dravux`. This command already covers the manifest,
version agreement, schema parity, archive safety, forbidden content, installer behavior, and the full
test suite, so the gates below list only what it cannot prove.

## Gates a person or a remote system must confirm

- [ ] The version was changed with `scripts/sync_version.py --set`, and `CHANGELOG.md` describes it
- [ ] The full CI matrix passes on the exact source commit, including both Windows jobs; distinguish infrastructure failures from executed checks
- [ ] `setup`, `verify`, and `doctor` work on a real Windows computer, not only in CI
- [ ] Each supported host discovers the skill in a new session and runs the bundled self-test
- [ ] The litmus kit from `scripts/make_agent_litmus_kit.py` passes in at least one agent outside the build team
- [ ] Every `uses:` line in `.github/workflows/` pins a commit SHA that matches the tag named beside it
- [ ] The npm trusted publisher for this repository and `publish-npm.yml` is configured on npmjs.com
- [ ] The GitHub release is a stable release from the start; a prerelease never publishes to npm, and promoting one later does not either
- [ ] After publication, `npx --yes dravux doctor` works from the registry, and every asset on the GitHub release matches `SHA256SUMS.txt`
- [ ] Manual accessibility review of docs and demo assets is complete
- [ ] Third-party notices match the package references; originality review is an owner check
- [ ] Reconcile the release inventory against `git status` before committing; the manifest is built from the working tree
- [ ] Publication target and external actions are separately approved

## Truthful release claims

State only what the package actually enforces.

- Contract strings reject all C0 controls (including TAB, LF and CR), DEL, all C1 controls, Unicode line/paragraph separators, U+202A–U+202E, U+2066–U+2069, U+061C, U+200E and U+200F, even with visible text. ZWJ, ZWNJ and soft hyphen remain allowed. Text receipts escape controls and Unicode formatting characters, while JSON preserves the original contract values.
- Bounded JSON ingress is a shipped operational control: input is capped at 4 MiB, each decoded string and object key at 262,144 characters, and numeric tokens at 128 characters, with additional depth, item, and structural-token limits. The schemas do not publish `maxLength`, so schema inspection alone does not describe these loader limits.
- No automated result is a complete accessibility result, and an ordinary Chat attachment is not an installation.
- npm provenance, when present, shows which workflow built the npm package. It is not a signature on the ZIP files.
