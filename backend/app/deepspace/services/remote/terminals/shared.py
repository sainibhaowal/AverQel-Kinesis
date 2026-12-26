"""Persistent terminal sessions for DeepSpace.

A terminal session is a long-lived child process the agent can write to and
read from across several tool calls, so a build that takes a minute, a REPL,
or an interactive prompt survives between turns.  This module owns the
process layer: it starts a child inside the conversation's workspace, keeps a
bounded buffer of what the child printed, and ends the child when the session
is closed or goes idle.

The child runs behind a pseudo-terminal on POSIX and ConPTY/WinPTY on Windows,
so a program that checks whether it has a terminal behaves the way it does for
a person on both platforms.

A session never inherits the deployment's environment.  The child receives a
reduced environment built from a fixed list of variables, so a credential held
in the server's environment is not readable from inside a session.

A session belongs to the tenant, user, and conversation that opened it.  The
manager answers a request for a session that belongs to somebody else exactly
as it answers a request for a session that does not exist, so a caller cannot
learn that another tenant's session exists.

The manager also reports what a session did with the input it received.  A
write settles with one reason: the session asked for more input, the session
went quiet, the wait ran out, or the session's process is gone.  A caller that
waits for a reason learns whether the command it sent is still running, and a
caller that sends a signal to the session's process group can interrupt a
command that hangs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .jobs import TerminalJob, TerminalSession, WaitObservation
    from .manager import TerminalManager

import asyncio
import builtins
import contextlib
import json
import logging
import os
import re
import shutil
import signal
import struct
import sys
import time
import uuid
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

from app.deepspace.services.integrations.bridges.host_access import resolve_conversation_path
from app.deepspace.services.remote.terminal_backend import (
    TerminalBackend,
    TerminalBackendRegistry,
    TerminalBackendSession,
    TerminalBackendSpawnSpec,
)
from app.deepspace.services.sandbox.sandbox_backend import (
    SandboxUnavailableError,
    build_sandbox_command,
    runner_options,
)
from app.deepspace.services.workspace.core.workspace_root import (
    workspace_root_for,
)

logger = logging.getLogger(__name__)

ShellKind = Literal["bash", "pwsh", "cmd"]

_ANY_AGENT = object()

SHELL_KINDS: tuple[ShellKind, ...] = ("bash", "pwsh", "cmd")

DEFAULT_MAX_BUFFER_BYTES = 262_144

DEFAULT_READ_BYTES = 16_384

MAX_READ_BYTES = 262_144

DEFAULT_MAX_SESSIONS_PER_CONVERSATION = 4

DEFAULT_MAX_SESSIONS = 64

DEFAULT_IDLE_TIMEOUT_SECONDS = 1800.0

TEMP_DIR_NAME = ".deepspace-tmp"

DEFAULT_PATH = "/usr/local/bin:/usr/bin:/bin"

DEFAULT_LANG = "C.UTF-8"

MAX_WAIT_SECONDS = 300

DEFAULT_IDLE_WINDOW_SECONDS = 1.0

WAIT_POLL_INTERVAL_SECONDS = 0.05

WAIT_SETTLE_SECONDS = 0.15

WAIT_CONFIRMATIONS = 2

SUPPORTED_SIGNALS: tuple[str, ...] = (
    "SIGINT",
    "SIGTERM",
    "SIGHUP",
    "SIGQUIT",
    "SIGKILL",
    "SIGTSTP",
    "SIGCONT",
)

SYSCALL_TABLES: dict[str, dict[str, int]] = {
    "x86_64": {
        "read": 0,
        "select": 23,
        "pselect": 270,
        "poll": 7,
        "ppoll": 271,
        "epoll_wait": 232,
        "epoll_pwait": 281,
    },
    "aarch64": {
        "read": 63,
        "pselect": 72,
        "ppoll": 73,
        "epoll_pwait": 22,
    },
}

type WaitReason = Literal["sent", "stdin_read", "inferred_idle", "timeout", "session_exit"]


class TerminalError(RuntimeError):
    """A terminal session could not be opened, used, or closed."""


class ShellUnavailableError(TerminalError):
    """The requested shell is not available on this host."""


class TerminalNotFoundError(TerminalError):
    """No live session with that id belongs to the caller."""


class TerminalLimitError(TerminalError):
    """The deployment's terminal session limit is reached."""


