"""Directory operations that must never be redirected: publishing an install and creating audit output.

Two adapters share one interface. _PosixOps binds each step to directory descriptors opened without
following links. _WindowsOps holds directory handles that block renames and asks the kernel where they
really are. system_ops() picks the adapter; callers never branch on the platform.
"""

import ctypes
import json
import ntpath
import os
import platform
import re
import secrets
import shlex
import shutil
import stat
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Tuple

try:
    import grp
    import pwd
except ImportError:  # Native Windows has neither module; _WindowsOps never needs them.
    grp = pwd = None


SKILL_NAME = "dravux"
STAGING_PREFIX = ".dravux-install."
OUTPUT_DIR_NAME = "dravux-audits"
GUARD_MARKERS = ("SKILL.md", "RELEASE_MANIFEST.json")
_INVISIBLE_FORMAT = "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"
_REPARSE_POINT = 0x400


class UnsafeDirectoryError(ValueError):
    """An install directory whose owner, mode, or type could let someone else redirect the install."""


class SpecialFileError(OSError):
    """A symlink, junction, device, socket, or FIFO where only plain files and folders belong."""


def _quoted(value: Any) -> str:
    return json.dumps(str(value))


def validate_path_text(value: str) -> None:
    """Refuse characters that could forge or reorder a printed path."""
    for character in value:
        category = unicodedata.category(character)
        if category in ("Cc", "Cs", "Zl", "Zp") or character in _INVISIBLE_FORMAT:
            codepoint = f"U+{ord(character):04X}"
            if category == "Cs":
                raise ValueError(f"The folder name is not valid UTF-8: contains {codepoint}")
            raise ValueError(
                f"The folder path contains {codepoint}, a line break, tab, or invisible control "
                "or text-direction character. Choose a folder with a plain name"
            )


def guarded_roots(base: Path) -> List[Path]:
    """Every directory from base upward that carries a Dravux tree marker, innermost first.

    An installed skill, a source checkout, and an extracted release all carry at least one marker.
    Audit output written inside such a tree contaminates the files a manifest verification checks.
    """
    roots: List[Path] = []
    for candidate in (base,) + tuple(base.parents):
        for marker in GUARD_MARKERS:
            try:
                (candidate / marker).lstat()
            except FileNotFoundError:
                continue
            except OSError:
                pass  # Unreadable markers cannot establish that output here is safe.
            roots.append(candidate)
            break
    return roots


def _identity(status: os.stat_result) -> Tuple[int, int]:
    return status.st_dev, status.st_ino


def _is_reparse(status: Any) -> bool:
    return bool(getattr(status, "st_file_attributes", 0) & _REPARSE_POINT)


def scan_tree(root: str) -> Dict[str, os.stat_result]:
    """Map each relative path under root to its lstat result, refusing links and special files."""
    def failed(error: OSError) -> None:
        raise error

    entries = {".": os.lstat(root)}
    for parent, directories, files in os.walk(root, onerror=failed, followlinks=False):
        for name in directories + files:
            path = os.path.join(parent, name)
            entries[os.path.relpath(path, root)] = os.lstat(path)
    for relative, status in entries.items():
        if _is_reparse(status) or not (stat.S_ISDIR(status.st_mode) or stat.S_ISREG(status.st_mode)):
            raise SpecialFileError(f"symlink or special file: {_quoted(relative)}")
    return entries


def system_ops() -> Any:
    return _WindowsOps() if os.name == "nt" else _PosixOps()


# --- POSIX -------------------------------------------------------------------------------------------


def _directory_flags() -> int:
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _is_superuser(name: str) -> bool:
    try:
        return pwd.getpwnam(name).pw_uid == 0
    except KeyError:
        return False


