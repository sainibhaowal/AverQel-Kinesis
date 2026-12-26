from __future__ import annotations

from .catalog import MCPRuntimeError, _InMemoryTokenStorage
from .shared import (
    MCP_SDK_AVAILABLE,
    UTC,
    Any,
    AsyncIterator,
    ClientSession,
    ConnectorService,
    Iterable,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthClientProvider,
    OAuthMetadata,
    OAuthToken,
    ProtectedResourceMetadata,
    anyio,
    asynccontextmanager,
    build_health_report,
    build_mcp_runtime,
    build_safe_async_client,
    dataclass,
    datetime,
    field,
    hashlib,
    json,
    logger,
    os,
    resolve_config_dict,
    resolve_config_value,
    sse_client,
    streamable_http_client,
    validate_mcp_runtime,
)  # noqa: F401  # noqa: F401  # noqa: F401


@dataclass(slots=True)
class MCPConnectorRuntime:
    server_url: str
    client_metadata: OAuthClientMetadata | None
    storage: _InMemoryTokenStorage
    oauth_metadata: OAuthMetadata | None
    resource_metadata: ProtectedResourceMetadata | None
    declared_tools: tuple[str, ...]
    timeout: float = 30.0
    transport: str = "streamable_http"
    fallback_transport: str | None = None
    message_handler: Any | None = None
    notification_handler: Any | None = None
    anonymous: bool = False
    headers: dict[str, str] = field(default_factory=dict)
    token_expiry_time: float | None = None
    command: str | None = None
    args: tuple[str, ...] = ()
    env: dict[str, str] | None = None
    server_name: str | None = None
    tenant_id: str | None = None
    user_id: str | None = None

    @classmethod
    def from_config(
        cls,
        config: dict[str, Any],
        *,
        on_tokens_updated: Any | None = None,
        message_handler: Any | None = None,
        notification_handler: Any | None = None,
    ) -> MCPConnectorRuntime | None:
        if not MCP_SDK_AVAILABLE:
            return None

        auth_mode = str(resolve_config_value(config, "auth_mode") or "").strip().lower()
        if auth_mode != "mcp":
            return None

        bundle = resolve_config_dict(config, "credentials")
        if not bundle:
            return None

        server_url = str(bundle.get("server_url") or config.get("mcp_server_url") or "").strip()
        transport = (
            str(
                bundle.get("transport")
                or config.get("mcp_transport")
                or (
                    "stdio" if bundle.get("command") or config.get("command") else "streamable_http"
                )
            )
            .strip()
            .lower()
        )
        fallback_transport = (
            str(
                bundle.get("fallback_transport")
                or config.get("mcp_fallback_transport")
                or ("sse" if config.get("mcp_sse_fallback", transport == "streamable_http") else "")
            )
            .strip()
            .lower()
            or None
        )
        if transport not in {"streamable_http", "sse", "stdio"}:
            raise MCPRuntimeError(f"Unsupported MCP transport: {transport}")
        if fallback_transport == transport:
            fallback_transport = None
        if fallback_transport not in {None, "sse", "streamable_http"}:
            raise MCPRuntimeError(f"Unsupported MCP fallback transport: {fallback_transport}")

        command = str(bundle.get("command") or config.get("command") or "").strip() or None
        raw_args = bundle.get("args") or config.get("args") or []
        args = tuple(str(a) for a in raw_args) if isinstance(raw_args, list | tuple) else ()
        env = bundle.get("env") or config.get("env")
        if not isinstance(env, dict):
            env = None

        if transport == "stdio":
            if not command:
                command = "npx"
            server_url = "stdio://local"
            anonymous = True
            client_info = None
            tokens = None
            client_metadata = None
        else:
            server_url = str(bundle.get("server_url") or config.get("mcp_server_url") or "").strip()
            if not server_url:
                return None

            anonymous = (
                str(bundle.get("oauth_mode") or config.get("oauth_mode") or "").lower() == "none"
            )
            client_info = None
            client_info_data = bundle.get("client_info")
            tokens = cls._tokens_from_bundle(bundle)
            if anonymous:
                client_metadata = None
            elif not isinstance(client_info_data, dict):
                if tokens is not None:
                    anonymous = False
                    client_metadata = None
                else:
                    return None
            else:
                if client_info_data.get("client_id"):
                    try:
                        client_info = OAuthClientInformationFull.model_validate(client_info_data)
                    except Exception as exc:  # noqa: BLE001
                        raise MCPRuntimeError(f"Invalid MCP client info bundle: {exc}") from exc
                    if tokens is None:
                        return None
                    client_metadata = cls._client_metadata_from_client_info(client_info)
                else:
                    try:
                        metadata_payload = dict(client_info_data)
                        metadata_payload.pop("client_id", None)
                        metadata_payload.pop("client_secret", None)
                        if not metadata_payload.get("token_endpoint_auth_method"):
                            metadata_payload["token_endpoint_auth_method"] = "none"  # nosec B105
                        client_metadata = OAuthClientMetadata.model_validate(metadata_payload)
                    except Exception as exc:  # noqa: BLE001
                        raise MCPRuntimeError(f"Invalid MCP client info bundle: {exc}") from exc
                    if tokens is None:
                        return None

        oauth_metadata = cls._metadata_from_bundle(bundle.get("oauth_metadata"), OAuthMetadata)
        resource_metadata = cls._metadata_from_bundle(
            bundle.get("resource_metadata"), ProtectedResourceMetadata
        )
        declared_tools = tuple(
            str(tool).strip()
            for tool in (bundle.get("mcp_tools") or config.get("mcp_tools") or [])
            if str(tool).strip()
        )
        api_key = str(bundle.get("api_key") or "").strip()
        api_key_header = str(bundle.get("api_key_header") or "").strip()
        headers = {api_key_header: api_key} if api_key and api_key_header else {}
        custom_headers = bundle.get("headers") or config.get("headers") or {}
        if isinstance(custom_headers, dict):
            for k, v in custom_headers.items():
                if str(k).strip() and str(v).strip():
                    headers[str(k).strip()] = str(v).strip()
        if tokens is not None and getattr(tokens, "access_token", None):
            headers.setdefault(
                "Authorization",
                f"{getattr(tokens, 'token_type', 'Bearer')} {tokens.access_token}",
            )
        token_expiry_time = cls._token_expiry_time_from_bundle(bundle)

        return cls(
            server_url=server_url,
            client_metadata=client_metadata,
            storage=_InMemoryTokenStorage(
                tokens=tokens,
                client_info=client_info,
                on_tokens_updated=on_tokens_updated,
            ),
            oauth_metadata=oauth_metadata,
            resource_metadata=resource_metadata,
            declared_tools=declared_tools,
            transport=transport,
            fallback_transport=fallback_transport,
            message_handler=message_handler,
            notification_handler=notification_handler,
            anonymous=anonymous,
            headers=headers,
            token_expiry_time=token_expiry_time,
            command=command,
            args=args,
            env=env,
        )

    @staticmethod
    def _token_expiry_time_from_bundle(bundle: dict[str, Any]) -> float | None:
        """Return the persisted OAuth expiry as a Unix timestamp, if available.

        The MCP SDK only calculates expiry when it receives a token during the
        current process. Worker runtimes load an already-issued encrypted token,
        so they must restore that timestamp to refresh an expired token before
        making a remote request.
        """
        raw_expiry = bundle.get("token_expires_at")
        if raw_expiry is None:
            return None
        try:
            if isinstance(raw_expiry, datetime):
                expires_at = raw_expiry
            else:
                expires_at = datetime.fromisoformat(str(raw_expiry).replace("Z", "+00:00"))
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            return expires_at.timestamp()
        except (TypeError, ValueError):
            logger.warning("Ignoring invalid persisted MCP OAuth token expiry")
            return None

    @staticmethod
    def _client_metadata_from_client_info(
        client_info: OAuthClientInformationFull,
    ) -> OAuthClientMetadata:
        payload = client_info.model_dump(mode="json", exclude_none=True)
        for key in (
            "client_id",
            "client_secret",
            "client_id_issued_at",
            "client_secret_expires_at",
        ):
            payload.pop(key, None)
        if not payload.get("token_endpoint_auth_method"):
            payload["token_endpoint_auth_method"] = "none"  # nosec B105
        return OAuthClientMetadata.model_validate(payload)

    @staticmethod
    def _tokens_from_bundle(bundle: dict[str, Any]) -> OAuthToken | None:
        access_token = str(bundle.get("access_token") or bundle.get("token") or "").strip()
        refresh_token = str(bundle.get("refresh_token") or "").strip() or None
        if not access_token and not refresh_token:
            return None
        payload: dict[str, Any] = {
            "access_token": access_token or bundle.get("token") or "",
            "token_type": str(bundle.get("token_type") or "Bearer"),
            "refresh_token": refresh_token,
        }
        if bundle.get("expires_in") is not None:
            payload["expires_in"] = bundle.get("expires_in")
        scope = bundle.get("scope")
        if isinstance(scope, str) and scope.strip():
            payload["scope"] = scope.strip()
        elif isinstance(bundle.get("scopes"), list):
            scopes = [str(item).strip() for item in bundle["scopes"] if str(item).strip()]
            if scopes:
                payload["scope"] = " ".join(scopes)
        return OAuthToken.model_validate(payload)

    @staticmethod
    def _metadata_from_bundle(
        raw: Any,
        model: Any,
    ) -> Any | None:
        if not isinstance(raw, dict):
            return None
        try:
            return model.model_validate(raw)
        except Exception as exc:  # noqa: BLE001
            raise MCPRuntimeError(f"Invalid MCP metadata bundle: {exc}") from exc

    @staticmethod
    def _text_from_content(content: Any) -> str:
        if content is None:
            return ""
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, dict | list):
            try:
                return json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False)
            except Exception:  # noqa: BLE001
                return str(content)
        return str(content).strip()

    @staticmethod
    def _result_content_to_text(result: Any) -> str:
        parts: list[str] = []
        structured = getattr(result, "structuredContent", None)
        if structured is not None:
            text = MCPConnectorRuntime._text_from_content(structured)
            if text:
                parts.append(text)

        for item in getattr(result, "content", []) or []:
            if isinstance(item, dict):
                item_type_raw = item.get("type", "")
            else:
                item_type_raw = getattr(item, "type", "")
            item_type = str(item_type_raw or "").lower()
            if item_type == "text":
                if isinstance(item, dict):
                    text_value: Any = item.get("text")
                else:
                    text_value = getattr(item, "text", None)
                rendered = MCPConnectorRuntime._text_from_content(text_value)
                if rendered:
                    parts.append(rendered)
                continue
            if item_type == "resource":
                resource = getattr(item, "resource", None)
                if resource is None and isinstance(item, dict):
                    resource = item.get("resource")
                resource_payload = MCPConnectorRuntime._dump_json_value(resource)
                rendered = MCPConnectorRuntime._text_from_content(resource_payload)
                if rendered:
                    parts.append(rendered)
                continue

            rendered = MCPConnectorRuntime._text_from_content(item)
            if rendered:
                parts.append(rendered)

        return "\n\n".join(part for part in parts if part.strip()).strip()

    @staticmethod
    def _dump_json_value(value: Any) -> Any:
        model_dump = getattr(value, "model_dump", None)
        if callable(model_dump):
            return model_dump(mode="json", exclude_none=True)
        return value

    @staticmethod
    def _extract_records(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            for key in (
                "items",
                "results",
                "messages",
                "threads",
                "files",
                "events",
                "pages",
                "documents",
                "entries",
                "blocks",
            ):
                value = payload.get(key)
                if isinstance(value, list):
                    return [item for item in value if isinstance(item, dict)]
            return [payload]
        return []

    @staticmethod
    def _record_identifier(record: dict[str, Any]) -> str | None:
        for key in (
            "id",
            "file_id",
            "threadId",
            "thread_id",
            "message_id",
            "messageId",
            "page_id",
            "pageId",
            "channel_id",
            "channelId",
            "path",
            "url",
        ):
            value = record.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def _session_client(self) -> OAuthClientProvider | None:
        if not MCP_SDK_AVAILABLE:
            raise MCPRuntimeError("MCP SDK is not installed.")
        if self.anonymous or self.client_metadata is None:
            return None
        provider_kwargs: dict[str, Any] = {
            "server_url": self.server_url,
            "client_metadata": self.client_metadata,
            "storage": self.storage,
        }
        try:
            import inspect

            if "timeout" in inspect.signature(OAuthClientProvider.__init__).parameters:
                provider_kwargs["timeout"] = self.timeout
        except (TypeError, ValueError):
            pass
        provider = OAuthClientProvider(**provider_kwargs)
        # The SDK's token storage does not retain an absolute expiry timestamp.
        # Restore the trusted database value so a worker refreshes expired
        # OAuth credentials before its first MCP request instead of starting an
        # interactive authorization flow that has no browser callback handler.
        provider.context.token_expiry_time = self.token_expiry_time
        provider.context.oauth_metadata = self.oauth_metadata
        provider.context.protected_resource_metadata = self.resource_metadata
        return provider

    @asynccontextmanager
    async def _session_for_transport(self, transport: str) -> AsyncIterator[ClientSession]:
        if not MCP_SDK_AVAILABLE:
            raise MCPRuntimeError("MCP SDK is not installed.")

        async def _handle_message(message: Any) -> None:
            raw = getattr(getattr(message, "message", message), "root", None)
            raw = raw or getattr(message, "message", message)
            method = getattr(raw, "method", None)
            params = getattr(raw, "params", None)
            if method:
                try:
                    from app.deepspace.services.mcp.mcp_events import record_mcp_event

                    record_mcp_event(
                        server=self.server_name or self.server_url or self.command or "mcp",
                        event=str(method),
                        data=params,
                        tenant_id=self.tenant_id,
                        user_id=self.user_id,
                    )
                except Exception:  # noqa: BLE001
                    pass
            if self.notification_handler is not None and method:
                result = self.notification_handler(
                    str(method),
                    params,
                )
                if hasattr(result, "__await__"):
                    await result
            from mcp.client.session import _default_message_handler

            await _default_message_handler(message)

        if transport == "stdio":
            import shutil
            import sys

            from mcp.client.stdio import StdioServerParameters, stdio_client

            spawn_env = dict(os.environ)
            venv_bin = os.path.join(sys.prefix, "bin")
            current_path = spawn_env.get("PATH", "")
            if venv_bin not in current_path:
                spawn_env["PATH"] = f"{venv_bin}:{current_path}"

            if self.env and isinstance(self.env, dict):
                spawn_env.update({str(k): str(v) for k, v in self.env.items()})

            cmd = self.command or "npx"
            resolved_cmd = shutil.which(cmd, path=spawn_env.get("PATH")) or cmd

            server_params = StdioServerParameters(
                command=resolved_cmd,
                args=list(self.args or []),
                env=spawn_env,
            )
            async with stdio_client(server_params) as streams:
                read_stream, write_stream = streams
                async with ClientSession(
                    read_stream,
                    write_stream,
                    message_handler=self.message_handler or _handle_message,
                ) as session:
                    await session.initialize()
                    yield session
            return

        if transport == "sse":
            auth = self._session_client()

            # MCP SDK versions expose different SSE constructor contracts.
            # Current versions accept an ``httpx_client_factory`` rather than
            # the ``http_client`` object accepted by streamable HTTP. Keep the
            # SSRF-safe client while using the installed SDK's supported hook.
            def _safe_sse_client_factory(
                headers: dict[str, str] | None = None,
                timeout: Any | None = None,
                auth: Any | None = None,
            ) -> Any:
                return build_safe_async_client(
                    headers={**(self.headers or {}), **(headers or {})} or None,
                    timeout=timeout or self.timeout,
                    auth=auth,
                )

            async with sse_client(
                self.server_url,
                headers=self.headers or None,
                timeout=self.timeout,
                auth=auth,
                httpx_client_factory=_safe_sse_client_factory,
            ) as streams:
                read_stream, write_stream = streams
                async with ClientSession(
                    read_stream,
                    write_stream,
                    message_handler=self.message_handler or _handle_message,
                ) as session:
                    await session.initialize()
                    yield session
            return

        auth = self._session_client()
        async with build_safe_async_client(headers=self.headers or None, auth=auth) as http_client:
            async with streamable_http_client(self.server_url, http_client=http_client) as streams:
                read_stream, write_stream, _session_id = streams
                async with ClientSession(
                    read_stream,
                    write_stream,
                    message_handler=self.message_handler or _handle_message,
                ) as session:
                    await session.initialize()
                    yield session

    @asynccontextmanager
    async def session(self) -> AsyncIterator[ClientSession]:
        """Open the configured transport, falling back only on initialization.

        A fallback is never attempted after a session has been yielded. This
        prevents retrying a potentially side-effecting tool call over another
        transport after the primary connection was already usable.
        """
        transports = [self.transport]
        if self.fallback_transport and self.fallback_transport not in transports:
            transports.append(self.fallback_transport)
        last_error: Exception | None = None
        for transport in transports:
            yielded = False
            try:
                async with self._session_for_transport(transport) as session:
                    yielded = True
                    if transport != self.transport:
                        logger.warning(
                            "MCP transport fallback activated: %s -> %s",
                            self.transport,
                            transport,
                        )
                    yield session
                    return
            except Exception as exc:  # noqa: BLE001
                if yielded or transport == transports[-1]:
                    raise
                last_error = exc
                logger.warning(
                    "MCP transport %s failed during initialization; trying %s: %s",
                    transport,
                    transports[transports.index(transport) + 1],
                    exc,
                )
        if last_error is not None:
            raise last_error

    @staticmethod
    async def _call_paginated(method: Any, cursor: str | None) -> Any:
        """Call an MCP paginated list method across both mcp v1 (cursor=) and v2 (params=)."""
        import inspect

        try:
            params = inspect.signature(method).parameters
            supports_cursor = "cursor" in params or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
            )
        except (TypeError, ValueError):
            supports_cursor = True
        if supports_cursor:
            return await method(cursor=cursor)
        if cursor is None:
            return await method()
        from mcp.types import PaginatedRequestParams

        return await method(params=PaginatedRequestParams(cursor=cursor))

    async def list_tools(self) -> list[dict[str, Any]]:
        async with self.session() as session:
            items: list[dict[str, Any]] = []
            cursor = None
            for _ in range(100):
                result = await self._call_paginated(session.list_tools, cursor)
                items.extend(MCPConnectorRuntime._dump_json_value(tool) for tool in result.tools)
                cursor = getattr(result, "nextCursor", None)
                if not cursor:
                    break
            return items

    async def list_prompts(self) -> list[dict[str, Any]]:
        async with self.session() as session:
            if not getattr(session, "list_prompts", None):
                return []
            items: list[dict[str, Any]] = []
            cursor = None
            for _ in range(100):
                result = await self._call_paginated(session.list_prompts, cursor)
                items.extend(MCPConnectorRuntime._dump_json_value(item) for item in result.prompts)
                cursor = getattr(result, "nextCursor", None)
                if not cursor:
                    break
            return items

    async def list_resources(self) -> list[dict[str, Any]]:
        async with self.session() as session:
            if not getattr(session, "list_resources", None):
                return []
            items: list[dict[str, Any]] = []
            cursor = None
            for _ in range(100):
                result = await self._call_paginated(session.list_resources, cursor)
                items.extend(
                    MCPConnectorRuntime._dump_json_value(item) for item in result.resources
                )
                cursor = getattr(result, "nextCursor", None)
                if not cursor:
                    break
            return items

    async def list_resource_templates(self) -> list[dict[str, Any]]:
        async with self.session() as session:
            if not getattr(session, "list_resource_templates", None):
                return []
            items: list[dict[str, Any]] = []
            cursor = None
            for _ in range(100):
                result = await self._call_paginated(session.list_resource_templates, cursor)
                items.extend(
                    MCPConnectorRuntime._dump_json_value(item) for item in result.resourceTemplates
                )
                cursor = getattr(result, "nextCursor", None)
                if not cursor:
                    break
            return items

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        allow_retry: bool = False,
    ) -> Any:
        last_error: Exception | None = None
        attempts = 3 if allow_retry else 1
        for attempt in range(attempts):
            try:
                async with self.session() as session:
                    return await session.call_tool(name, arguments or {})
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt == attempts - 1:
                    break
                await anyio.sleep(0.25 * (2**attempt))
        suffix = " after reconnect attempts" if allow_retry else ""
        raise MCPRuntimeError(f"MCP tool {name} failed{suffix}: {last_error}") from last_error

    async def validate_tools(
        self, *, provider: str, expected_tools: Iterable[str]
    ) -> dict[str, Any]:
        tool_catalog = await self.list_tools()
        available = sorted(
            {
                str(tool.get("name") or "").strip()
                for tool in tool_catalog
                if str(tool.get("name") or "").strip()
            }
        )
        missing = [tool for tool in expected_tools if tool not in available]
        if missing:
            return build_health_report(
                status="degraded",
                healthy=False,
                message=f"MCP server is missing expected tools: {', '.join(missing)}.",
                error_code="missing_tools",
                metadata={
                    "provider": provider,
                    "mcp_server_url": self.server_url,
                    "available_tools": available,
                    "missing_tools": missing,
                },
            )
        return build_health_report(
            status="healthy",
            healthy=True,
            metadata={
                "provider": provider,
                "mcp_server_url": self.server_url,
                "available_tools": available,
            },
        )

    async def snapshot_from_tool_call(
        self,
        *,
        provider: str,
        tool_name: str,
        arguments: dict[str, Any],
        title: str,
        scope_label: str,
        filename: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result = await self.call_tool(tool_name, arguments, allow_retry=True)
        if bool(getattr(result, "isError", False)):
            rendered = self._result_content_to_text(result)
            raise MCPRuntimeError(rendered or f"MCP tool call failed: {tool_name}")

        rendered = self._result_content_to_text(result)
        if not rendered:
            return {
                "status": "skipped",
                "message": f"{provider} MCP tool {tool_name} returned no content.",
                "metadata": {
                    "provider": provider,
                    "tool": tool_name,
                    "scope": scope_label,
                    **(metadata or {}),
                },
            }

        markdown_content = (
            f"# {title}\n\n**Scope:** {scope_label}\n**Tool:** {tool_name}\n\n{rendered}"
        )
        content_hash = hashlib.sha256(markdown_content.encode("utf-8")).hexdigest()
        return {
            "status": "success",
            "title": title,
            "payload": markdown_content,
            "filename": filename,
            "hash": content_hash,
            "metadata": {
                "provider": provider,
                "tool": tool_name,
                "scope": scope_label,
                "mcp_server_url": self.server_url,
                **(metadata or {}),
            },
        }


class UniversalMCPConnector(ConnectorService):
    """
    Universal MCP-backed connector that routes to specialized sync helpers.
    """

    def sync(self) -> dict[str, Any]:
        config = self.connector.config or {}
        runtime = build_mcp_runtime(config)
        if not runtime:
            return {
                "status": "error",
                "message": "Failed to initialize MCP runtime.",
            }

        # Determine integration slug for routing
        from app.integrations.models.integration import Integration

        integration = self.session.get(Integration, self.connector.integration_id)
        slug = integration.slug if integration else "unknown"

        # Mapping table for MCP sync functions (resolved via façade for monkeypatching)
        facade = _mcp_facade()
        sync_map = {
            "google-drive": facade.sync_google_drive,
            "gmail": facade.sync_gmail,
            "google-calendar": facade.sync_google_calendar,
            "github": facade.sync_github,
            "slack": facade.sync_slack,
            "notion": facade.sync_notion,
        }

        sync_fn = sync_map.get(slug)
        if not sync_fn:
            return {
                "status": "error",
                "message": f"MCP sync not implemented for integration: {slug}",
            }

        try:
            return anyio.run(sync_fn, runtime, config)
        except Exception as exc:
            logger.exception("MCP sync failed for %s: %s", slug, exc)
            return {
                "status": "error",
                "message": str(exc),
            }

    def validate_config(self) -> bool:
        runtime = build_mcp_runtime(self.connector.config or {})
        return runtime is not None

    def validate_health(self) -> dict[str, Any]:
        runtime = build_mcp_runtime(self.connector.config or {})
        if not runtime:
            return build_health_report(
                status="degraded",
                healthy=False,
                message="Failed to build MCP runtime",
                error_code="mcp_runtime_init_failed",
            )

        from app.integrations.models.integration import Integration

        integration = self.session.get(Integration, self.connector.integration_id)
        slug = integration.slug if integration else "unknown"

        # Heuristic for expected tools
        tool_map = {
            "google-drive": ["search_files"],
            "gmail": ["search_threads"],
            "google-calendar": ["list_events"],
            "github": ["search"],
            "slack": ["slack_read_channel"],
            "notion": ["fetch"],
        }
        expected_tools = tool_map.get(slug, [])

        try:

            async def _validate() -> dict[str, Any]:
                return await validate_mcp_runtime(
                    runtime,
                    provider=slug,
                    expected_tools=expected_tools,
                )

            return anyio.run(_validate)
        except Exception as exc:
            return build_health_report(
                status="degraded",
                healthy=False,
                message=f"MCP health check failed: {exc}",
                error_code="mcp_health_check_failed",
            )


def _mcp_facade() -> Any:
    from app.integrations.services.mcp import mcp_runtime as _m

    return _m