def resolve_shell(kind: ShellKind) -> list[str]:
    """Resolve the argument vector prefix that starts one shell.

    Args:
        kind: The shell to start.

    Returns:
        The argument vector prefix, for example ``["/bin/bash"]``.

    Raises:
        ShellUnavailableError: When the host has no such shell.
    """
    if kind == "bash":
        for candidate in ("/bin/bash", "/usr/bin/bash"):
            if os.path.exists(candidate):
                return [candidate]
        found = shutil.which("bash")
        if found is not None:
            return [found]
        raise ShellUnavailableError("No bash shell is available on this host.")
    if kind == "pwsh":
        for candidate in ("pwsh", "powershell"):
            found = shutil.which(candidate)
            if found is not None:
                return [found]
        raise ShellUnavailableError("No PowerShell shell is available on this host.")
    if kind == "cmd":
        if os.name != "nt":
            raise ShellUnavailableError("cmd.exe is only available on Windows.")
        found = shutil.which("cmd")
        return [found or "cmd", "/Q"]
    raise ShellUnavailableError(f"Unknown shell kind: {kind!r}.")


def available_shells() -> tuple[ShellKind, ...]:
    """Return the shell kinds this host can actually start.

    Returns:
        The kinds that resolve without an error.
    """
    kinds: list[ShellKind] = []
    for kind in SHELL_KINDS:
        try:
            resolve_shell(kind)
        except ShellUnavailableError:
            continue
        kinds.append(kind)
    return tuple(kinds)


def default_shell() -> ShellKind:
    """Return the best interactive shell available on this host.

    Returns:
        ``bash`` on POSIX hosts when it is installed, or the first usable
        shell for the host.  Windows prefers PowerShell and then ``cmd``.

    Raises:
        ShellUnavailableError: When no supported shell is installed.
    """
    available = available_shells()
    preferences: tuple[ShellKind, ...]
    if os.name == "nt":
        preferences = ("pwsh", "cmd", "bash")
    else:
        preferences = ("bash", "pwsh", "cmd")
    for kind in preferences:
        if kind in available:
            return kind
    raise ShellUnavailableError("No supported interactive shell is available on this host.")


def signal_number(name: str) -> int | None:
    """Return the number of one supported signal.

    Args:
        name: The signal's name, such as ``SIGINT``.  A name without the
            ``SIG`` prefix is accepted as well.

    Returns:
        The signal's number, or None when the host has no such signal.
    """
    normalized = str(name or "").strip().upper()
    if not normalized.startswith("SIG"):
        normalized = f"SIG{normalized}"
    if normalized not in SUPPORTED_SIGNALS:
        return None
    number = getattr(signal, normalized, None)
    if number is None:
        return None
    return int(number)


def _build_argv(kind: ShellKind, command: str | None) -> list[str]:
    """Build the argument vector that starts one shell.

    Args:
        kind: The shell to start.
        command: The command to run at startup, or None for an interactive
            shell.

    Returns:
        The complete argument vector.
    """
    prefix = resolve_shell(kind)
    if not command:
        # No startup command: the shell is the session, and the agent talks
        # to it for as long as it lives.
        if kind == "bash":
            # The host's interactive bashrc replaces PS1 with a prompt that
            # abbreviates the workspace as `~`. Keep this session's prompt
            # controlled by its workspace environment while retaining Bash's
            # real PTY, readline, job-control, and shell semantics.
            # Inject the controlled prompt marker (OSC 133;D;) for readiness
            # detection, mirroring the AverQel KineSis readiness protocol.
            return [*prefix, "--noprofile", "--norc", "-i"]
        if kind == "pwsh":
            # pwsh startup with UTF-8 encoding preamble and prompt function.
            return [*prefix, "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass"]
        return prefix
    # A startup command is the session's process. It ends with the command.
    if kind == "bash":
        return [*prefix, "-c", command]
    if kind == "pwsh":
        return [*prefix, "-NoLogo", "-NoProfile", "-Command", command]
    return [*prefix, "/C", command]