def _group_write_problem(status: os.stat_result, private_group: bool) -> str:
    """Why this group-writable entry is unsafe, or an empty string for the user's own private group."""
    owner = os.getuid()
    if not private_group:
        return "group-writable entries are not allowed here"
    if status.st_uid != owner:
        return "group-writable entry must have the current user as owner"
    if status.st_gid != os.getgid():
        return "group-writable entry must use the user's primary group"
    try:
        user = pwd.getpwuid(owner).pw_name
        members = grp.getgrgid(status.st_gid).gr_mem
        # Primary-group members need not appear in gr_mem. Root can already write anywhere, and macOS
        # lists it in the default "staff" group, so its membership adds no exposure.
        shared = any(member != user and not _is_superuser(member) for member in members) or any(
            account.pw_gid == status.st_gid and account.pw_uid not in (owner, 0) for account in pwd.getpwall()
        )
    except (KeyError, OSError):
        return "could not verify private primary group membership"
    return "primary group has another account as a member" if shared else ""


def check_entry(
    status: Any, path: str, installed: bool = False, private_group: bool = False, user_owned: Any = None
) -> None:
    """Refuse an entry another account could change, or one that carries a special mode bit.

    Setup and verify share every rule, so setup never publishes a copy that verify then rejects.
    installed refuses root as an owner unless user_owned says otherwise.
    """
    user_owned = installed if user_owned is None else user_owned
    owner = os.getuid()
    if status.st_uid not in ({owner} if user_owned else {owner, 0}):
        required = f"the current user (uid {owner})" + ("" if user_owned else " or root (uid 0)")
        raise UnsafeDirectoryError(f"{path} is owned by uid {status.st_uid}; must belong to {required}")
    special = [
        change
        for bit, change in ((stat.S_ISUID, "u-s"), (stat.S_ISGID, "g-s"), (stat.S_ISVTX, "o-t"))
        if status.st_mode & bit
    ]
    if special:
        raise UnsafeDirectoryError(
            f"setuid, setgid or sticky bit on {path}; remove it with chmod {','.join(special)} {shlex.quote(path)}"
        )
    if status.st_mode & 0o002:
        raise UnsafeDirectoryError(
            f"world-writable install entry: {path}; remove world write with chmod o-w {shlex.quote(path)}"
        )
    if status.st_mode & 0o020:
        problem = _group_write_problem(status, private_group)
        if problem:
            raise UnsafeDirectoryError(f"{problem}: {path}; remove group write with chmod g-w {shlex.quote(path)}")


def exclusive_rename(parent: int, source: str) -> None:
    """Atomic directory publication, refusing every existing destination type."""
    libc = ctypes.CDLL(None, use_errno=True)
    arguments = (parent, os.fsencode(source), parent, os.fsencode(SKILL_NAME), 1)
    argument_types = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    if sys.platform.startswith("linux"):
        try:
            rename = libc.renameat2
        except AttributeError:
            machine = platform.machine()
            number = {"x86_64": 316, "aarch64": 276, "armv7": 382, "armv7l": 382,
                      "i386": 353, "i686": 353, "i586": 353,
                      "ppc64le": 357, "s390x": 347, "riscv64": 276}.get(machine)
            if number is None:
                raise OSError("atomic exclusive rename unsupported on architecture " + machine)
            try:
                rename = libc.syscall
            except AttributeError:
                raise OSError("atomic exclusive rename syscall is unavailable")
            arguments = (number,) + arguments
            argument_types = [ctypes.c_long] + argument_types
    elif sys.platform == "darwin":
        rename = libc.renameatx_np
        arguments = arguments[:-1] + (4,)  # Darwin RENAME_EXCL; Linux uses RENAME_NOREPLACE (1).
    else:
        raise OSError("atomic exclusive rename is unsupported on this platform")
    try:
        rename.argtypes = argument_types
        rename.restype = ctypes.c_long if len(arguments) == 6 else ctypes.c_int
        result = rename(*arguments)
    except (AttributeError, TypeError, ctypes.ArgumentError) as error:
        raise OSError("atomic exclusive rename is unavailable: " + str(error))
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, "atomic exclusive rename failed: " + os.strerror(error))


