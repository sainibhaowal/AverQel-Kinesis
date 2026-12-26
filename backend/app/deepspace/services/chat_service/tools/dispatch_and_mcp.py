from __future__ import annotations

from .shared import (
    APPROVED_FULL_ACCESS_CALL,
    COORDINATION_PROGRESS_READ_TOOLS,
    DEFAULT_DEEPSPACE_TOOL_TIMEOUT_SECONDS,
    FATAL_TOOL_ERROR_CATEGORIES,
    MAX_COORDINATION_READS_WITHOUT_PROGRESS_PER_TOOL,
    MCP_BROKER_TOOL,
    MIN_TOOL_CALL_SECONDS,
    RECOVERABLE_RESEARCH_TOOL_NAMES,
    RECOVERABLE_TOOL_ERROR_CATEGORIES,
    RECOVERABLE_TOOL_ERROR_CODES,
    REPEATABLE_COORDINATION_READ_TOOLS,
    Any,
    AuthContext,
    Callable,
    DeepSpaceMCPTool,
    LoopGuardLimits,
    SharedExecutionLimitError,
    _pkg_attr,
    _TurnState,
    call_signature,
    dispatch_native_tool,
    guard_result,
    hashlib,
    json,
    loop_guard_registry,
    redact_reasoning_text,
    shared_conversation_execution_slot,
    time,
    uuid,
)  # noqa: F401  # noqa: F401