def _sandbox_mode(settings: Any) -> str:
    """Return the containment mode the deployment runs in.

    Args:
        settings: The deployment settings in force.

    Returns:
        ``read-only``, ``workspace-write``, or ``danger-full-access``.
    """
    return str(
        getattr(settings, "deepspace_sandbox_policy", None)
        or getattr(settings, "deepspace_permission_mode", "workspace-write")
    )


def _setting_int(settings: Any, name: str, default: int) -> int:
    """Read one positive integer setting, falling back to a default.

    Args:
        settings: The deployment settings in force.
        name: The setting's name.
        default: The value to use when the setting is absent or unusable.

    Returns:
        The setting's value.
    """
    try:
        value = int(getattr(settings, name, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _setting_float(settings: Any, name: str, default: float) -> float:
    """Read one number setting, falling back to a default.

    Args:
        settings: The deployment settings in force.
        name: The setting's name.
        default: The value to use when the setting is absent or unusable.

    Returns:
        The setting's value.
    """
    try:
        value = float(getattr(settings, name, default))
    except (TypeError, ValueError):
        return default
    return value if value >= 0 else default


def build_session_environment(
    *,
    workspace: Path,
    shell: ShellKind,
    mode: str = "workspace-write",
) -> dict[str, str]:
    """Build the reduced environment a session's child receives.

    The child must not inherit the server's environment, because that
    environment holds the deployment's credentials.  The session therefore
    receives a fixed list of variables: the program search path, the locale,
    the terminal type, the workspace as the home directory, a temporary
    directory inside the workspace, and the markers that tell a program it
    runs under DeepSpace.

    Args:
        workspace: The workspace root the session is confined to.
        shell: The shell kind the session runs.
        mode: The deployment's containment mode, reported to the child.

    Returns:
        The environment for the child process.
    """
    normalized_mode = str(mode or "workspace-write").strip().lower()
    temp_dir = workspace / TEMP_DIR_NAME
    if normalized_mode == "workspace-write":
        try:
            temp_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            temp_dir = workspace
    elif normalized_mode == "read-only":
        fallback_temp = str(workspace) if sys.platform == "win32" else "/tmp"
        temp_dir = Path(os.environ.get("TEMP") or os.environ.get("TMP") or fallback_temp)
    else:
        fallback_temp = str(workspace) if sys.platform == "win32" else "/tmp"
        temp_dir = Path(
            os.environ.get("TMPDIR")
            or os.environ.get("TEMP")
            or os.environ.get("TMP")
            or fallback_temp
        )
    home = (
        os.environ.get("HOME") or str(workspace)
        if normalized_mode == "danger-full-access"
        else str(workspace)
    )
    environment = {
        "PATH": os.environ.get("PATH") or DEFAULT_PATH,
        "HOME": home,
        "TMPDIR": str(temp_dir),
        "LANG": os.environ.get("LANG") or DEFAULT_LANG,
        "TERM": "xterm-256color",
        "COLORTERM": "truecolor",
        "CLICOLOR": "1",
        "LS_COLORS": os.environ.get("LS_COLORS")
        or "di=01;34:ln=01;36:mh=00:pi=40;33:so=01;35:do=01;35:bd=40;33;01:cd=40;33;01:or=40;31;01:mi=00:su=37;41:sg=30;43:ca=00:tw=30;42:ow=34;42:st=37;44:ex=01;32:",
        "DEEPSPACE_SHELL": "1",
        "DEEPSPACE_SANDBOX": "1",
        "DEEPSPACE_SANDBOX_MODE": mode,
        "DEEPSPACE_SHELL_KIND": str(shell),
        "DEEPSPACE_WORKSPACE": str(workspace),
    }
    if sys.platform == "win32":
        # Windows process creation and common console tools depend on these
        # host variables. Keep the terminal environment reduced while
        # preserving the OS runtime locations needed by Python and pywinpty.
        for name in ("SYSTEMROOT", "WINDIR", "COMSPEC"):
            value = os.environ.get(name)
            if value:
                environment[name] = value
        environment["TEMP"] = str(temp_dir)
        environment["TMP"] = str(temp_dir)
    if shell == "bash":
        # HOME intentionally points at the workspace for the reduced shell
        # environment. Bash would render that directory as `~`, so keep the
        # prompt honest by showing the actual current directory with ANSI colors.
        environment["PS1"] = r"\[\e[01;32m\]\u@\h\[\e[00m\]:\[\e[01;34m\]$(pwd)\[\e[00m\]\$ "
    return environment


def _open_pty() -> tuple[int, int]:
    """Open a pseudo-terminal pair.

    Returns:
        The master and slave file descriptors.
    """
    import pty  # noqa: PLC0415 - the module exists only on POSIX hosts.

    return pty.openpty()


def _set_pty_size(slave_fd: int, *, rows: int, columns: int) -> None:
    """Set the initial terminal window size before the child starts."""
    import fcntl  # noqa: PLC0415 - POSIX terminal support is optional.
    import struct  # noqa: PLC0415 - POSIX terminal support is optional.
    import termios  # noqa: PLC0415 - POSIX terminal support is optional.

    fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))


