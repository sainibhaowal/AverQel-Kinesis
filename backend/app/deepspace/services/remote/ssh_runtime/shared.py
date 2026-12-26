"""The remote runtime: the whole tool surface on a reviewed remote host.

The command runner reaches a host and returns what a command printed.  The
remote runtime adds the rest of the surface an agent needs on a machine the
deployment does not own: a file system it can read, write, list, and remove
files in, a terminal it can keep open and talk to, and a command whose
output arrives while the command runs.

The rules the command runner already holds carry over and are not repeated
here.  The connection checks the host key against the reviewed entry, the
private key never leaves the server, and the client process receives the
reduced environment, so a credential held in the server's environment is
not readable from the connection.

What the runtime adds is a boundary.  Every path a caller names is
resolved *on the host*, inside the host's reviewed remote directory, and a
path that leaves that directory is refused.  The resolution happens on the
host because only the host can see the links: a link inside the directory
that points outside it is followed there and refused there, not here.

The remote terminal is a registry of its own.  It does not share a session
id with a local terminal session, it belongs to the tenant, user, and
conversation that opened it, and it is closed when it goes idle.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .streams import SshStreamRegistry
    from .terminals import SshTerminalManager

import asyncio
import base64
import contextlib
import hashlib
import shlex
import sys
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.deepspace.services.remote.ssh import (
    SshExecutor,
    SshHost,
    SshResult,
    SshTrust,
    SshTrustError,
    build_remote_command,
    build_ssh_argv,
    prepare_trust,
    release_trust,
    remote_environment,
)
from app.deepspace.services.remote.ssh_rpc import SshRpcError, ssh_rpc_pool
from app.deepspace.services.remote.terminals import (
    DEFAULT_IDLE_TIMEOUT_SECONDS,
    DEFAULT_MAX_SESSIONS,
    DEFAULT_MAX_SESSIONS_PER_CONVERSATION,
    DEFAULT_READ_BYTES,
    MAX_READ_BYTES,
    OutputBuffer,
)
from app.deepspace.services.sandbox.subprocess_stdio import SubprocessStdio, spawn_with_stdio
from app.deepspace.services.ssh_remote_helper import MAX_FILE_BYTES, MAX_RANGE_BYTES
from app.deepspace.services.workspace.core.workspace_root import (
    WorkspacePathError,
    normalize_relative_path,
)

#: The exit code the remote command uses when a path leaves the reviewed directory.
REMOTE_PATH_REFUSED = 4


#: The exit code the remote command uses when the path does not exist.
REMOTE_NOT_FOUND = 5


#: The exit code the remote command uses when the path is not the kind the call needs.
REMOTE_WRONG_KIND = 6


#: The exit code the remote command uses when the reviewed directory is not there.
REMOTE_NO_WORKSPACE = 7


#: The prefix the remote command marks the lines it reports facts on.
META_PREFIX = "DEEPSPACE_META "


#: The largest file one write may send, in bytes.
MAX_WRITE_BYTES = 1_000_000


#: The prefix every remote terminal session id carries.
TERMINAL_SESSION_PREFIX = "sshterm-"


#: The prefix every streaming command session id carries.
STREAM_SESSION_PREFIX = "sshstream-"


#: The signals a caller may send to a remote terminal session.
SUPPORTED_REMOTE_SIGNALS: tuple[str, ...] = (
    "SIGINT",
    "SIGTERM",
    "SIGHUP",
    "SIGQUIT",
    "SIGKILL",
    "SIGTSTP",
)


#: The control characters a remote terminal's line discipline turns into a signal.
TERMINAL_SIGNAL_CHARACTERS: dict[str, bytes] = {
    "SIGINT": b"\x03",
    "SIGQUIT": b"\x1c",
    "SIGTSTP": b"\x1a",
}


#: The signals that end a remote session by closing the connection.
TERMINATING_SIGNALS: frozenset[str] = frozenset({"SIGTERM", "SIGHUP", "SIGKILL"})


#: The shell prelude that resolves and checks a path on the host.
#:
#: The prelude is plain POSIX shell.  It walks the requested path one
#: segment at a time from the reviewed directory, follows every link it
#: meets, and prints the physical path it reached.  The path is accepted
#: only when that physical path is the reviewed directory or lies under it,
#: so a link that points out of the directory is refused on the host.
_RESOLVER = """
ds_norm() {
  _ds_out=
  _ds_rest=$1
  while [ -n "$_ds_rest" ]; do
    _ds_seg=${_ds_rest%%/*}
    if [ "$_ds_rest" = "$_ds_seg" ]; then _ds_rest=""; else _ds_rest=${_ds_rest#*/}; fi
    case "$_ds_seg" in
      ''|.) continue ;;
      ..) _ds_out=${_ds_out%/*}; [ -n "$_ds_out" ] || _ds_out=/ ;;
      *) _ds_out=$_ds_out/$_ds_seg ;;
    esac
  done
  [ -n "$_ds_out" ] || _ds_out=/
  printf '%s\\n' "$_ds_out"
}
ds_root() {
  _ds_r=$(cd -P "$DS_ROOT" 2>/dev/null && pwd -P) || return 1
  printf '%s\\n' "$_ds_r"
}
ds_phys() {
  _ds_p=$1
  _ds_n=0
  while [ "$_ds_n" -lt 32 ]; do
    _ds_n=$((_ds_n + 1))
    _ds_d=${_ds_p%/*}
    [ -n "$_ds_d" ] || _ds_d=/
    _ds_b=${_ds_p##*/}
    [ -n "$_ds_b" ] || _ds_b=/
    if [ -L "$_ds_d/$_ds_b" ]; then
      _ds_t=$(readlink "$_ds_d/$_ds_b" 2>/dev/null) || return 1
      case "$_ds_t" in
        /*) _ds_p=$_ds_t ;;
        *) _ds_p=$(ds_norm "$_ds_d/$_ds_t") ;;
      esac
      continue
    fi
    _ds_pd=$(cd -P "$_ds_d" 2>/dev/null && pwd -P) || return 1
    printf '%s\\n' "$_ds_pd/$_ds_b"
    return 0
  done
  return 1
}
ds_resolve() {
  _ds_root=$(ds_root) || return 7
  _ds_cur=$_ds_root
  _ds_rest=$1
  while [ -n "$_ds_rest" ]; do
    _ds_seg=${_ds_rest%%/*}
    if [ "$_ds_rest" = "$_ds_seg" ]; then _ds_rest=""; else _ds_rest=${_ds_rest#*/}; fi
    [ -n "$_ds_seg" ] || continue
    case "$_ds_seg" in
      .|..) return 4 ;;
    esac
    _ds_next=$_ds_cur/$_ds_seg
    if [ -L "$_ds_next" ]; then
      _ds_next=$(ds_phys "$_ds_next") || return 1
    fi
    _ds_cur=$_ds_next
  done
  case "$_ds_cur/" in
    "$_ds_root"/*) printf '%s\\n' "$_ds_cur" ;;
    *) return 4 ;;
  esac
}
ds_resolve_mkdir() {
  _ds_root=$(ds_root) || return 7
  _ds_cur=$_ds_root
  _ds_rest=$1
  while [ -n "$_ds_rest" ]; do
    _ds_seg=${_ds_rest%%/*}
    if [ "$_ds_rest" = "$_ds_seg" ]; then _ds_rest=""; else _ds_rest=${_ds_rest#*/}; fi
    [ -n "$_ds_seg" ] || continue
    case "$_ds_seg" in
      .|..) return 4 ;;
    esac
    _ds_next=$_ds_cur/$_ds_seg
    if [ -L "$_ds_next" ]; then
      _ds_next=$(ds_phys "$_ds_next") || return 1
    elif [ ! -d "$_ds_next" ]; then
      mkdir "$_ds_next" || return 1
    fi
    _ds_cur=$_ds_next
    case "$_ds_cur/" in
      "$_ds_root"/*) : ;;
      *) return 4 ;;
    esac
  done
  printf '%s\\n' "$_ds_cur"
}
"""


class SshRuntimeError(RuntimeError):
    """A remote runtime operation failed."""


class RemotePathRefusedError(SshRuntimeError):
    """The path leaves the host's reviewed remote directory."""


class RemoteNotFoundError(SshRuntimeError):
    """The path does not exist on the host."""


class SshTerminalNotFoundError(SshRuntimeError):
    """No live remote session with that id belongs to the caller."""


def key_directory_for(settings: Any) -> Path:
    """Return the directory the deployment keeps its private keys in.

    Args:
        settings: The deployment settings in force.

    Returns:
        The directory.
    """
    configured = str(getattr(settings, "deepspace_ssh_key_directory", "") or "")
    if configured:
        return Path(configured).expanduser()
    from app.core.averqel_home import get_averqel_home

    return Path(get_averqel_home()) / "ssh"


def remote_workspace_for(host: SshHost) -> str:
    """Return the host's reviewed remote directory.

    A host without a reviewed directory has no boundary a path can be
    confined to, so its files are not reachable.

    Args:
        host: The host to reach.

    Returns:
        The reviewed remote directory.

    Raises:
        RemotePathRefusedError: When the host has no reviewed directory.
    """
    configured = getattr(host, "runtime_config", None)
    workspace = str(getattr(configured, "workspace", None) or host.remote_workspace or "").strip()
    if not workspace:
        raise RemotePathRefusedError(
            "This SSH host has no reviewed remote directory, so its files cannot be reached."
        )
    if configured is not None and getattr(configured, "workspace", None):
        reviewed = str(host.remote_workspace or "").rstrip("/") or "/"
        selected = workspace.rstrip("/") or "/"
        if selected != reviewed and not selected.startswith(reviewed.rstrip("/") + "/"):
            raise RemotePathRefusedError(
                "The configured SSH runtime workspace must stay inside the reviewed host directory."
            )
    return workspace


def normalize_remote_path(raw: str) -> str:
    """Return the remote-directory-relative form of one path.

    The path is relative to the host's reviewed remote directory.  A path
    that is absolute, or that names a parent directory, is refused before
    anything reaches the host.  The directory itself is named by an empty
    relative path.

    Args:
        raw: The path the model supplied.

    Returns:
        The normalized POSIX-style relative path, empty for the reviewed
        directory itself.

    Raises:
        RemotePathRefusedError: When the path is malformed or absolute.
    """
    if str(raw or "").strip() in {".", "./"}:
        return ""
    try:
        return normalize_relative_path(raw)
    except WorkspacePathError as exc:
        raise RemotePathRefusedError(str(exc)) from exc


def resolver_prelude(root: str) -> str:
    """Return the shell prelude that confines a path on the host.

    Args:
        root: The host's reviewed remote directory.

    Returns:
        The prelude, with the directory bound.
    """
    return f"DS_ROOT={shlex.quote(root)}\n{_RESOLVER}"


def build_read_command(host: SshHost, relative: str) -> str:
    """Build the command that reads one remote file.

    The command resolves the path on the host, refuses a path that leaves
    the reviewed directory, and then prints the file.  The file's size is
    reported on the error stream, so the content on the standard output
    stays exactly the file's bytes.

    Args:
        host: The host to reach.
        relative: The path relative to the reviewed remote directory.

    Returns:
        The remote command line.
    """
    return "\n".join(
        [
            resolver_prelude(remote_workspace_for(host)),
            f"_path=$(ds_resolve {shlex.quote(relative)}) || exit $?",
            'if [ -d "$_path" ]; then exit 6; fi',
            'if [ ! -f "$_path" ]; then exit 5; fi',
            '_size=$(wc -c < "$_path" | tr -d "[:space:]")',
            'printf \'DEEPSPACE_META size=%s path=%s\\n\' "$_size" "$_path" >&2',
            'cat "$_path"',
        ]
    )


def build_write_command(host: SshHost, relative: str) -> str:
    """Build the command that writes one remote file.

    The command resolves the path on the host, creates the directories the
    file needs, and then writes the content it receives on its standard
    input to a temporary name in the same directory and renames it over the
    target.  The rename is atomic, so a reader never sees half a file.

    Args:
        host: The host to reach.
        relative: The path relative to the reviewed remote directory.

    Returns:
        The remote command line.
    """
    parent, _, base = relative.rpartition("/")
    return "\n".join(
        [
            resolver_prelude(remote_workspace_for(host)),
            f"_dir=$(ds_resolve_mkdir {shlex.quote(parent)}) || exit $?",
            f"_base={shlex.quote(base)}",
            '[ -n "$_base" ] || exit 5',
            '_target=$(ds_phys "$_dir/$_base") || exit 1',
            "_root=$(ds_root) || exit 1",
            'if [ -d "$_target" ]; then exit 6; fi',
            'case "$_target/" in',
            '  "$_root"/*) : ;;',
            "  *) exit 4 ;;",
            "esac",
            '_tmp="$_dir/.deepspace-tmp.$$"',
            "trap 'rm -f \"$_tmp\"' 0",
            'cat > "$_tmp" || exit 1',
            'mv -f "$_tmp" "$_target" || exit 1',
            '_size=$(wc -c < "$_target" | tr -d "[:space:]")',
            'printf \'DEEPSPACE_META size=%s path=%s\\n\' "$_size" "$_target" >&2',
        ]
    )


def build_list_command(host: SshHost, relative: str) -> str:
    """Build the command that lists one remote directory.

    The command resolves the path on the host, refuses a path that leaves
    the reviewed directory, and then prints one line per entry: the kind of
    the entry, its size in bytes, and its name.  A name that holds a
    newline is reported without the rest of the name, because the listing
    is one entry per line.

    Args:
        host: The host to reach.
        relative: The path relative to the reviewed remote directory.

    Returns:
        The remote command line.
    """
    return "\n".join(
        [
            resolver_prelude(remote_workspace_for(host)),
            f"_path=$(ds_resolve {shlex.quote(relative)}) || exit $?",
            'if [ ! -d "$_path" ]; then exit 6; fi',
            "printf 'DEEPSPACE_META path=%s\\n' \"$_path\" >&2",
            'ls -1A "$_path" | while IFS= read -r _ds_name; do',
            '  _ds_entry="$_path/$_ds_name"',
            '  [ -e "$_ds_entry" ] || [ -L "$_ds_entry" ] || continue',
            '  if [ -L "$_ds_entry" ]; then',
            "    _ds_kind=symlink",
            "    _ds_size=0",
            '  elif [ -d "$_ds_entry" ]; then',
            "    _ds_kind=directory",
            "    _ds_size=0",
            '  elif [ -f "$_ds_entry" ]; then',
            "    _ds_kind=file",
            "    _ds_size=$(wc -c < \"$_ds_entry\" | tr -d '[:space:]')",
            "  else",
            "    _ds_kind=other",
            "    _ds_size=0",
            "  fi",
            '  printf \'%s\\t%s\\t%s\\n\' "$_ds_kind" "$_ds_size" "$_ds_name"',
            "done",
        ]
    )


def build_delete_command(host: SshHost, relative: str) -> str:
    """Build the command that removes one remote file.

    Args:
        host: The host to reach.
        relative: The path relative to the reviewed remote directory.

    Returns:
        The remote command line.
    """
    return "\n".join(
        [
            resolver_prelude(remote_workspace_for(host)),
            f"_path=$(ds_resolve {shlex.quote(relative)}) || exit $?",
            'if [ ! -e "$_path" ] && [ ! -L "$_path" ]; then exit 5; fi',
            'if [ -d "$_path" ]; then exit 6; fi',
            'rm -f "$_path" || exit 1',
            "printf 'DEEPSPACE_META path=%s\\n' \"$_path\" >&2",
        ]
    )


def build_terminal_command(host: SshHost) -> str:
    """Build the command that opens an interactive shell on the host.

    The shell runs in the host's reviewed remote directory and keeps the
    terminal the connection allocated, so a program that checks whether it
    has a terminal behaves the way it does for a person.

    Args:
        host: The host to reach.

    Returns:
        The remote command line.
    """
    remote_workspace_for(host)
    return build_remote_command(host, 'exec "${SHELL:-/bin/sh}"')


def parse_meta(stderr: str) -> dict[str, str]:
    """Return the facts the remote command reported.

    Args:
        stderr: The command's standard error.

    Returns:
        The reported fields, empty when the command reported none.
    """
    values: dict[str, str] = {}
    for line in stderr.splitlines():
        if not line.startswith(META_PREFIX):
            continue
        for pair in line[len(META_PREFIX) :].split(" "):
            key, _, value = pair.partition("=")
            if key:
                values[key] = value
    return values


def _parse_size(value: str) -> int:
    """Return the byte count one reported field carries.

    Args:
        value: The reported value.

    Returns:
        The byte count, or zero when the value is not a number.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _raise_for_exit(host: SshHost, result: SshResult) -> None:
    """Raise the failure one remote command reported.

    Args:
        host: The host the command ran on.
        result: The command's outcome.

    Raises:
        RemotePathRefusedError: When the path leaves the reviewed directory.
        RemoteNotFoundError: When the path does not exist.
        SshRuntimeError: When the command failed for another reason.
    """
    if result.exit_code == 0:
        return
    if result.exit_code == REMOTE_PATH_REFUSED:
        raise RemotePathRefusedError(
            "The requested path resolves outside the host's reviewed remote directory."
        )
    if result.exit_code == REMOTE_NOT_FOUND:
        raise RemoteNotFoundError("No such path on the host.")
    if result.exit_code == REMOTE_WRONG_KIND:
        raise SshRuntimeError("The path on the host is not the kind this call needs.")
    if result.exit_code == REMOTE_NO_WORKSPACE:
        raise SshRuntimeError("The host's reviewed remote directory could not be reached.")
    raise SshRuntimeError(
        f"The remote command on {host.name!r} failed with exit code {result.exit_code}."
    )


@dataclass(frozen=True, slots=True)
class RemoteFile:
    """One file on a remote host.

    Attributes:
        path: The path relative to the host's reviewed remote directory.
        content: The file's content.
        size_bytes: The file's size in bytes.
    """

    path: str
    content: str
    size_bytes: int
    sha256: str | None = None


@dataclass(frozen=True, slots=True)
class RemoteEntry:
    """One entry of a remote directory.

    Attributes:
        name: The entry's name.
        kind: The entry's kind: file, directory, symlink, or other.
        size_bytes: The entry's size in bytes.
    """

    name: str
    kind: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class RemotePathInfo:
    """Metadata about one path below a reviewed remote directory."""

    path: str
    kind: str
    size_bytes: int


_TERMINAL_MANAGER: SshTerminalManager | None = None


_STREAM_REGISTRY: SshStreamRegistry | None = None

__all__ = [
    "Any",
    "DEFAULT_IDLE_TIMEOUT_SECONDS",
    "DEFAULT_MAX_SESSIONS",
    "DEFAULT_MAX_SESSIONS_PER_CONVERSATION",
    "DEFAULT_READ_BYTES",
    "MAX_FILE_BYTES",
    "MAX_RANGE_BYTES",
    "MAX_READ_BYTES",
    "MAX_WRITE_BYTES",
    "META_PREFIX",
    "OutputBuffer",
    "Path",
    "REMOTE_NOT_FOUND",
    "REMOTE_NO_WORKSPACE",
    "REMOTE_PATH_REFUSED",
    "REMOTE_WRONG_KIND",
    "RemoteEntry",
    "RemoteFile",
    "RemoteNotFoundError",
    "RemotePathInfo",
    "RemotePathRefusedError",
    "STREAM_SESSION_PREFIX",
    "SUPPORTED_REMOTE_SIGNALS",
    "Sequence",
    "SshExecutor",
    "SshHost",
    "SshResult",
    "SshRpcError",
    "SshRuntimeError",
    "SshTerminalNotFoundError",
    "SshTrust",
    "SshTrustError",
    "SubprocessStdio",
    "TERMINAL_SESSION_PREFIX",
    "TERMINAL_SIGNAL_CHARACTERS",
    "TERMINATING_SIGNALS",
    "TYPE_CHECKING",
    "UTC",
    "WorkspacePathError",
    "_RESOLVER",
    "_STREAM_REGISTRY",
    "_TERMINAL_MANAGER",
    "_parse_size",
    "_raise_for_exit",
    "asyncio",
    "base64",
    "build_delete_command",
    "build_list_command",
    "build_read_command",
    "build_remote_command",
    "build_ssh_argv",
    "build_terminal_command",
    "build_write_command",
    "contextlib",
    "dataclass",
    "datetime",
    "field",
    "hashlib",
    "key_directory_for",
    "normalize_relative_path",
    "normalize_remote_path",
    "parse_meta",
    "prepare_trust",
    "release_trust",
    "remote_environment",
    "remote_workspace_for",
    "resolver_prelude",
    "shlex",
    "spawn_with_stdio",
    "ssh_rpc_pool",
    "sys",
    "time",
    "uuid",
]
