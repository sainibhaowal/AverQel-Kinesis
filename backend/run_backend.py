from __future__ import annotations

import os
import sys
from datetime import UTC

# The frozen desktop backend doubles as the Python interpreter inside its OS
# sandbox. Handle this private child mode before importing or starting the API.
if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "--deepspace-sandbox-python":
    import runpy

    script_path, *script_args = sys.argv[2:]
    sys.argv = [script_path, *script_args]
    runpy.run_path(script_path, run_name="__main__")
    raise SystemExit(0)

from app.core.console_output import configure_console_output

configure_console_output()

if __name__ == "__main__" and sys.argv[1:] == ["--verify-runtime-manifest"]:
    from app.deepspace.services.runtime.runtime_manifest import (
        RuntimeManifestError,
        verify_frozen_runtime_manifest,
    )

    try:
        verified_runtime = verify_frozen_runtime_manifest()
    except RuntimeManifestError as exc:
        print(f"Packaged runtime verification failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(
        "Packaged runtime verified: "
        f"{verified_runtime.platform}/{verified_runtime.architecture}, "
        f"Python {verified_runtime.python_version}, "
        f"{len(verified_runtime.packages)} bundled packages."
    )
    raise SystemExit(0)

import uvicorn  # noqa: E402 - skip the packaged-manifest command above first

# Resolve the .averqel-harness home directory before settings are loaded so that
# the DATABASE_URL and LOCAL_STORAGE_PATH env overrides are visible to
# pydantic-settings when it constructs the Settings singleton.
from app.core.averqel_home import (  # noqa: E402 - configure settings after manifest-only exit
    averqel_storage_path,
    ensure_local_provider_secret_keyring,
    get_averqel_home,
    sqlite_url,
)
from app.core.dev_server import (  # noqa: E402 - configure settings only after manifest verification
    backend_bind_host,
    graceful_shutdown_timeout,
)


def _configure_averqel_env() -> None:
    """Inject .averqel-harness-rooted paths into the environment.

    This must run before ``get_settings()`` is first called so pydantic-settings
    picks up the correct paths when it reads ``AKS_DATABASE_URL`` and
    ``AKS_LOCAL_STORAGE_PATH``.

    The local deployment also turns the DeepSpace browser runtime on.  It is
    the single-machine app, where a browser on the host is the normal case,
    and the choice is made here so that it is the deployment's own decision
    rather than a rule hidden in the runtime.  A deployment that sets the
    variable keeps its own value.
    """
    home = get_averqel_home()
    # Local single-machine launches default to ~/Kinesis for the user's workspace
    # while keeping ~/.averqel-harness strictly for app data.
    os.environ.setdefault("AVERQEL_DESKTOP_LOCAL_RUNTIME", "1")
    # Only set if not already overridden by a deployment operator.
    os.environ.setdefault("AKS_DATABASE_URL", sqlite_url("knowledge.db"))
    os.environ.setdefault("AKS_LOCAL_STORAGE_PATH", str(averqel_storage_path()))
    huggingface_home = home / "cache" / "huggingface"
    huggingface_home.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(huggingface_home))
    os.environ.setdefault("HF_HUB_CACHE", str(huggingface_home / "hub"))
    os.environ.setdefault("TRANSFORMERS_CACHE", str(huggingface_home / "hub"))
    os.environ.setdefault("AKS_DEEPSPACE_BROWSER_ENABLED", "true")
    os.environ.setdefault("AKS_DEEPSPACE_BROWSER_AUTOMATION_ENABLED", "true")
    # SearXNG is installed into the user's AverQel home and supervised by the
    # local API. Explicit user settings still take precedence.
    os.environ.setdefault("AKS_SEARXNG_BASE_URL", "http://127.0.0.1:8888")
    os.environ.setdefault("AKS_SEARXNG_LOCAL_RUNTIME_ENABLED", "true")
    if not os.environ.get("AKS_PROVIDER_SECRET_ACTIVE_KID") and not os.environ.get(
        "AKS_PROVIDER_SECRET_KEYRING_JSON"
    ):
        active_kid, keyring_json = ensure_local_provider_secret_keyring()
        os.environ["AKS_PROVIDER_SECRET_ACTIVE_KID"] = active_kid
        os.environ["AKS_PROVIDER_SECRET_KEYRING_JSON"] = keyring_json
    print(f"✓ AverQel home: {home}")


# Configure environment BEFORE importing database modules, which call get_settings()
# at module level (e.g., app.platform.database.session line 39).
_configure_averqel_env()

from app.platform.database import model_registry  # noqa: E402, F401  # after environment bootstrap
from app.platform.database.base import Base  # noqa: E402  # after environment bootstrap
from app.platform.database.session import get_engine  # noqa: E402  # after environment bootstrap
from app.platform.database.sqlite_compat import (  # noqa: E402
    repair_local_schema_drift,
    sanitize_metadata_for_sqlite,
)  # noqa: E402  # after environment bootstrap
from app.platform.embedded_redis import (  # noqa: E402
    setup_embedded_redis,
)