async def _connect_reader(master_fd: int) -> tuple[asyncio.StreamReader, asyncio.ReadTransport]:
    """Connect a pseudo-terminal's master end to the event loop.

    Args:
        master_fd: The master file descriptor of the pseudo-terminal.

    Returns:
        The reader that yields the child's output and the transport that
        owns the descriptor.
    """
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    pipe = os.fdopen(master_fd, "rb", buffering=0)
    try:
        transport, _ = await loop.connect_read_pipe(lambda: protocol, pipe)
    except BaseException:
        pipe.close()
        raise
    return reader, transport


def _child_pids(pid: int) -> list[int]:
    """Return the pids of one process's direct children.

    Args:
        pid: The process whose children to read.

    Returns:
        The children's pids, or an empty list when the host does not publish
        them.
    """
    try:
        record = Path(f"/proc/{pid}/task/{pid}/children").read_text(encoding="ascii")
    except (OSError, ValueError):
        return []
    return [int(part) for part in record.split() if part.isdigit()]


def _terminal_foreground_pgid(pid: int) -> int | None:
    """Read the foreground process group of one process's terminal.

    Args:
        pid: The process whose terminal to read.

    Returns:
        The terminal's foreground process group, or None when the host does
        not publish it.
    """
    try:
        record = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
    except (OSError, ValueError):
        return None
    fields = record.rsplit(")", 1)[-1].split()
    if len(fields) < 6:
        return None
    try:
        return int(fields[5])
    except ValueError:
        return None


def _read_syscall(pid: int) -> tuple[int, list[int]] | None:
    """Read the system call one process is blocked in.

    Args:
        pid: The process to inspect.

    Returns:
        The system call's number and its arguments, or None when the process
        is running or the host does not publish the record.
    """
    try:
        record = Path(f"/proc/{pid}/syscall").read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return None
    if not record or record == "running" or record.startswith("-1 "):
        return None
    fields = record.split()
    try:
        number = int(fields[0])
        arguments = [int(field, 16) for field in fields[1:7]]
    except ValueError:
        return None
    return number, arguments


def _fd_set_has_stdin(pid: int, address: int) -> bool:
    """Report whether a select call watches the process's standard input.

    Args:
        pid: The process that made the call.
        address: The address of the descriptor set.

    Returns:
        True when the set holds the standard input.
    """
    if address == 0:
        return False
    try:
        with open(f"/proc/{pid}/mem", "rb", buffering=0) as memory:
            data = os.pread(memory.fileno(), 8, address)
    except OSError:
        return False
    if len(data) < 8:
        return False
    return int.from_bytes(data[:8], "little") % 2 == 1


def _poll_has_stdin(pid: int, address: int, count: int) -> bool:
    """Report whether a poll call watches the process's standard input.

    Args:
        pid: The process that made the call.
        address: The address of the descriptor array.
        count: The number of descriptors in the array.

    Returns:
        True when the array holds the standard input.
    """
    if address == 0 or count <= 0:
        return False
    try:
        with open(f"/proc/{pid}/mem", "rb", buffering=0) as memory:
            data = os.pread(memory.fileno(), min(count, 1024) * 8, address)
    except OSError:
        return False
    for offset in range(0, len(data) - 7, 8):
        descriptor = int.from_bytes(data[offset : offset + 4], "little", signed=True)
        events = int.from_bytes(data[offset + 4 : offset + 8], "little", signed=True)
        if descriptor == 0 and events & 0x001:
            return True
    return False