def _open_stable_directory(path: Path, dir_fd: Any = None) -> Tuple[Any, os.stat_result]:
    """Open a directory without following its final component and confirm path identity."""
    descriptor = os.open(str(path), _directory_flags(), dir_fd=dir_fd)
    try:
        opened = os.fstat(descriptor)
        current = os.stat(str(path), dir_fd=dir_fd, follow_symlinks=False)
        if not stat.S_ISDIR(opened.st_mode) or stat.S_ISLNK(current.st_mode):
            raise OSError("output folder is not a physical directory")
        if _identity(opened) != _identity(current):
            raise OSError("output folder changed while it was being opened")
        return descriptor, opened
    except BaseException:
        os.close(descriptor)
        raise


def _leftover_problem(problem: str, name: str) -> str:
    return (
        problem.replace("Nothing was created.", "").rstrip()
        + f" A folder named {_quoted(name)} was created and could not be safely removed. "
        "Nothing was written into it."
    )


def _remove_created_directory(descriptor: Any, name: str, created: os.stat_result, problem: str) -> str:
    """Remove only this run's empty directory, never a replacement at the same name."""
    try:
        current = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
        if not stat.S_ISDIR(current.st_mode) or _identity(current) != _identity(created):
            raise OSError("the folder name no longer identifies the created directory")
        os.rmdir(name, dir_fd=descriptor)
    except OSError:
        return _leftover_problem(problem, name)
    return problem


def _descriptor_path(descriptor: Any) -> Any:
    """Where the held directory is now, asked of the kernel instead of walking a path."""
    try:
        import fcntl

        # Some macOS builds of Python omit F_GETPATH, but the kernel provides it as command 50.
        getpath = getattr(fcntl, "F_GETPATH", 50 if sys.platform == "darwin" else None)
        if getpath is not None:
            raw = fcntl.fcntl(descriptor, getpath, b"\0" * 1024)
            return Path(os.fsdecode(raw.split(b"\0", 1)[0]))
    except (ImportError, OSError):
        pass
    try:
        return Path(os.readlink(f"/proc/self/fd/{descriptor}"))
    except OSError:
        return None


def _check_output_target(
    output_root: Path, descriptor: Any, opened: os.stat_result, audit_id: Any, created: List[os.stat_result]
) -> Tuple[Any, str]:
    physical_root = output_root.resolve(strict=True)
    if guarded_roots(physical_root):
        return None, "The dravux-audits path resolves inside guarded Dravux files. Nothing was created."
    child_descriptor = None
    try:
        if audit_id is None:
            physical_target = physical_root
        else:
            try:
                target_status = os.stat(audit_id, dir_fd=descriptor, follow_symlinks=False)
            except FileNotFoundError:
                try:
                    os.mkdir(audit_id, mode=0o755, dir_fd=descriptor)
                except FileExistsError:
                    return None, "The audit path appeared during creation. Nothing was created."
                target_status = os.stat(audit_id, dir_fd=descriptor, follow_symlinks=False)
                created.append(target_status)
            if stat.S_ISLNK(target_status.st_mode) or not stat.S_ISDIR(target_status.st_mode):
                return None, "The audit path is not a physical directory. Nothing was created."
            child_descriptor, child_opened = _open_stable_directory(Path(audit_id), descriptor)
            if _identity(target_status) != _identity(child_opened):
                return None, "The audit path changed during creation. Nothing was created."
            physical_target = (physical_root / audit_id).resolve(strict=True)
            if _identity(target_status) != _identity(physical_target.stat()):
                return None, "The audit path changed during creation. Nothing was created."
        # A rename of the root after the guard check must not redirect the returned path.
        for path in (output_root, physical_root):
            if _identity(opened) != _identity(os.stat(str(path), follow_symlinks=False)):
                return None, "The dravux-audits path changed during creation. Nothing was created."
        # Matching names can hide a moved ancestor; ask the kernel about both held directories.
        held = _descriptor_path(descriptor)
        held_child = _descriptor_path(child_descriptor) if child_descriptor is not None else held
        if held is None or held_child is None:
            return None, "The kernel could not report the held audit folder's location. Nothing was created."
        if guarded_roots(held) or guarded_roots(held_child) or guarded_roots(physical_target):
            return None, "The audit path resolves inside guarded Dravux files. Nothing was created."
        for path in (physical_target, held, held_child):
            validate_path_text(str(path))
        return physical_target, ""
    finally:
        if child_descriptor is not None:
            os.close(child_descriptor)


