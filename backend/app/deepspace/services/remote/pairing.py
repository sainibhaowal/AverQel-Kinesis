"""One-time server pairing and paired remote machine registry for DeepSpace.

Issues short-lived, single-use cryptographically random pairing codes bound to
the issuing tenant and user.  Consuming a valid code atomically invalidates it
and registers a paired machine entry under ``get_averqel_home()`` so CLI,
desktop, or remote AverQel instances can connect without SSH port-forwarding.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from app.core.averqel_home import ensure_local_provider_secret_keyring, get_averqel_home
from app.core.config import get_settings
from app.providers.services.management.provider_secret_crypto import (
    ProviderSecretCrypto,
    ProviderSecretCryptoError,
)

__all__ = [
    "DEFAULT_PAIRING_TTL_SECONDS",
    "PairedMachine",
    "PairingCode",
    "PairingError",
    "ServerPairingService",
    "get_pairing_service",
]

DEFAULT_PAIRING_TTL_SECONDS = 300
MAX_PENDING_CODES = 1_000
_MACHINE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class PairingError(ValueError):
    """Raised when a pairing code or machine registration is invalid."""


@dataclass(frozen=True, slots=True)
class PairingCode:
    code: str
    tenant_id: str
    user_id: str
    tunnel_url: str | None
    expires_at: float
    expires_in: int


@dataclass(frozen=True, slots=True)
class PairedMachine:
    id: str
    name: str
    tenant_id: str
    user_id: str
    tunnel_url: str | None
    token_hash: str
    created_at: float
    remote_token: str | None = field(default=None, repr=False)
    remote_token_ciphertext: str | None = None
    remote_token_nonce: str | None = None
    remote_token_kid: str | None = None

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "tunnel_url": self.tunnel_url,
            "created_at": self.created_at,
        }


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _validate_machine_name(name: str) -> str:
    cleaned = name.strip()
    if not _MACHINE_NAME_RE.fullmatch(cleaned):
        raise PairingError(
            "Machine name must be 1-64 characters using letters, digits, '.', '_', or '-'."
        )
    return cleaned


def _validate_tunnel_url(url: str | None) -> str | None:
    if url is None:
        return None
    cleaned = url.strip().rstrip("/")
    if not cleaned:
        return None
    if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
        raise PairingError("Tunnel URL must start with http:// or https://.")
    if "@" in cleaned.split("://", 1)[1].split("/", 1)[0]:
        raise PairingError("Tunnel URL must not embed credentials.")
    return cleaned


class ServerPairingService:
    """Thread-safe one-time pairing code issuer and paired machine store."""

    def __init__(
        self,
        *,
        home_dir: Path | None = None,
        ttl_seconds: int = DEFAULT_PAIRING_TTL_SECONDS,
        crypto: ProviderSecretCrypto | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._ttl_seconds = max(1, int(ttl_seconds))
        self._home_dir = home_dir
        self._crypto = crypto
        self._pending: dict[str, PairingCode] = {}

    def _secret_crypto(self) -> ProviderSecretCrypto:
        if self._crypto is None:
            settings = get_settings()
            if (
                settings.provider_secret_backend == "env_keyring"
                and not settings.provider_secret_keyring_json
            ):
                active_kid, keyring_json = ensure_local_provider_secret_keyring()
                settings = settings.model_copy(
                    update={
                        "provider_secret_active_kid": active_kid,
                        "provider_secret_keyring_json": keyring_json,
                    }
                )
            self._crypto = ProviderSecretCrypto(settings)
        return self._crypto

    @staticmethod
    def _remote_token_aad(machine: PairedMachine) -> bytes:
        return (
            "deepspace-paired-machine-token:v1:"
            f"{machine.tenant_id}:{machine.user_id}:{machine.id}"
        ).encode()

    def _store_dir(self) -> Path:
        base = self._home_dir if self._home_dir is not None else Path(get_averqel_home())
        return base / "deepspace_machines"

    def _tenant_file(self, tenant_id: str) -> Path:
        safe_tenant = re.sub(r"[^A-Za-z0-9._-]", "_", str(tenant_id))
        return self._store_dir() / f"{safe_tenant}.json"

    def _prune_expired(self, now: float) -> None:
        expired = [code for code, item in self._pending.items() if item.expires_at <= now]
        for code in expired:
            self._pending.pop(code, None)

    def _load_machines(self, tenant_id: str) -> list[PairedMachine]:
        path = self._tenant_file(tenant_id)
        if not path.is_file():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []
        machines: list[PairedMachine] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                machine = PairedMachine(
                    id=str(item["id"]),
                    name=str(item["name"]),
                    tenant_id=str(item["tenant_id"]),
                    user_id=str(item["user_id"]),
                    tunnel_url=item.get("tunnel_url"),
                    token_hash=str(item["token_hash"]),
                    created_at=float(item["created_at"]),
                    remote_token=item.get("remote_token"),
                    remote_token_ciphertext=item.get("remote_token_ciphertext"),
                    remote_token_nonce=item.get("remote_token_nonce"),
                    remote_token_kid=item.get("remote_token_kid"),
                )
                if (
                    machine.remote_token is None
                    and machine.remote_token_ciphertext
                    and machine.remote_token_nonce is not None
                    and machine.remote_token_kid
                ):
                    try:
                        plaintext = self._secret_crypto().decrypt(
                            ciphertext=base64.urlsafe_b64decode(
                                machine.remote_token_ciphertext.encode("ascii")
                            ),
                            nonce=base64.urlsafe_b64decode(
                                machine.remote_token_nonce.encode("ascii")
                            ),
                            kid=machine.remote_token_kid,
                            aad=self._remote_token_aad(machine),
                        )
                        machine = PairedMachine(
                            id=machine.id,
                            name=machine.name,
                            tenant_id=machine.tenant_id,
                            user_id=machine.user_id,
                            tunnel_url=machine.tunnel_url,
                            token_hash=machine.token_hash,
                            created_at=machine.created_at,
                            remote_token=plaintext.decode("utf-8"),
                            remote_token_ciphertext=machine.remote_token_ciphertext,
                            remote_token_nonce=machine.remote_token_nonce,
                            remote_token_kid=machine.remote_token_kid,
                        )
                    except (ProviderSecretCryptoError, UnicodeDecodeError, ValueError) as exc:
                        raise PairingError(
                            "A paired machine token could not be decrypted; re-register that machine."
                        ) from exc
                machines.append(machine)
            except (KeyError, TypeError, ValueError):
                continue
        return machines

    def _save_machines(self, tenant_id: str, machines: list[PairedMachine]) -> None:
        path = self._tenant_file(tenant_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: list[dict[str, Any]] = []
        for machine in machines:
            item = asdict(machine)
            remote_token = item.pop("remote_token", None)
            if remote_token:
                try:
                    encrypted = self._secret_crypto().encrypt(
                        remote_token,
                        aad=self._remote_token_aad(machine),
                    )
                except ProviderSecretCryptoError as exc:
                    raise PairingError("Remote machine token could not be encrypted.") from exc
                item["remote_token_ciphertext"] = base64.urlsafe_b64encode(
                    encrypted.ciphertext
                ).decode("ascii")
                item["remote_token_nonce"] = base64.urlsafe_b64encode(encrypted.nonce).decode(
                    "ascii"
                )
                item["remote_token_kid"] = encrypted.kid
            payload.append(item)
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def issue(
        self,
        *,
        tenant_id: str,
        user_id: str,
        tunnel_url: str | None = None,
    ) -> dict[str, Any]:
        """Issue a single-use pairing code bound to the caller's tenant and user."""
        validated_url = _validate_tunnel_url(tunnel_url)
        now = time.monotonic()
        with self._lock:
            self._prune_expired(now)
            if len(self._pending) >= MAX_PENDING_CODES:
                oldest = next(iter(self._pending))
                self._pending.pop(oldest, None)
            code = secrets.token_urlsafe(24)
            entry = PairingCode(
                code=code,
                tenant_id=str(tenant_id),
                user_id=str(user_id),
                tunnel_url=validated_url,
                expires_at=now + self._ttl_seconds,
                expires_in=self._ttl_seconds,
            )
            self._pending[code] = entry
            return {
                "code": entry.code,
                "expires_in": entry.expires_in,
                "tunnel_url": entry.tunnel_url,
            }

    def consume(
        self,
        *,
        code: str,
        name: str,
        tunnel_url: str | None = None,
    ) -> dict[str, Any]:
        """Consume a pairing code once and register the paired machine."""
        cleaned_code = code.strip()
        if not cleaned_code:
            raise PairingError("Pairing code is required.")
        cleaned_name = _validate_machine_name(name)
        override_url = _validate_tunnel_url(tunnel_url)
        now = time.monotonic()

        with self._lock:
            self._prune_expired(now)
            entry = self._pending.pop(cleaned_code, None)
            if entry is None:
                raise PairingError("Pairing code is invalid or expired.")

            raw_token = secrets.token_urlsafe(32)
            machine = PairedMachine(
                id=str(uuid.uuid4()),
                name=cleaned_name,
                tenant_id=entry.tenant_id,
                user_id=entry.user_id,
                tunnel_url=override_url or entry.tunnel_url,
                token_hash=_hash_token(raw_token),
                created_at=time.time(),
            )
            machines = [
                m
                for m in self._load_machines(entry.tenant_id)
                if not (m.user_id == entry.user_id and m.name == cleaned_name)
            ]
            machines.append(machine)
            self._save_machines(entry.tenant_id, machines)
            return {
                "machine": machine.public_dict(),
                "token": raw_token,
            }

    def register_machine(
        self,
        *,
        tenant_id: str,
        user_id: str,
        name: str,
        tunnel_url: str,
        token: str | None = None,
    ) -> dict[str, Any]:
        """Register or update a paired remote machine directly for an authenticated user."""
        cleaned_name = _validate_machine_name(name)
        validated_url = _validate_tunnel_url(tunnel_url)
        if not validated_url:
            raise PairingError("Tunnel URL is required when registering a machine.")
        raw_token = (token or "").strip()
        stored_token = raw_token or None
        effective_token = raw_token or secrets.token_urlsafe(32)
        with self._lock:
            machine = PairedMachine(
                id=str(uuid.uuid4()),
                name=cleaned_name,
                tenant_id=str(tenant_id),
                user_id=str(user_id),
                tunnel_url=validated_url,
                token_hash=_hash_token(effective_token),
                created_at=time.time(),
                remote_token=stored_token,
            )
            machines = [
                m
                for m in self._load_machines(str(tenant_id))
                if not (m.user_id == str(user_id) and m.name == cleaned_name)
            ]
            machines.append(machine)
            self._save_machines(str(tenant_id), machines)
            return machine.public_dict()

    def list_machines(self, *, tenant_id: str, user_id: str) -> list[dict[str, Any]]:
        """List paired machines owned by the caller."""
        with self._lock:
            return [
                m.public_dict()
                for m in self._load_machines(str(tenant_id))
                if m.user_id == str(user_id)
            ]

    def get_machine(
        self,
        *,
        tenant_id: str,
        user_id: str,
        name_or_id: str,
    ) -> PairedMachine | None:
        """Return a paired machine by name or ID for the caller, or ``None``."""
        target = name_or_id.strip()
        if not target:
            return None
        with self._lock:
            for machine in self._load_machines(str(tenant_id)):
                if machine.user_id == str(user_id) and (
                    machine.name == target or machine.id == target
                ):
                    return machine
        return None

    def authenticate_machine(self, *, machine_id: str, token: str) -> PairedMachine | None:
        """Authenticate an incoming machine-proxy request using constant-time token check."""
        cleaned_id = machine_id.strip()
        cleaned_token = token.strip()
        if not cleaned_id or not cleaned_token:
            return None
        candidate_hash = _hash_token(cleaned_token)
        with self._lock:
            store = self._store_dir()
            if not store.is_dir():
                return None
            for path in store.glob("*.json"):
                tenant_key = path.stem
                for machine in self._load_machines(tenant_key):
                    if machine.id == cleaned_id and hmac.compare_digest(
                        machine.token_hash, candidate_hash
                    ):
                        return machine
        return None

    def remove_machine(
        self,
        *,
        tenant_id: str,
        user_id: str,
        name_or_id: str,
    ) -> bool:
        """Remove a paired machine owned by the caller."""
        target = name_or_id.strip()
        if not target:
            return False
        with self._lock:
            machines = self._load_machines(str(tenant_id))
            kept = [
                m
                for m in machines
                if not (m.user_id == str(user_id) and (m.name == target or m.id == target))
            ]
            if len(kept) == len(machines):
                return False
            self._save_machines(str(tenant_id), kept)
            return True


_PAIRING_SERVICE: ServerPairingService | None = None
_SERVICE_LOCK = threading.Lock()


def get_pairing_service() -> ServerPairingService:
    """Return the process-wide :class:`ServerPairingService` singleton."""
    global _PAIRING_SERVICE
    with _SERVICE_LOCK:
        if _PAIRING_SERVICE is None:
            _PAIRING_SERVICE = ServerPairingService()
        return _PAIRING_SERVICE
