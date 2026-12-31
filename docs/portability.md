# Portability

Dravux runs the same Python code on macOS, Linux, and Windows. The meaning of a report must not depend
on the platform, and a platform that cannot do something safely refuses instead of doing it unsafely.

## Support matrix (honest)

| Layer | macOS | Linux | Windows |
|---|---|---|---|
| Report, preflight, and run validation | Supported | Supported | Supported |
| Installer (`setup`, `verify`, `doctor`) | Supported | Supported | New in 2.0 |
| Safe `output-dir` helper | Supported | Supported | New in 2.0 |
| Full offline test suite and release verifier | Supported | Supported | New in 2.0 |
| `verify-release.sh` shortcut | Supported | Supported | Use `py -3 -B scripts/verify_release.py` |

CI defines jobs for Ubuntu (Python 3.10 and 3.13, plus one run under `umask 002`), macOS (3.13), and
Windows (3.10 and 3.13). A configured job is not evidence of a passing run: check the results on the
exact release commit. Host-app discovery still needs a person to confirm it in each app.

## One adapter per platform

`plugins/dravux/skills/dravux/scripts/dravux_fs.py` is the only file that knows the operating system.

**macOS and Linux** open each folder by descriptor without following links, and publish the install
with a rename that fails if the destination exists. Ownership, group, and mode are checked on every
folder in the path.

**Windows** opens each folder without delete sharing, so another process cannot rename it mid-install,
asks the kernel where the open folder really is, and refuses junctions and other reparse points.
It also refuses reserved device names, trailing dots or spaces, and alternate data streams.
Windows has no POSIX modes; access follows the permissions the folder inherits from its parent.

## Linux exclusive rename

When libc provides `renameat2`, the installer uses it with `RENAME_NOREPLACE`.
If the wrapper is missing (including glibc before 2.28), it uses `libc.syscall` directly:

| Architecture | System call number |
|---|---|
| x86_64 | 316 |
| aarch64 | 276 |
| armv7 | 382 |
| i386 (also reported as i686 or i586) | 353 |
| ppc64le | 357 |
| s390x | 347 |
| riscv64 | 276 |

Any other architecture, `ENOSYS`, `EINVAL`, or inability to run the call causes refusal with
nothing installed. There is no fallback to a rename that can replace a destination.
For owner/group permission refusals, including macOS `staff`, see
[Troubleshooting](troubleshooting.md#installer-refused-an-owner-or-writable-parent).

## Design rules (keep these)

1. **Python standard library only.** Platform calls belong in `dravux_fs.py`, never in a validator.
2. **Paths in contracts are strings, not host paths.** Report and run JSON must not require a
   particular drive letter or separator to validate.
3. **Launchers stay thin.** `bin/dravux.js` and `verify-release.sh` find Python and hand over. They
   never decide what is safe.
4. **Demos and fixtures are portable text.** They must not embed maintainer home directories.
5. **Encode a platform rule in a unit test that runs everywhere.** Use a Windows CI job only for
   behavior that needs a real Windows filesystem.

## What is intentionally out of scope here

- A standalone GUI or browser extension (separate product layer; same contracts).
- Claiming that installing the skill grants a browser, network, or screen reader on any OS.
- Weakening a link, ownership, or refuse-overwrite check to make one platform easier.

## Related docs

- [SECURITY.md](../SECURITY.md): integrity gate, residual risks, vulnerability reporting
- [docs/capabilities.md](capabilities.md): what each assistant surface can actually obtain
- [START_HERE.md](../START_HERE.md): human install routes