def _remove_tree(parent: int, name: str) -> None:
    """Delete one directory through descriptors, so a swapped link cannot aim the deletion elsewhere."""
    descriptor = os.open(name, _directory_flags(), dir_fd=parent)
    try:
        for entry in os.listdir(descriptor):
            if stat.S_ISDIR(os.stat(entry, dir_fd=descriptor, follow_symlinks=False).st_mode):
                _remove_tree(descriptor, entry)
            else:
                os.unlink(entry, dir_fd=descriptor)
    finally:
        os.close(descriptor)
    os.rmdir(name, dir_fd=parent)


def _copy_tree(source: int, target: int) -> None:
    """Copy plain files and folders between held directories with explicit modes, whatever the umask."""
    for name in sorted(os.listdir(source)):
        status = os.stat(name, dir_fd=source, follow_symlinks=False)
        if stat.S_ISDIR(status.st_mode):
            os.mkdir(name, mode=0o700, dir_fd=target)
            descriptors = []
            try:
                for parent in (source, target):
                    descriptors.append(os.open(name, _directory_flags(), dir_fd=parent))
                _copy_tree(*descriptors)
            finally:
                for descriptor in descriptors:
                    os.close(descriptor)
        elif stat.S_ISREG(status.st_mode):
            reader = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=source)
            with os.fdopen(reader, "rb") as original:
                if not stat.S_ISREG(os.fstat(reader).st_mode):
                    raise SpecialFileError(f"symlink or special file: {_quoted(name)}")
                writer = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=target)
                with os.fdopen(writer, "wb") as copy:
                    shutil.copyfileobj(original, copy)
                    os.fchmod(writer, 0o755 if status.st_mode & 0o111 else 0o644)
        else:
            raise SpecialFileError(f"symlink or special file: {_quoted(name)}")
    os.fchmod(target, 0o755)


class _PosixStaging:
    """A private staging folder beside its final name, bound to the directories it was checked in."""

    def __init__(self, base: str, platform_name: str):
        self._base = base
        self._components = (platform_name, "skills")
        self._descriptors = self._open_chain(self._components)
        self._identities = [_identity(os.fstat(descriptor)) for descriptor in self._descriptors]
        try:
            self.name = STAGING_PREFIX + secrets.token_hex(8)
            os.mkdir(self.name, mode=0o700, dir_fd=self._descriptors[-1])
            created = _identity(os.stat(self.name, dir_fd=self._descriptors[-1], follow_symlinks=False))
            self._identities.append(created)
            try:
                self._descriptors += self._bound_descriptors()[-1:]
            except BaseException:
                current = os.stat(self.name, dir_fd=self._descriptors[-1], follow_symlinks=False)
                if _identity(current) == created:
                    os.rmdir(self.name, dir_fd=self._descriptors[-1])
                raise
        except BaseException:
            self.close()
            raise
        self.path = os.path.join(base, *self._components, self.name)

    def _open_chain(self, components: Tuple[str, ...]) -> List[int]:
        """Open each component without following links, checking owner and mode through the descriptor."""
        descriptors = [os.open(self._base, _directory_flags())]
        path = self._base
        try:
            for component in components:
                path = os.path.join(path, component)
                descriptors.append(os.open(component, _directory_flags(), dir_fd=descriptors[-1]))
                check_entry(os.fstat(descriptors[-1]), path, private_group=component in self._components)
        except BaseException:
            for descriptor in descriptors:
                os.close(descriptor)
            raise
        return descriptors

    def _bound_descriptors(self) -> List[int]:
        """Reopen the whole path and refuse if any component is no longer the one recorded."""
        descriptors = self._open_chain(self._components + (self.name,))
        changed = [_identity(os.fstat(descriptor)) for descriptor in descriptors] != self._identities
        for descriptor in descriptors if changed else descriptors[:-1]:
            os.close(descriptor)
        if changed:
            raise OSError("install directory identity changed since staging was created")
        return descriptors

    def copy_from(self, source: str) -> None:
        descriptor = os.open(source, _directory_flags())
        try:
            _copy_tree(descriptor, self._descriptors[-1])
        finally:
            os.close(descriptor)

    def publish(self) -> None:
        os.close(self._bound_descriptors()[-1])
        parent = self._descriptors[-2]
        exclusive_rename(parent, self.name)
        if _identity(os.stat(SKILL_NAME, dir_fd=parent, follow_symlinks=False)) != self._identities[-1]:
            raise OSError("the published folder is not the staged one; inspect it before use")

    def discard(self) -> None:
        os.close(self._bound_descriptors()[-1])
        _remove_tree(self._descriptors[-2], self.name)

    def close(self) -> None:
        while self._descriptors:
            os.close(self._descriptors.pop())


