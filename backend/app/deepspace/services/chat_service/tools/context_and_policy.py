from __future__ import annotations

from .shared import (
    _FAKE_TOOL_MARKER_RE,
    NATIVE_TOOL_DEADLINES,
    NATIVE_TOOL_REGISTRY,
    TODO_WRITE_EVIDENCE_COMPACTION_MARKER,
    TODO_WRITE_EVIDENCE_MAX_CHARS,
    Any,
    AuthContext,
    Callable,
    DeepSpaceMCPTool,
    DeepSpaceToolPipeline,
    Path,
    PresetResolution,
    SpillRef,
    SpillStoreError,
    ToolContext,
    _cached_native_tool_schema_json,
    _request_run_id,
    json,
    logger,
    repeat_tool_reminder_registry,
    requires_connected_service_action,
    spill_result,
    uuid,
)  # noqa: F401  # noqa: F401


class _ToolsContextAndPolicyMixin:
    """Cohesive slice of _ToolsMixin."""

    @property
    def tool_pipeline(self) -> DeepSpaceToolPipeline:
        """The pipeline every tool call traverses.

        A service that was built without the constructor still gets a
        pipeline, so a partially composed runtime never loses the stages.
        The pipeline carries the deadline each tool declares, so a tool that
        declares one runs under it instead of the deployment's default.
        """
        pipeline = getattr(self, "_tool_pipeline", None)
        if pipeline is None:
            pipeline = DeepSpaceToolPipeline(
                self.tool_policy,
                settings=getattr(self, "settings", None),
                tool_timeouts=NATIVE_TOOL_DEADLINES,
            )
            pipeline.register_pre("deepspace-hooks", self._hook_participant())
            self._tool_pipeline = pipeline
        return pipeline

    def repeat_tool_reminder(self, conversation_id: uuid.UUID):
        """Get the repeat tool reminder tracker for a conversation."""
        return repeat_tool_reminder_registry().get(str(conversation_id))

    @staticmethod
    def _looks_like_fake_tool_output(text: str) -> bool:
        """Detect tool syntax printed as prose, without ever executing it."""

        lowered = text.casefold()
        if _FAKE_TOOL_MARKER_RE.search(text) or any(
            marker in lowered
            for marker in (
                "function_calls",
                "function_call>",
                "｜dsml｜invoke",
                "｜dsml｜parameter",
            )
        ):
            return True
        normalized = text.replace("```json", "").replace("```", "").strip()
        decoder = json.JSONDecoder()
        candidates: list[object] = []
        for index, character in enumerate(normalized):
            if character not in "[{":
                continue
            try:
                payload, _end = decoder.raw_decode(normalized[index:])
            except json.JSONDecodeError:
                continue
            candidates.append(payload)

        def is_tool_payload(payload: object) -> bool:
            if isinstance(payload, list):
                return any(is_tool_payload(item) for item in payload)
            if not isinstance(payload, dict):
                return False
            keys = {str(key).casefold() for key in payload}
            if "function-call" in keys:
                return True
            if "tool_name" in keys and keys.intersection(
                {"arguments", "parameters", "tool_input", "input"}
            ):
                return True
            return any(is_tool_payload(value) for value in payload.values())

        if any(is_tool_payload(payload) for payload in candidates):
            return True
        return False

    @staticmethod
    def _tool_name(call: dict[str, Any]) -> str:
        function = call.get("function")
        return str(function.get("name") or "unknown") if isinstance(function, dict) else "unknown"

    @staticmethod
    def _repair_tool_arguments_for_validation(
        tool_name: str,
        arguments: dict[str, Any],
    ) -> tuple[dict[str, Any], bool]:
        """Repair bounded, non-action metadata before strict tool validation.

        Providers often place a complete source list in ``todo_write``
        completion evidence. Evidence is descriptive audit metadata, so it is
        safe to compact that one field while keeping the typed contract strict
        for every other argument and every other tool.
        """

        if tool_name == "write" and "mode" in arguments:
            normalized = dict(arguments)
            mode = normalized.pop("mode")
            if "operation" not in normalized and mode in {
                "create",
                "replace",
                "append",
            }:
                normalized["operation"] = mode
            return normalized, True
        if tool_name != "todo_write":
            return arguments, False
        evidence = arguments.get("evidence")
        if not isinstance(evidence, str) or len(evidence) <= TODO_WRITE_EVIDENCE_MAX_CHARS:
            return arguments, False
        marker = TODO_WRITE_EVIDENCE_COMPACTION_MARKER
        available = TODO_WRITE_EVIDENCE_MAX_CHARS - len(marker)
        head_chars = min(650, available)
        tail_chars = available - head_chars
        compacted = f"{evidence[:head_chars]}{marker}{evidence[-tail_chars:]}"
        return {**arguments, "evidence": compacted}, True

    @staticmethod
    def _tool_names(tools: list[dict[str, Any]]) -> set[str]:
        return {
            str(item.get("function", {}).get("name") or "")
            for item in tools
            if isinstance(item.get("function"), dict)
        }

    @staticmethod
    def _direct_native_tool_definitions(
        tool_names: set[str], *, policy_version: str = "native-tool-policy-v1"
    ) -> list[dict[str, Any]]:
        """Return cached schemas for the current allowlist as fresh dictionaries."""
        names = sorted(
            name
            for name in tool_names
            if name != "discover_tools" and NATIVE_TOOL_REGISTRY.contains(name)
        )
        schema_key = tuple((name, NATIVE_TOOL_REGISTRY.spec(name).schema_digest) for name in names)
        return [
            json.loads(definition)
            for definition in _cached_native_tool_schema_json(schema_key, policy_version)
        ]

    def _consume_screenshot_tool_result(self, state: Any) -> dict[str, Any] | None:
        """Attach a screenshot tool image to model vision input and chat artifacts."""
        if not isinstance(state.tool_payload, dict):
            return None
        raw_b64 = state.tool_payload.get("image_base64")
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            return None
        encoded = raw_b64.strip()
        raw_fmt = str(state.tool_payload.get("format") or "png").strip().lower()
        if raw_fmt == "jpg":
            raw_fmt = "jpeg"
        if raw_fmt not in {"png", "jpeg", "webp", "gif"}:
            raw_fmt = "png"
        content_type = f"image/{raw_fmt}"

        state.pending_images.append(f"data:{content_type};base64,{encoded}")
        cleaned_payload = {
            key: value for key, value in state.tool_payload.items() if key != "image_base64"
        }

        artifact: dict[str, Any] | None = None
        if (
            getattr(self, "media_artifacts", None) is not None
            and getattr(state, "assistant_message", None) is not None
        ):
            title = (
                "Browser screenshot"
                if state.tool_name == "browser_screenshot"
                else (
                    "Desktop OS screenshot"
                    if state.tool_name == "desktop_screenshot"
                    else "Desktop screenshot"
                )
            )
            provider_type = (
                "browser_automation"
                if state.tool_name == "browser_screenshot"
                else "desktop_os" if state.tool_name == "desktop_screenshot" else "computer_use"
            )
            try:
                artifact = self.media_artifacts.persist_content_base64(
                    tenant_id=state.auth.tenant_id,
                    user_id=state.auth.user_id,
                    conversation_id=state.conversation_id,
                    message_id=state.assistant_message.id,
                    content_type=content_type,
                    data_base64=encoded,
                    provider_type=provider_type,
                    model_name=None,
                    title=title,
                    metadata={"source": state.tool_name, "turn_index": state.round_index},
                    requested_kind="image",
                )
            except Exception:  # noqa: BLE001 - keep turn alive if artifact storage fails
                logger.warning(
                    "DeepSpace screenshot artifact could not be persisted",
                    exc_info=True,
                    extra={
                        "conversation_id": str(state.conversation_id),
                        "tool_name": state.tool_name,
                    },
                )
        if isinstance(artifact, dict) and artifact.get("id"):
            state.generated_artifacts.append(artifact)
            cleaned_payload["artifact_id"] = artifact["id"]
            cleaned_payload["artifact_url"] = artifact.get("url")
            cleaned_payload["content_type"] = artifact.get("content_type") or content_type
            cleaned_payload["size_bytes"] = artifact.get("size_bytes")
        state.tool_payload = cleaned_payload
        return artifact

    def _spill_tool_result(
        self,
        *,
        auth: AuthContext,
        tool_name: str,
        payload: dict[str, Any],
        preview_budget_tokens: int = 1_024,
    ) -> tuple[dict[str, Any], SpillRef | None]:
        """Offload one tool result that is too large for the model context.

        A result the deployment cannot store is refused instead of ending the
        turn, so the model is told to narrow the call and the turn continues.

        Args:
            auth: The authenticated tenant and user.
            tool_name: The tool whose result is spilled.
            payload: The tool's result.

        Returns:
            The payload the model receives, and the reference when the result
            was spilled.
        """
        try:
            return spill_result(
                settings=self.settings,
                tenant_id=auth.tenant_id,
                tool_name=tool_name,
                payload=payload,
                threshold_chars=self._spill_threshold_chars(),
                preview_budget_tokens=max(64, min(1_024, int(preview_budget_tokens))),
            )
        except SpillStoreError as exc:
            return (
                {
                    "status": "refused",
                    "error": str(exc),
                    "message": (
                        "The result is larger than this deployment can store, so it was "
                        "neither carried in the context nor saved. Narrow the call - a "
                        "smaller range, a shorter output, or a summary - and try again."
                    ),
                },
                None,
            )

    def _spill_threshold_chars(self) -> int:
        """Return the character count above which a tool result spills.

        The preset the conversation runs may narrow the deployment's own
        threshold, so the smaller of the two applies.

        Returns:
            The threshold in characters.
        """
        resolution = getattr(self, "_preset_resolution", None)
        if isinstance(resolution, PresetResolution) and resolution.spill_threshold_chars:
            return int(resolution.spill_threshold_chars)
        return int(getattr(self.settings, "deepspace_spill_threshold_chars", 24_000))

    @staticmethod
    def _requires_connected_service_tool(
        prompt: str, mcp_bindings: dict[str, DeepSpaceMCPTool]
    ) -> bool:
        """Require a call when the user explicitly asks for an attached service.

        A short request such as "check my Gmail" used to leave tool choice on
        ``auto``. Some models then answered from their generic training rather
        than calling the Gmail tool they had been given. Keep ordinary writing
        requests conversational, but require a tool when the user names an
        attached service or explicitly asks to use MCP.

        A conversation may hold several attached services at once, and then an
        action verb alone does not say which one the user means. Only a service
        the user named is required in that case, so a request the native tools
        can serve is not blocked behind an unrelated connected service.
        """
        return requires_connected_service_action(prompt, mcp_bindings)

    def resolve_web_search_state(
        self, auth: AuthContext
    ) -> tuple[Any | None, Any | None, dict[str, tuple[Any, Any]]]:
        """Resolve configured web search providers for the main agent or a child worker."""
        web_candidate: Any | None = None
        web_provider: Any | None = None
        web_search_options: dict[str, tuple[Any, Any]] = {}
        try:
            web_selection = self.providers.resolve_web_search(
                tenant_id=auth.tenant_id,
                workspace_id=None,
                actor_user_id=auth.user_id,
            )
            for candidate in web_selection.candidates:
                provider_name = str(candidate.provider_type or "").casefold()
                if provider_name not in {"searxng", "tavily"}:
                    continue
                if provider_name in web_search_options:
                    continue
                try:
                    provider = self.registry.get_web_search_provider_from_selection(candidate)
                except Exception:  # noqa: BLE001 - expose only providers that initialized.
                    logger.warning(
                        "DeepSpace web-search provider %s could not initialize",
                        provider_name,
                        exc_info=True,
                    )
                    continue
                web_search_options[provider_name] = (provider, candidate)
            if web_search_options:
                default_name = next(iter(web_search_options))
                web_provider, web_candidate = web_search_options[default_name]
        except Exception:  # noqa: BLE001
            logger.warning(
                "DeepSpace web search is unavailable; continuing without the tool",
                exc_info=True,
            )
            web_candidate = None
            web_provider = None
            web_search_options = {}
        return web_provider, web_candidate, web_search_options

    def build_tool_context(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        web_provider: Any | None = None,
        web_candidate: Any | None = None,
        web_search_options: dict[str, tuple[Any, Any]] | None = None,
        mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
        mcp_budget: dict[str, int] | None = None,
        request: Any | None = None,
        depth: int = 0,
        parent_agent_id: uuid.UUID | None = None,
        sandbox_mode: str | None = None,
        workspace_root: Path | None = None,
        run_id: uuid.UUID | None = None,
        skill_scope: Any = None,
        progress_callback: Callable[[str], None] | None = None,
        activity_callback: Callable[[dict[str, Any]], None] | None = None,
        thinking_enabled: bool = False,
        reasoning_effort: str | None = None,
    ) -> ToolContext:
        """Build the context one native tool call runs with.

        The context carries the request's own state, so a tool never reaches
        back into the chat service for it.  The executor it holds is the
        service's own tool dispatcher, which is what makes a delegated child's
        tools behave exactly like the parent's.

        Args:
            auth: The authenticated tenant and user.
            conversation_id: The conversation the call belongs to.
            web_provider: The web search provider, when one is configured.
            web_candidate: The web search selection, when one is configured.
            request: The incoming request, when the call has one.
            depth: The delegation depth of the calling agent.
            parent_agent_id: The immediate parent child, for a delegated call.
            sandbox_mode: The sandbox mode this conversation runs in.
            workspace_root: The root of the workspace this conversation works
                in.
            skill_scope: The skills this agent may see, or None when it is
                the unrestricted main agent.

        Returns:
            The tool context.
        """
        return ToolContext(
            auth=auth,
            conversation_id=conversation_id,
            settings=self.settings,
            # A partially composed runtime still serves the tools that do not
            # need the database, the ledger, or a provider route.
            db=getattr(self, "db", None),
            task_store=getattr(self, "task_store", None),
            tool_result_store=getattr(self, "tool_result_store", None),
            provider_registry=getattr(self, "registry", None),
            provider_selection=getattr(self, "providers", None),
            native_executor=self._package_tool_executor(
                auth=auth,
                conversation_id=conversation_id,
                web_provider=web_provider,
                web_candidate=web_candidate,
                web_search_options=web_search_options,
                mcp_bindings=mcp_bindings,
                mcp_budget=mcp_budget,
                sandbox_mode=sandbox_mode,
                request=request,
                skill_scope=skill_scope,
                thinking_enabled=thinking_enabled,
                reasoning_effort=reasoning_effort,
            ),
            web_search_options=web_search_options or {},
            mcp_bindings=mcp_bindings or {},
            tool_policy=getattr(self, "tool_policy", None),
            sandbox_mode=sandbox_mode,
            workspace_root=workspace_root,
            run_id=run_id or _request_run_id(request),
            parent_agent_id=parent_agent_id,
            depth=depth,
            skill_scope=skill_scope,
            progress_callback=progress_callback,
            activity_callback=activity_callback,
            thinking_enabled=thinking_enabled,
            reasoning_effort=reasoning_effort,
        )