def _epoll_has_stdin(pid: int, epfd: int) -> bool:
    """Report whether an epoll call watches the process's standard input.

    Args:
        pid: The process that made the call.
        epfd: The descriptor of the epoll set.

    Returns:
        True when the set holds the standard input.
    """
    try:
        record = Path(f"/proc/{pid}/fdinfo/{epfd}").read_text(encoding="ascii")
    except OSError:
        return False
    return any(re.match(r"^tfd:\s+0\b", line.strip()) is not None for line in record.splitlines())


def _waits_for_stdin(pid: int) -> bool:
    """Report whether one process is blocked reading its standard input.

    A process that waits for terminal input blocks in a system call that
    watches its standard input.  The kernel publishes the call in
    ``/proc/<pid>/syscall``, and the descriptors it watches are readable
    from the process's memory.

    Args:
        pid: The process to inspect.

    Returns:
        True when the process waits for its standard input.
    """
    blocked = _read_syscall(pid)
    if blocked is None:
        return False
    number, arguments = blocked
    first = arguments[0] if len(arguments) > 0 else 0
    second = arguments[1] if len(arguments) > 1 else 0
    third = arguments[2] if len(arguments) > 2 else 0
    for table in SYSCALL_TABLES.values():
        if number == table["read"]:
            return first == 0
        if number == table.get("select") or number == table.get("pselect"):
            return first >= 1 and _fd_set_has_stdin(pid, second)
        if number == table.get("poll") or number == table.get("ppoll"):
            return second >= 1 and _poll_has_stdin(pid, first, second)
        if number == table.get("epoll_wait") or number == table.get("epoll_pwait"):
            return third >= 1 and _epoll_has_stdin(pid, first)
    return False


def classify_wait(
    observation: WaitObservation,
    *,
    idle_window_seconds: float,
    budget_seconds: float,
) -> WaitReason | None:
    """Return the reason a write settled with, or None while it keeps waiting.

    The reasons are reported in the order of the evidence behind them.  A
    session whose process is gone settles first, because no other reason
    applies to it.  A session that is blocked waiting for input settles next,
    because the kernel records that state exactly.  A session that went quiet
    settles next, because silence only suggests that the command finished.  A
    write that ran out of time settles last.

    Args:
        observation: What one observation of the session found.
        idle_window_seconds: The silence after which the session counts as
            idle.
        budget_seconds: The longest the write may wait.

    Returns:
        The reason the write settled with, or None while it keeps waiting.
    """
    if not observation.alive:
        return "session_exit"
    if (
        observation.waiting_for_input
        and observation.produced_output
        and observation.waiting_streak >= WAIT_CONFIRMATIONS
        and observation.elapsed_seconds >= WAIT_SETTLE_SECONDS
    ):
        return "stdin_read"
    if observation.idle_seconds >= idle_window_seconds:
        return "inferred_idle"
    if observation.elapsed_seconds >= budget_seconds:
        return "timeout"
    return None


async def _wait_for_reason(
    process: TerminalBackendSession,
    *,
    budget_seconds: float,
    idle_window_seconds: float = DEFAULT_IDLE_WINDOW_SECONDS,
) -> WaitReason:
    """Wait until a session reports why it stopped.

    The wait observes the session rather than the write: the session's
    process, its foreground state, and its output.  A session that is asked
    for more input is reported as such, a session that goes quiet is reported
    as probably finished, and a session that runs past the budget is reported
    as timed out.

    Args:
        process: The session's process.
        budget_seconds: The longest the wait may last.
        idle_window_seconds: The silence after which the session counts as
            idle.

    Returns:
        The reason the session settled with.
    """
    started = time.monotonic()
    bytes_at_start = process.produced_bytes
    last_output = started
    streak = 0
    while True:
        now = time.monotonic()
        alive = process.is_running
        produced = process.produced_bytes > bytes_at_start
        if produced:
            last_output = max(last_output, process.last_output_at)
        waiting = alive and process.waits_for_input()
        streak = streak + 1 if waiting else 0
        from .jobs import WaitObservation

        reason = classify_wait(
            WaitObservation(
                alive=alive,
                waiting_for_input=waiting,
                produced_output=produced,
                waiting_streak=streak,
                elapsed_seconds=now - started,
                idle_seconds=now - last_output,
            ),
            idle_window_seconds=idle_window_seconds,
            budget_seconds=budget_seconds,
        )
        if reason is not None:
            return reason
        await asyncio.sleep(WAIT_POLL_INTERVAL_SECONDS)