class _PosixOps:
    home_variable = "HOME"

    def resolve_base(self, path: str, project: bool) -> str:
        """The physical directory behind path; a project must be a real folder, not a link to one."""
        validate_path_text(path)
        named = path
        while named not in ("", "/") and named.endswith(("/", "/.")):
            # Strip trailing slash and dot spellings without resolving a symlink first.
            named = (named[:-2] if named.endswith("/.") else named[:-1]) or "/"
        if project and not stat.S_ISDIR(os.lstat(named).st_mode):
            raise ValueError("project directory must exist and must not be a symlink")
        physical = os.path.realpath(path)
        validate_path_text(physical)
        descriptor = os.open(physical, _directory_flags())
        try:
            current = os.lstat(named) if project else os.stat(path)
            if _identity(os.fstat(descriptor)) != _identity(current):
                raise ValueError("install base changed while it was being resolved")
        finally:
            os.close(descriptor)
        return physical

    def make_private_directory(self, path: str) -> None:
        os.mkdir(path, mode=0o700)
        descriptor = os.open(path, _directory_flags())
        try:
            os.fchmod(descriptor, 0o700)  # On Linux a new folder inherits setgid from the folder that holds it.
        finally:
            os.close(descriptor)

    def check_chain(self, base: str, candidates: List[str], installed: bool = False) -> None:
        """Check the platform folder, the skills folder, and optionally the installed skill, in that order."""
        base = os.path.realpath(base)
        for index, candidate in enumerate(candidates):
            try:
                status = os.lstat(candidate)
            except FileNotFoundError:
                if not installed:
                    continue
                raise
            if not stat.S_ISDIR(status.st_mode):
                raise UnsafeDirectoryError("install parent is not a directory or is a symlink: " + candidate)
            if os.path.commonpath((base, os.path.realpath(candidate))) != base:
                raise UnsafeDirectoryError("install parent escapes selected base: " + candidate)
            check_entry(status, candidate, installed=installed, user_owned=installed and index >= 2,
                        private_group=index < 2)

    def check_installed_tree(self, destination: str, entries: Dict[str, os.stat_result]) -> None:
        for relative, status in entries.items():
            check_entry(status, os.path.normpath(os.path.join(destination, relative)), installed=True)

    def is_executable(self, status: os.stat_result) -> bool:
        return bool(status.st_mode & 0o100)

    def open_staging(self, base: str, platform_name: str) -> _PosixStaging:
        return _PosixStaging(base, platform_name)

    def prepare_output_target(self, parent: Path, audit_id: Any) -> Tuple[Any, str]:
        """Create through a held directory descriptor so a raced symlink cannot redirect writes."""
        if not all(getattr(os, flag, 0) for flag in ("O_DIRECTORY", "O_NOFOLLOW")) or not all(
            function in os.supports_dir_fd for function in (os.open, os.stat, os.mkdir, os.rmdir)
        ):
            return None, "Safe output directory creation requires directory-descriptor support. Nothing was created."
        output_root = parent / OUTPUT_DIR_NAME
        created_root = None
        parent_descriptor = None
        descriptor = None
        created: List[os.stat_result] = []
        physical_target = None
        problem = ""
        try:
            parent_descriptor, _ = _open_stable_directory(parent)
            try:
                root_status = os.stat(OUTPUT_DIR_NAME, dir_fd=parent_descriptor, follow_symlinks=False)
            except FileNotFoundError:
                try:
                    os.mkdir(OUTPUT_DIR_NAME, mode=0o755, dir_fd=parent_descriptor)
                except FileExistsError:
                    return None, "The dravux-audits path appeared during creation. Nothing was created."
                root_status = os.stat(OUTPUT_DIR_NAME, dir_fd=parent_descriptor, follow_symlinks=False)
                created_root = root_status
            if stat.S_ISLNK(root_status.st_mode) or not stat.S_ISDIR(root_status.st_mode):
                return None, "The dravux-audits path is not a physical directory. Nothing was created."

            descriptor, opened = _open_stable_directory(Path(OUTPUT_DIR_NAME), parent_descriptor)
            if created_root is not None and _identity(opened) != _identity(created_root):
                raise OSError("the dravux-audits path changed during creation")
            physical_target, problem = _check_output_target(output_root, descriptor, opened, audit_id, created)
        except (OSError, RuntimeError, ValueError, NotImplementedError) as exc:
            problem = f"The audit folder could not be created safely: {_quoted(exc)}. Nothing was created."
        finally:
            if problem and created:
                problem = _remove_created_directory(descriptor, audit_id, created[0], problem)
            if problem and created_root is not None:
                problem = _remove_created_directory(parent_descriptor, OUTPUT_DIR_NAME, created_root, problem)
            if descriptor is not None:
                os.close(descriptor)
            if parent_descriptor is not None:
                os.close(parent_descriptor)
        return physical_target, problem