class _ToolsDispatchAndMcpMixin:
    """Cohesive slice of _ToolsMixin."""

    def _package_tool_executor(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        web_provider: Any | None,
        web_candidate: Any | None,
        request: Any | None,
        web_search_options: dict[str, tuple[Any, Any]] | None = None,
        mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
        mcp_budget: dict[str, int] | None = None,
        sandbox_mode: str | None = None,
        skill_scope: Any = None,
        thinking_enabled: bool = False,
        reasoning_effort: str | None = None,
    ) -> Any:
        """Build the executor a delegated child's tool calls run through.

        Args:
            auth: The authenticated tenant and user.
            conversation_id: The conversation the call belongs to.
            web_provider: The web search provider, when one is configured.
            web_candidate: The web search selection, when one is configured.
            request: The incoming request, when the call has one.
            skill_scope: The skills the calling agent may see, carried into
                every nested tool call it dispatches.

        Returns:
            An awaitable that runs one native tool call.
        """
        active_mcp_budget = (
            mcp_budget
            if mcp_budget is not None
            else {"calls": 0, "discovery": 0, "result_chars": 0}
        )

        async def execute(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            if name == MCP_BROKER_TOOL:
                operation = str(arguments.get("operation") or "").casefold()
                is_read = operation in {"search", "schema", "result"}
                decision = None
            else:
                decision = self.tool_policy.before_tool(name, arguments)
                if not decision.allowed:
                    return {
                        "status": "denied",
                        "error": decision.reason
                        or "The nested tool is blocked by DeepSpace policy.",
                    }
                if decision.requires_approval:
                    return {
                        "status": "requires_approval",
                        "requires_approval": True,
                        "error": (
                            f"{name} needs a direct tool call so DeepSpace can show its approval "
                            "request. No nested action was run."
                        ),
                    }
                is_read = decision.mode == "read" or decision.risk_level == "read"

            try:
                async with _pkg_attr(
                    "shared_conversation_execution_slot", shared_conversation_execution_slot
                )(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    is_read=is_read,
                    max_parallel_reads=int(
                        getattr(self.settings, "deepspace_max_concurrent_tools", 8)
                    ),
                    timeout_seconds=float(
                        getattr(self.settings, "deepspace_tool_timeout_seconds", 120)
                    ),
                ):
                    if name == MCP_BROKER_TOOL:
                        return await self._execute_nested_mcp_broker_call(
                            arguments=arguments,
                            auth=auth,
                            conversation_id=conversation_id,
                            bindings=mcp_bindings or {},
                            permission_mode=sandbox_mode,
                            budget=active_mcp_budget,
                        )
                    return await self._execute_productivity_tool(
                        tool_name=name,
                        arguments=arguments,
                        auth=auth,
                        conversation_id=conversation_id,
                        web_provider=web_provider,
                        web_candidate=web_candidate,
                        web_search_options=web_search_options,
                        mcp_bindings=mcp_bindings,
                        mcp_budget=active_mcp_budget,
                        request=request,
                        skill_scope=skill_scope,
                        thinking_enabled=thinking_enabled,
                        reasoning_effort=reasoning_effort,
                    )
            except SharedExecutionLimitError as exc:
                return {
                    "status": "capacity",
                    "error": str(exc),
                    "error_code": exc.code,
                }

        return execute

    async def _execute_nested_mcp_broker_call(
        self,
        *,
        arguments: dict[str, Any],
        auth: AuthContext,
        conversation_id: uuid.UUID,
        bindings: dict[str, DeepSpaceMCPTool],
        permission_mode: str | None,
        budget: dict[str, int],
    ) -> dict[str, Any]:
        """Run a child agent's MCP broker operation inside its parent scope."""
        operation = str(arguments.get("operation") or "").strip().casefold()
        if not bindings:
            return {"status": "unavailable", "message": "No MCP tools are connected for this turn."}
        if operation in {"search", "schema", "result"}:
            if budget["result_chars"] + 256 >= self.mcp_max_result_chars_per_turn:
                return {
                    "status": "budget_exhausted",
                    "message": "The child reached its MCP result budget.",
                }
            if budget["discovery"] >= self.mcp_max_discovery_calls_per_turn:
                return {
                    "status": "budget_exhausted",
                    "message": "The child reached its MCP search and schema budget.",
                }
            budget["discovery"] += 1
            if operation == "search":
                result = self.mcp_broker.search(
                    bindings,
                    str(arguments.get("query") or ""),
                    cursor=str(arguments.get("cursor") or "") or None,
                )
            elif operation == "schema":
                result = self.mcp_broker.get_schema(bindings, str(arguments.get("tool_ref") or ""))
            else:
                stored_result = self.mcp_result_store.get(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    ref=str(arguments.get("result_ref") or ""),
                )
                if stored_result is None:
                    return {
                        "status": "error",
                        "message": "The MCP result reference is missing or expired.",
                    }
                result = stored_result
            remaining = self.mcp_max_result_chars_per_turn - budget["result_chars"]
            bounded = self.mcp_broker.bound_result(
                result, max_chars=min(self.mcp_broker.max_result_chars, remaining - 128)
            )
            budget["result_chars"] += len(
                json.dumps(bounded, ensure_ascii=False, default=str, separators=(",", ":"))
            )
            if not isinstance(bounded, dict):
                return {"status": "error", "message": "The MCP result could not be bounded safely."}
            return {str(key): value for key, value in bounded.items()}
        if operation != "call":
            return {
                "status": "error",
                "message": "Choose MCP operation search, schema, call, or result.",
            }
        if budget["result_chars"] + 256 >= self.mcp_max_result_chars_per_turn:
            return {
                "status": "budget_exhausted",
                "message": "The child reached its MCP result budget.",
            }
        if budget["calls"] >= self.mcp_max_calls_per_turn:
            return {
                "status": "budget_exhausted",
                "message": "The child reached its MCP remote-call budget.",
            }
        binding = self.mcp_broker.resolve(bindings, str(arguments.get("tool_ref") or ""))
        if binding is None:
            return {"status": "error", "message": "That MCP tool is not available in this turn."}
        decision = self.mcp_bridge.policy_for_tool(
            auth=auth,
            conversation_id=conversation_id,
            binding=binding,
            permission_mode=permission_mode,
        )
        if not decision.allowed:
            return {
                "status": "denied",
                "message": decision.reason or "MCP policy blocked this call.",
            }
        if decision.requires_approval:
            return {
                "status": "requires_approval",
                "message": (
                    "This MCP action needs direct user approval. No remote action was run; "
                    "ask the parent agent to make it as a direct tool call."
                ),
            }
        budget["calls"] += 1
        result = await self.mcp_bridge.execute(
            auth=auth,
            conversation_id=conversation_id,
            binding=binding,
            arguments=(
                {str(key): value for key, value in arguments["arguments"].items()}
                if isinstance(arguments.get("arguments"), dict)
                else {}
            ),
            approval_granted=False,
        )
        if result.get("is_error") or result.get("status") == "error":
            return {"status": "error", "message": str(result.get("message") or "MCP call failed.")}
        full_result = {
            "mcp_server": binding.server_name,
            "mcp_tool": binding.raw_name,
            **result,
        }
        remaining = self.mcp_max_result_chars_per_turn - budget["result_chars"]
        bounded = self.mcp_broker.bound_result(
            full_result,
            max_chars=min(self.mcp_broker.max_result_chars, remaining - 256),
        )
        if isinstance(bounded, dict) and bounded.get("more_available") is True:
            result_ref = self.mcp_result_store.put(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                value=full_result,
            )
            bounded = {
                **bounded,
                "result_ref": result_ref,
                "message": "Use mcp_broker operation=result with this reference for more detail.",
            }
        budget["result_chars"] += len(
            json.dumps(bounded, ensure_ascii=False, default=str, separators=(",", ":"))
        )
        return bounded if isinstance(bounded, dict) else {"result": bounded}

    async def _execute_package_tool_call(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        auth: AuthContext,
        conversation_id: uuid.UUID,
        web_provider: Any | None,
        web_candidate: Any | None,
        request: Any | None,
    ) -> dict[str, Any]:
        """Run one tool the native tool package owns.

        Args:
            tool_name: The tool to run.
            arguments: The validated arguments.
            auth: The authenticated tenant and user.
            conversation_id: The conversation the call belongs to.
            web_provider: The web search provider, when one is configured.
            web_candidate: The web search selection, when one is configured.
            request: The incoming request, when the call has one.

        Returns:
            The tool's result.

        Raises:
            ValueError: When the tool package does not own the name.
        """
        result = await self._dispatch_package_tool(
            tool_name=tool_name,
            arguments=arguments,
            auth=auth,
            conversation_id=conversation_id,
            web_provider=web_provider,
            web_candidate=web_candidate,
            request=request,
        )
        if result is None:
            raise ValueError(f"Tool '{tool_name}' is not available in DeepSpace.")
        return result

    async def _dispatch_package_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        auth: AuthContext,
        conversation_id: uuid.UUID,
        web_provider: Any | None,
        web_candidate: Any | None,
        request: Any | None,
        web_search_options: dict[str, tuple[Any, Any]] | None = None,
        mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
        mcp_budget: dict[str, int] | None = None,
        run_id: uuid.UUID | None = None,
        sandbox_mode: str | None = None,
        skill_scope: Any = None,
        progress_callback: Callable[[str], None] | None = None,
        activity_callback: Callable[[dict[str, Any]], None] | None = None,
        thinking_enabled: bool = False,
        reasoning_effort: str | None = None,
    ) -> dict[str, Any] | None:
        """Run one tool the native tool package owns.

        Args:
            tool_name: The tool the model called.
            arguments: The validated arguments.
            auth: The authenticated tenant and user.
            conversation_id: The conversation the call belongs to.
            web_provider: The web search provider, when one is configured.
            web_candidate: The web search selection, when one is configured.
            web_search_options: The providers offered as choices for this turn.
            mcp_bindings: The conversation-scoped MCP snapshot available to this call.
            request: The incoming request, when the call has one.
            skill_scope: The skills the calling agent may see.

        Returns:
            The tool's result, or None when the tool package does not own the
            name and the caller's existing chain should handle it.
        """
        from app.deepspace.services.tools import NATIVE_TOOL_HANDLERS

        if tool_name not in NATIVE_TOOL_HANDLERS:
            return None
        effective_sandbox = (
            "danger-full-access"
            if APPROVED_FULL_ACCESS_CALL.get() == call_signature(tool_name, arguments)
            else (sandbox_mode or self._conversation_sandbox_mode(conversation_id, auth))
        )
        # Defense-in-depth: while Plan Mode is active, force OS-level read-only
        # sandboxing for local shell tools even if the workspace allows writes.
        if tool_name in {"bash", "powershell"} and getattr(self, "plan_mode", None) is not None:
            try:
                if self.plan_mode.active(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                ):
                    effective_sandbox = "read-only"
            except Exception:
                pass
        context = self.build_tool_context(
            auth=auth,
            conversation_id=conversation_id,
            web_provider=web_provider,
            web_candidate=web_candidate,
            web_search_options=web_search_options,
            mcp_bindings=mcp_bindings,
            mcp_budget=mcp_budget,
            request=request,
            sandbox_mode=effective_sandbox,
            workspace_root=self._conversation_workspace_root(conversation_id, auth),
            run_id=run_id,
            skill_scope=skill_scope,
            progress_callback=progress_callback,
            activity_callback=activity_callback,
            thinking_enabled=thinking_enabled,
            reasoning_effort=reasoning_effort,
        )
        return await dispatch_native_tool(tool_name, arguments, context)

    def _loop_guard_refusal(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        conversation_id: uuid.UUID,
        record: bool = True,
    ) -> dict[str, Any] | None:
        """Ask the loop guard whether one tool call may run.

        The guard stops an agent that calls a write tool with the same
        arguments over and over, or that runs past its turn budget. Bounded
        coordination reads may repeat while the team changes. A refused call
        is reported with a typed code rather than hanging.

        Args:
            tool_name: The tool the model called.
            arguments: The tool's arguments.
            conversation_id: The conversation the call belongs to.

        Returns:
            The refusal, or None when the call may run.
        """
        settings = getattr(self, "settings", None)
        if settings is None:
            return None
        if not bool(getattr(settings, "deepspace_loop_guard_enabled", True)):
            return None
        guard = loop_guard_registry().get(
            conversation_id,
            LoopGuardLimits.from_settings(settings),
        )
        trip = guard.check(
            tool_name,
            arguments,
            enforce_repetition_limits=tool_name not in REPEATABLE_COORDINATION_READ_TOOLS,
        )
        if trip is not None:
            return guard_result(trip)
        if record:
            guard.record(
                tool_name,
                arguments,
                enforce_repetition_limits=tool_name not in REPEATABLE_COORDINATION_READ_TOOLS,
            )
        return None

    def _loop_guard_snapshot(self, conversation_id: uuid.UUID) -> dict[str, Any] | None:
        """Capture bounded guard state for checkpoints of an active run."""
        if not bool(getattr(self.settings, "deepspace_loop_guard_enabled", True)):
            return None
        return (
            loop_guard_registry()
            .get(
                conversation_id,
                LoopGuardLimits.from_settings(self.settings),
            )
            .snapshot()
        )

    def _coordination_read_no_progress(self, state: _TurnState) -> bool:
        """Record a coordination observation and detect an unchanged poll loop.

        Repetition by itself is not unsafe for team-state reads: a teammate can
        change between two identical-looking calls. The per-tool fingerprint
        therefore resets the streak when the returned observation changes, and
        only stops a turn after the same observation has been returned enough
        times without an intervening state change.

        Args:
            state: The current turn state containing the completed read result.

        Returns:
            ``True`` when the unchanged-read limit has been reached.
        """
        tool_name = str(state.tool_name or "")
        if tool_name not in COORDINATION_PROGRESS_READ_TOOLS:
            return False
        fingerprints = state.coordination_read_fingerprints
        streaks = state.coordination_read_streaks
        if not isinstance(fingerprints, dict):
            fingerprints = {}
            state.coordination_read_fingerprints = fingerprints
        if not isinstance(streaks, dict):
            streaks = {}
            state.coordination_read_streaks = streaks
        observed_payload = state.tool_payload
        if tool_name in COORDINATION_PROGRESS_READ_TOOLS and isinstance(observed_payload, dict):
            # Older child-roster providers exposed the parent conversation
            # event cursor as ``revision``. Tool-call/result events increment
            # that cursor, so including it would turn an unchanged read into
            # apparent progress and allow an endless model polling loop.
            observed_payload = {
                key: value for key, value in observed_payload.items() if key != "revision"
            }
        fingerprint = hashlib.sha256(
            json.dumps(
                observed_payload,
                ensure_ascii=False,
                sort_keys=True,
                default=str,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        if fingerprints.get(tool_name) == fingerprint:
            streak = int(streaks.get(tool_name, 0)) + 1
        else:
            streak = 1
        fingerprints[tool_name] = fingerprint
        streaks[tool_name] = streak
        try:
            configured_limit = int(
                getattr(
                    self.settings,
                    "deepspace_coordination_read_no_progress_limit",
                    MAX_COORDINATION_READS_WITHOUT_PROGRESS_PER_TOOL,
                )
            )
        except (TypeError, ValueError):
            configured_limit = MAX_COORDINATION_READS_WITHOUT_PROGRESS_PER_TOOL
        return streak >= max(1, configured_limit)

    @staticmethod
    def _image_read_unavailable(
        requested_url: str,
        detail: str,
        *,
        retrieval_status: str,
    ) -> dict[str, Any]:
        return {
            "url": requested_url,
            "content_type": None,
            "format": None,
            "width": None,
            "height": None,
            "bytes": 0,
            "retrieval_status": retrieval_status,
            "error_category": "source_unavailable",
            "message": (
                "The requested public image was not inspected. "
                f"{detail} Continue with another verified image URL; do not claim visual details."
            ),
            "citations": [
                {
                    "title": "Image unavailable",
                    "url": requested_url,
                    "snippet": "The URL was not verified as a readable image.",
                    "source": "web_fetch",
                    "retrieval_status": retrieval_status,
                }
            ],
        }

    def _tool_call_budget(self, loop_deadline: float) -> float:
        """Return the seconds one tool call may take.

        The deployment's tool budget owns the deadline, and the turn's own
        remaining time bounds it, so a call never runs past the turn and
        never runs longer than the deployment allows.  A call that declares
        a deadline of its own keeps it, because the pipeline applies that
        deadline first.

        Args:
            loop_deadline: The turn's deadline, as a monotonic time.

        Returns:
            The budget in seconds.
        """
        settings = getattr(self, "settings", None)
        configured = float(
            getattr(
                settings,
                "deepspace_tool_timeout_seconds",
                DEFAULT_DEEPSPACE_TOOL_TIMEOUT_SECONDS,
            )
        )
        remaining = loop_deadline - time.monotonic()
        return max(MIN_TOOL_CALL_SECONDS, min(configured, max(MIN_TOOL_CALL_SECONDS, remaining)))

    @staticmethod
    def _normalize_tool_error_category(category: Any, error_code: Any, error: Any) -> str:
        """Normalize a tool failure without turning infrastructure into tool feedback."""

        normalized_category = str(category or "tool").strip().casefold()
        normalized_code = str(error_code or "").strip().upper()
        message = " ".join(str(error or "").split()).casefold()
        if normalized_code == "SHARED_EXECUTION_BUSY":
            return "capacity"
        if normalized_code == "SHARED_EXECUTION_UNAVAILABLE":
            return "runtime"
        if normalized_code == "TOOL_TIMEOUT":
            return "timeout"
        if normalized_category == "policy" and "database check failed" in message:
            return "runtime"
        if normalized_category == "policy" and any(
            marker in message
            for marker in ("authorization failed", "tenant scope", "tenant isolation")
        ):
            return "authorization"
        if normalized_category in FATAL_TOOL_ERROR_CATEGORIES:
            return normalized_category
        if normalized_category in RECOVERABLE_TOOL_ERROR_CATEGORIES:
            return normalized_category
        if any(
            marker in message
            for marker in (
                "permission denied",
                "access denied",
                "operation not permitted",
                "eacces",
                "permissionerror",
            )
        ):
            return "permission_denied"
        if any(marker in message for marker in ("no such file", "file not found", "not found")):
            return "not_found"
        if any(marker in message for marker in ("timed out", "timeout", "time limit")):
            return "timeout"
        if any(
            marker in message
            for marker in ("blocked by policy", "denied by policy", "policy blocked")
        ):
            return "policy"
        if normalized_category in {"source_unavailable", "blocked", "policy", "capacity"}:
            return normalized_category
        return normalized_category or "tool"

    @classmethod
    def _tool_failure_is_recoverable(
        cls, tool_name: str, *, category: Any, error_code: Any, error: Any
    ) -> bool:
        """Return whether the model may safely receive this failed tool result."""

        normalized_category = cls._normalize_tool_error_category(category, error_code, error)
        normalized_code = str(error_code or "").strip().upper()
        if normalized_code in RECOVERABLE_TOOL_ERROR_CODES:
            return True
        if normalized_category in FATAL_TOOL_ERROR_CATEGORIES:
            return False
        if normalized_category in RECOVERABLE_TOOL_ERROR_CATEGORIES:
            return True
        # Public research readers already expose bounded source failures. Keep
        # their existing recovery behavior while treating an unknown native
        # tool exception as an internal application failure.
        return tool_name in RECOVERABLE_RESEARCH_TOOL_NAMES and normalized_category == "tool"

    @staticmethod
    def _tool_failure_recovery(category: str) -> str:
        """Give the model bounded instructions for a recoverable tool result."""

        if category == "permission_denied":
            return (
                "The operation was not completed because the operating system denied access. "
                "Do not retry the same protected path or claim success. Explain the limitation, "
                "offer an allowed location, or ask the user to run the command and paste its output."
            )
        if category == "capacity":
            return (
                "The tool could not obtain a safe execution slot. Do not repeat the same call "
                "in a loop; explain that active work must finish or answer from the evidence already available."
            )
        if category == "timeout":
            return (
                "The operation did not finish within its bounded time. Do not claim completion; "
                "give a smaller or safer alternative when one is available."
            )
        if category == "policy":
            return (
                "The requested operation was not run because the active policy denied it. "
                "Do not bypass policy or suggest privilege escalation."
            )
        if category == "not_found":
            return (
                "The requested target was not found. Do not claim it was read or changed; "
                "ask for another target or explain how the user can verify it."
            )
        return (
            "The requested operation did not complete. State that clearly and use only the "
            "evidence returned by other successful tools."
        )

    @classmethod
    def _normalize_tool_failure_result(
        cls, tool_name: str, result: dict[str, Any]
    ) -> dict[str, Any]:
        """Return a bounded, model-safe representation of a failed tool result."""

        error = " ".join(str(result.get("error") or f"{tool_name} failed safely.").split())
        error = redact_reasoning_text(error)[:1600]
        category = cls._normalize_tool_error_category(
            result.get("error_category"), result.get("error_code"), error
        )
        recoverable = cls._tool_failure_is_recoverable(
            tool_name,
            category=category,
            error_code=result.get("error_code"),
            error=error,
        )
        normalized = {
            **result,
            "success": False,
            "error": error,
            "error_category": category,
            "recoverable": recoverable,
        }
        if recoverable and not normalized.get("recovery"):
            normalized["recovery"] = cls._tool_failure_recovery(category)
        return normalized