type TerminalSessionList = list[TerminalSession]

type TerminalJobList = list[TerminalJob]


def _resolve_working_directory(
    workspace: Path, raw_cwd: str | None, mode: str = "workspace-write"
) -> Path:
    """Resolve the directory a session runs in.

    Args:
        workspace: The workspace root the session is confined to.
        raw_cwd: The workspace-relative directory, or None for the root.

    Returns:
        The absolute working directory.

    Raises:
        WorkspacePathError: When the directory leaves the workspace.
        TerminalError: When the directory is missing or is not a directory.
    """
    if not raw_cwd:
        return workspace
    resolved = resolve_conversation_path(workspace, raw_cwd, mode)
    if not resolved.absolute.is_dir():
        raise TerminalError("The terminal working directory does not exist or is not a directory.")
    return resolved.absolute


_MANAGER: TerminalManager | None = None


def terminal_manager() -> TerminalManager:
    """Return the process-wide terminal manager.

    Returns:
        The manager that owns this deployment's live terminal sessions.
    """
    global _MANAGER
    if _MANAGER is None:
        from .manager import TerminalManager

        _MANAGER = TerminalManager()
    return _MANAGER


__all__ = [
    "Any",
    "DEFAULT_IDLE_TIMEOUT_SECONDS",
    "DEFAULT_IDLE_WINDOW_SECONDS",
    "DEFAULT_LANG",
    "DEFAULT_MAX_BUFFER_BYTES",
    "DEFAULT_MAX_SESSIONS",
    "DEFAULT_MAX_SESSIONS_PER_CONVERSATION",
    "DEFAULT_PATH",
    "DEFAULT_READ_BYTES",
    "Literal",
    "MAX_READ_BYTES",
    "MAX_WAIT_SECONDS",
    "Mapping",
    "Path",
    "SHELL_KINDS",
    "SUPPORTED_SIGNALS",
    "SYSCALL_TABLES",
    "SandboxUnavailableError",
    "Sequence",
    "ShellKind",
    "ShellUnavailableError",
    "TEMP_DIR_NAME",
    "TYPE_CHECKING",
    "TerminalBackend",
    "TerminalBackendRegistry",
    "TerminalBackendSession",
    "TerminalBackendSpawnSpec",
    "TerminalError",
    "TerminalLimitError",
    "TerminalNotFoundError",
    "UTC",
    "WAIT_CONFIRMATIONS",
    "WAIT_POLL_INTERVAL_SECONDS",
    "WAIT_SETTLE_SECONDS",
    "_ANY_AGENT",
    "_MANAGER",
    "_build_argv",
    "_child_pids",
    "_connect_reader",
    "_epoll_has_stdin",
    "_fd_set_has_stdin",
    "_open_pty",
    "_poll_has_stdin",
    "_read_syscall",
    "_resolve_working_directory",
    "_sandbox_mode",
    "_set_pty_size",
    "_setting_float",
    "_setting_int",
    "_terminal_foreground_pgid",
    "_wait_for_reason",
    "_waits_for_stdin",
    "asyncio",
    "available_shells",
    "build_sandbox_command",
    "build_session_environment",
    "builtins",
    "cast",
    "classify_wait",
    "contextlib",
    "dataclass",
    "datetime",
    "default_shell",
    "deque",
    "field",
    "json",
    "logger",
    "logging",
    "os",
    "re",
    "replace",
    "resolve_conversation_path",
    "resolve_shell",
    "runner_options",
    "shutil",
    "signal",
    "signal_number",
    "struct",
    "sys",
    "terminal_manager",
    "time",
    "uuid",
    "workspace_root_for",
]