# --- Windows -----------------------------------------------------------------------------------------


_WINDOWS_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9\u00b9\u00b2\u00b3])", re.IGNORECASE)
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_INVALID_ATTRIBUTES = 0xFFFFFFFF
_ATTRIBUTE_DIRECTORY = 0x10
# FILE_LIST_DIRECTORY takes part in sharing checks (attribute-only access does not), so leaving
# FILE_SHARE_DELETE out of the share mode blocks a rename or delete while the handle is open.
_DIRECTORY_ACCESS = 0x0001 | 0x0080
_SHARE_READ_WRITE = 0x0001 | 0x0002
_OPEN_EXISTING = 3
_FLAG_BACKUP_SEMANTICS = 0x02000000
_FLAG_OPEN_REPARSE_POINT = 0x00200000
_TRANSIENT_MOVE_ERRORS = (5, 32)  # A virus scanner or indexer can briefly hold a new file open.


def windows_path_problem(text: str, absolute: bool = True) -> str:
    """Why a Windows path could name something other than an ordinary local folder, or an empty string."""
    if text.startswith(("\\\\", "//")):
        return "is a network (UNC) or device path"
    drive, rest = ntpath.splitdrive(text)
    if absolute and not (re.fullmatch(r"[A-Za-z]:", drive) and rest.startswith(("\\", "/"))):
        return "must be an absolute path on a local drive"
    for component in re.split(r"[\\/]+", rest):
        if component in ("", ".", ".."):
            continue
        if component.endswith((".", " ")):
            return "has a folder name ending in a dot or space"
        if set(component) & set('<>:"|?*'):
            return "has a folder name with a reserved character"
        if _WINDOWS_DEVICE.fullmatch(component.split(".")[0].rstrip(" ")):
            return "uses a reserved device name"
    return ""


