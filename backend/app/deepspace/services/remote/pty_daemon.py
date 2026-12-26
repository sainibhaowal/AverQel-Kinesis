"""Persistent daemonized PTY registry and scrollback log store for DeepSpace.

Tracks live terminal sessions on disk under ``<averqel_home>/pty_daemon/`` so
sessions and their scrollback history can be inspected and transparently
restored across backend or UI restarts.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings

MAX_PTY_LOG_BYTES = 524_288  # 512 KiB per session log
_LOCK = threading.Lock()


@dataclass(frozen=True, slots=True)
class PersistedPTYRecord:
    """Persisted metadata for a DeepSpace terminal PTY session."""

    session_id: str
    tenant_id: str
    user_id: str
    conversation_id: str
    shell: str
    cwd: str
    pid: int
    pty: bool
    created_at: str
    last_used_at: str

    def to_dict(self, *, pid_alive: bool | None = None) -> dict[str, Any]:
        payload = asdict(self)
        if pid_alive is not None:
            payload["pid_alive"] = pid_alive
        return payload


def _daemon_dir(settings: Settings | None = None) -> Path:
    resolved = settings or get_settings()
    averqel_home = getattr(resolved, "averqel_home", None) or os.environ.get("AVERQEL_HOME")
    base_home = Path(averqel_home) if averqel_home else (Path.home() / ".averqel-harness")
    target = (base_home / "pty_daemon").resolve()
    target.mkdir(parents=True, exist_ok=True)
    return target


def _sessions_file(settings: Settings | None = None) -> Path:
    return _daemon_dir(settings) / "sessions.json"


def _log_file(session_id: str, settings: Settings | None = None) -> Path:
    logs_dir = _daemon_dir(settings) / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    safe_id = "".join(ch for ch in session_id if ch.isalnum() or ch in "-_") or "session"
    return logs_dir / f"{safe_id}.log"


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _load_all_unlocked(settings: Settings | None = None) -> dict[str, dict[str, Any]]:
    path = _sessions_file(settings)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
    except (OSError, json.JSONDecodeError):
        return {}
    return {}


def _save_all_unlocked(
    records: dict[str, dict[str, Any]], settings: Settings | None = None
) -> None:
    path = _sessions_file(settings)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(records, indent=2), encoding="utf-8")
    tmp.replace(path)


def register_pty_session(
    record: PersistedPTYRecord,
    *,
    settings: Settings | None = None,
) -> None:
    """Persist a newly opened PTY session record."""
    with _LOCK:
        records = _load_all_unlocked(settings)
        records[record.session_id] = record.to_dict()
        _save_all_unlocked(records, settings)


def unregister_pty_session(
    session_id: str,
    *,
    settings: Settings | None = None,
) -> bool:
    """Remove a closed PTY session record and its log file."""
    with _LOCK:
        records = _load_all_unlocked(settings)
        existed = session_id in records
        if existed:
            records.pop(session_id, None)
            _save_all_unlocked(records, settings)
    log_path = _log_file(session_id, settings)
    if log_path.is_file():
        try:
            log_path.unlink()
        except OSError:
            pass
    return existed


def append_pty_log(
    session_id: str,
    text: str,
    *,
    settings: Settings | None = None,
) -> None:
    """Append output to the bounded scrollback log for ``session_id``."""
    if not text:
        return
    log_path = _log_file(session_id, settings)
    encoded = text.encode("utf-8", errors="replace")
    with _LOCK:
        existing = b""
        if log_path.is_file():
            try:
                existing = log_path.read_bytes()
            except OSError:
                existing = b""
        combined = (existing + encoded)[-MAX_PTY_LOG_BYTES:]
        log_path.write_bytes(combined)


def read_pty_log(
    session_id: str,
    *,
    max_bytes: int = 65_536,
    settings: Settings | None = None,
) -> str:
    """Read the tail of the persisted scrollback log for ``session_id``."""
    log_path = _log_file(session_id, settings)
    if not log_path.is_file():
        return ""
    try:
        raw = log_path.read_bytes()
    except OSError:
        return ""
    if max_bytes > 0 and len(raw) > max_bytes:
        raw = raw[-max_bytes:]
    return raw.decode("utf-8", errors="replace")


def list_persisted_pty_sessions(
    *,
    tenant_id: str,
    user_id: str,
    conversation_id: str | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Return persisted PTY sessions scoped to the caller."""
    with _LOCK:
        records = _load_all_unlocked(settings)

    results: list[dict[str, Any]] = []
    for item in records.values():
        if str(item.get("tenant_id")) != str(tenant_id):
            continue
        if str(item.get("user_id")) != str(user_id):
            continue
        if conversation_id is not None and str(item.get("conversation_id")) != str(conversation_id):
            continue
        pid = int(item.get("pid") or 0)
        results.append(
            {
                **item,
                "pid_alive": _is_pid_alive(pid),
                "restored_at": datetime.now(UTC).isoformat(),
            }
        )
    results.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return results


def get_persisted_pty_session(
    session_id: str,
    *,
    tenant_id: str,
    user_id: str,
    conversation_id: str,
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    """Return a single persisted PTY session owned by the caller, or ``None``."""
    with _LOCK:
        records = _load_all_unlocked(settings)
    item = records.get(str(session_id))
    if not item:
        return None
    if (
        str(item.get("tenant_id")) != str(tenant_id)
        or str(item.get("user_id")) != str(user_id)
        or str(item.get("conversation_id")) != str(conversation_id)
    ):
        return None
    return dict(item)