def seed_local_admin() -> None:
    """Ensure local workspace and full admin operator exist in SQLite."""
    import uuid
    from datetime import datetime

    from app.auth.models.role import Role
    from app.auth.models.tenant import Tenant
    from app.auth.models.user import User
    from app.auth.models.user_role import UserRole
    from app.platform.database.session import managed_db_session

    local_tenant_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    local_user_id = uuid.UUID("00000000-0000-0000-0000-000000000002")

    with managed_db_session() as session:
        tenant = session.query(Tenant).filter_by(id=local_tenant_id).first()
        if not tenant:
            tenant = Tenant(id=local_tenant_id, name="Local Default Workspace")
            session.add(tenant)
            session.flush()

        roles_list = [
            "admin",
            "staff",
            "feedback_manager",
            "collection_moderator",
            "support_manager",
            "user",
        ]
        for r_name in roles_list:
            role = session.query(Role).filter_by(name=r_name).first()
            if not role:
                role = Role(name=r_name, description=f"Local {r_name} role")
                session.add(role)
        session.flush()

        from app.auth.security import hash_password

        user = session.query(User).filter_by(id=local_user_id).first()
        if not user:
            user = User(
                id=local_user_id,
                tenant_id=local_tenant_id,
                email="admin@averqel.local",
                display_name="Local Admin",
                collection_code="LOCAL01",
                password_hash=hash_password("local_first_nopass"),
                is_active=True,
                onboarding_completed_at=datetime.now(UTC),
            )
            session.add(user)
            session.flush()
        elif user.password_hash == "local_first_nopass":
            user.password_hash = hash_password("local_first_nopass")
            session.flush()

        for r_name in [
            "admin",
            "staff",
            "feedback_manager",
            "collection_moderator",
            "support_manager",
        ]:
            role = session.query(Role).filter_by(name=r_name).first()
            if role:
                ur = (
                    session.query(UserRole)
                    .filter_by(tenant_id=local_tenant_id, user_id=local_user_id, role_id=role.id)
                    .first()
                )
                if not ur:
                    session.add(
                        UserRole(tenant_id=local_tenant_id, user_id=local_user_id, role_id=role.id)
                    )

        session.commit()
        print("✓ Local default admin user & workspace verified (admin@averqel.local)")


def _seed_user_default_conversation() -> None:
    """Create the pseudo-conversation used for user default presets.

    The pseudo-conversation has UUID int=0 and is used to store the
    user's default agent mode choice in the session log without a
    real conversation.
    """
    import uuid

    from app.deepspace.models.conversations.conversation import Conversation
    from app.platform.database.session import managed_db_session

    user_default_conversation_id = uuid.UUID(int=0)
    local_tenant_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    local_user_id = uuid.UUID("00000000-0000-0000-0000-000000000002")

    with managed_db_session() as session:
        conv = session.query(Conversation).filter_by(id=user_default_conversation_id).first()
        if not conv:
            conv = Conversation(
                id=user_default_conversation_id,
                tenant_id=local_tenant_id,
                user_id=local_user_id,
                title="__user_default_preset__",
                kind="deepspace",
            )
            session.add(conv)
            session.commit()


def init_local_system() -> None:
    """Prepare database, storage, and embedded cache for the local desktop app."""
    # 0. Wire .averqel-harness paths before the settings singleton loads.
    _configure_averqel_env()

    # 1. Initialize embedded in-memory Redis fallback
    setup_embedded_redis()

    # 2. Initialize database inside the configured AverQel home.
    engine = get_engine()
    if engine.dialect.name == "sqlite":
        sanitize_metadata_for_sqlite(Base.metadata)
        Base.metadata.create_all(bind=engine)
        repair_local_schema_drift(engine)
        from app.core.averqel_home import averqel_db_path

        print(f"✓ Local SQLite database initialized at {averqel_db_path('knowledge.db')}")
        seed_local_admin()
        _seed_user_default_conversation()

    # Allow skipping MCP catalog sync for faster local startup (e.g., CI or dev).
    if os.environ.get("AKS_SKIP_MCP_CATALOG_SYNC", "").strip().lower() not in {"1", "true", "yes"}:
        try:
            from scripts.database.seed_reviewed_mcp_catalog import seed_mcp_catalog

            mcp_res = seed_mcp_catalog()
            print(f"✓ Local MCP catalog verified ({mcp_res.get('total', 0)} connectors)")
        except Exception as exc:
            print("Notice: could not auto-seed MCP catalog:", exc)
    else:
        print("⚠ Skipping MCP catalog sync (AKS_SKIP_MCP_CATALOG_SYNC set)")

    # 3. Confirm storage directory inside the configured AverQel home.
    storage = averqel_storage_path()
    print(f"✓ Local storage initialized at {storage}")


if __name__ == "__main__":
    init_local_system()
    port = int(os.environ.get("PORT", os.environ.get("BACKEND_PORT", 10000)))
    reload = os.environ.get("RELOAD", "false").lower() in ("true", "1")
    reload_dirs = [os.path.join(os.path.dirname(__file__), "app")] if reload else None

    # Ensure port is available before trying to bind
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    is_open = sock.connect_ex(("127.0.0.1", port)) == 0
    sock.close()
    if is_open:
        if os.environ.get("AVERQEL_DESKTOP_PACKAGED", "").strip() == "1":
            print(
                f"✗ Desktop backend port {port} is already occupied; refusing to use an unrelated local API."
            )
            import sys

            sys.exit(1)
        print(f"✓ Backend server is already running and active on http://127.0.0.1:{port}")
        import sys

        sys.exit(0)

    uvicorn.run(
        "app.main:app",
        host=backend_bind_host(os.environ),
        port=port,
        reload=reload,
        reload_dirs=reload_dirs,
        # OAuth loopback callbacks carry one-time authorization codes in their
        # query string. Keep those URLs out of standalone desktop access logs.
        access_log=not (
            os.environ.get("AVERQEL_DESKTOP_PACKAGED", "").strip() == "1"
            or os.environ.get("AVERQEL_DESKTOP_LOCAL_RUNTIME", "").strip() == "1"
        ),
        timeout_graceful_shutdown=graceful_shutdown_timeout(source_reload=reload),
    )