class _WindowsStaging:
    """The Windows counterpart of _PosixStaging: held handles keep every parent from being renamed."""

    def __init__(self, ops: "_WindowsOps", base: str, platform_name: str):
        self._ops = ops
        self._handles = ops.hold_chain(base, (platform_name, "skills"))
        self._parent = os.path.join(base, platform_name, "skills")
        self.name = STAGING_PREFIX + secrets.token_hex(8)
        self.path = os.path.join(self._parent, self.name)
        self._handle = None
        try:
            os.mkdir(self.path)
            self._created = _identity(os.lstat(self.path))
            self._handle = ops.hold(self.path)
            self._check_bound()
        except BaseException:
            self.close()
            raise

    def _check_bound(self) -> None:
        self._ops.require_directory(self.path)
        if _identity(os.lstat(self.path)) != self._created:
            raise OSError("install directory identity changed since staging was created")

    def _release(self) -> None:
        if self._handle is not None:
            self._ops.release(self._handle)
            self._handle = None

    def copy_from(self, source: str) -> None:
        for relative, status in scan_tree(source).items():
            target = os.path.join(self.path, relative)
            if stat.S_ISDIR(status.st_mode):
                if relative != ".":
                    os.mkdir(target)
            else:
                with open(os.path.join(source, relative), "rb") as original, open(target, "xb") as copy:
                    shutil.copyfileobj(original, copy)

    def publish(self) -> None:
        self._check_bound()
        destination = os.path.join(self._parent, SKILL_NAME)
        self._release()  # Our own handle would block the move.
        self._ops.move_without_replacing(self.path, destination)
        if _identity(os.lstat(destination)) != self._created:
            raise OSError("the published folder is not the staged one; inspect it before use")

    def discard(self) -> None:
        self._check_bound()
        self._release()
        shutil.rmtree(self.path)

    def close(self) -> None:
        self._release()
        while self._handles:
            self._ops.release(self._handles.pop())


class _WindowsOps:
    """Windows adapter. It checks paths, links, and identity; it does not evaluate access control lists."""

    home_variable = "USERPROFILE"

    def __init__(self, kernel32: Any = None, last_error: Any = None):
        if kernel32 is None:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            handle, text, dword = ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32
            for name, result, arguments in (
                ("CreateFileW", handle, (text, dword, dword, handle, dword, dword, handle)),
                ("GetFinalPathNameByHandleW", dword, (handle, text, dword, dword)),
                ("GetFileAttributesW", dword, (text,)),
                ("MoveFileExW", ctypes.c_int, (text, text, dword)),
                ("CloseHandle", ctypes.c_int, (handle,)),
            ):
                function = getattr(kernel32, name)
                function.restype = result
                function.argtypes = arguments
        self._kernel32 = kernel32
        self._last_error = last_error or ctypes.get_last_error

    def _error(self, action: str) -> OSError:
        return OSError(f"{action} failed with Windows error {self._last_error()}")

    def hold(self, path: str, follow: bool = False) -> Any:
        """Open a directory so that nothing else can rename or delete it until release()."""
        flags = _FLAG_BACKUP_SEMANTICS | (0 if follow else _FLAG_OPEN_REPARSE_POINT)
        handle = self._kernel32.CreateFileW(
            path, _DIRECTORY_ACCESS, _SHARE_READ_WRITE, None, _OPEN_EXISTING, flags, None
        )
        if handle is None or handle == _INVALID_HANDLE:
            raise self._error(f"opening {_quoted(path)}")
        return handle

    def release(self, handle: Any) -> None:
        self._kernel32.CloseHandle(handle)

    def final_path(self, handle: Any) -> str:
        """The physical path of an open handle, as the kernel reports it."""
        buffer = ctypes.create_unicode_buffer(32768)
        length = self._kernel32.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
        if not 0 < length < len(buffer):
            raise self._error("reading a folder's physical path")
        text = buffer.value
        if text.upper().startswith("\\\\?\\UNC\\"):
            raise ValueError("the folder is on a network share; choose a folder on a local drive")
        return text[4:] if text.startswith("\\\\?\\") else text

    def require_directory(self, path: str) -> None:
        attributes = self._kernel32.GetFileAttributesW(path)
        if attributes == _INVALID_ATTRIBUTES:
            raise FileNotFoundError(f"folder is missing or unreadable: {_quoted(path)}")
        if attributes & _REPARSE_POINT or not attributes & _ATTRIBUTE_DIRECTORY:
            raise UnsafeDirectoryError("install parent is not a directory or is a symlink or junction: " + path)

    def _require_ordinary(self, path: str, absolute: bool = True) -> None:
        validate_path_text(path)
        problem = windows_path_problem(path, absolute)
        if problem:
            raise ValueError(f"The folder path {problem}: {_quoted(path)}")

    def _hold_expected(self, path: str) -> Any:
        self.require_directory(path)
        handle = self.hold(path)
        try:
            physical = self.final_path(handle)
            self._require_ordinary(physical)
            if os.path.normcase(physical) != os.path.normcase(path):
                raise UnsafeDirectoryError(f"folder resolves somewhere else: {_quoted(path)} is {_quoted(physical)}")
        except BaseException:
            self.release(handle)
            raise
        return handle

    def hold_chain(self, base: str, components: Tuple[str, ...]) -> List[Any]:
        handles: List[Any] = []
        path = base
        try:
            handles.append(self._hold_expected(path))
            for component in components:
                path = os.path.join(path, component)
                handles.append(self._hold_expected(path))
        except BaseException:
            for handle in handles:
                self.release(handle)
            raise
        return handles

    def move_without_replacing(self, source: str, destination: str) -> None:
        for attempt in range(5):
            if os.path.lexists(destination):
                raise FileExistsError(f"exclusive rename refused; destination exists: {_quoted(destination)}")
            if self._kernel32.MoveFileExW(source, destination, 0):
                return
            if self._last_error() not in _TRANSIENT_MOVE_ERRORS:
                break
            time.sleep(0.1 * (attempt + 1))
        raise self._error("exclusive rename")

    def resolve_base(self, path: str, project: bool) -> str:
        self._require_ordinary(path, absolute=False)
        named = os.path.abspath(path)
        if project:
            try:
                self.require_directory(named)
            except (OSError, UnsafeDirectoryError):
                raise ValueError("project directory must exist and must not be a symlink")
        handle = self.hold(named, follow=not project)
        try:
            physical = self.final_path(handle)
        finally:
            self.release(handle)
        self._require_ordinary(physical)
        return physical

    def make_private_directory(self, path: str) -> None:
        os.mkdir(path)  # Inherits the access control list of the user's own folder.

    def check_chain(self, base: str, candidates: List[str], installed: bool = False) -> None:
        for candidate in candidates:
            if not installed and not os.path.lexists(candidate):
                continue
            self.release(self._hold_expected(candidate))

    def check_installed_tree(self, destination: str, entries: Dict[str, os.stat_result]) -> None:
        """scan_tree already refused links and special files; Windows has no mode bits to compare."""

    def is_executable(self, status: os.stat_result) -> bool:
        return False

    def open_staging(self, base: str, platform_name: str) -> _WindowsStaging:
        return _WindowsStaging(self, base, platform_name)

    def prepare_output_target(self, parent: Path, audit_id: Any) -> Tuple[Any, str]:
        """Create each level while holding its parent, then check where the kernel says it is."""
        handles: List[Any] = []
        created: List[Tuple[str, Tuple[int, int]]] = []
        problem = ""
        path = str(parent)
        try:
            handles.append(self.hold(path))
            path = self.final_path(handles[-1])
            self._require_ordinary(path)
            for component in (OUTPUT_DIR_NAME,) + ((audit_id,) if audit_id is not None else ()):
                path = os.path.join(path, component)
                if not os.path.lexists(path):
                    os.mkdir(path)
                    created.append((path, _identity(os.lstat(path))))
                handles.append(self._hold_expected(path))
            if guarded_roots(Path(path)):
                problem = "The audit path resolves inside guarded Dravux files. Nothing was created."
        except (OSError, RuntimeError, ValueError) as exc:
            problem = f"The audit folder could not be created safely: {_quoted(exc)}. Nothing was created."
        finally:
            while handles:
                self.release(handles.pop())
        for name, identity in reversed(created) if problem else ():
            try:
                if _identity(os.lstat(name)) != identity:
                    raise OSError("the folder name no longer identifies the created directory")
                os.rmdir(name)
            except OSError:
                problem = _leftover_problem(problem, os.path.basename(name))
        return (None, problem) if problem else (Path(path), "")
