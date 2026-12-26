from __future__ import annotations

from .shared import (
    APPROVED_CALL,
    APPROVED_FULL_ACCESS_CALL,
    CHILD_TURN_TOOL_NAMES,
    MAX_TOOL_RETRIES,
    MCP_GET_RESULT,
    MCP_GET_TOOL_SCHEMA,
    MCP_SEARCH_TOOLS,
    NATIVE_TOOL_REGISTRY,
    TOOL_CALL,
    TOOL_RESULT,
    UTC,
    AbstractAsyncContextManager,
    Any,
    AuthContext,
    AutoReviewEngine,
    Callable,
    ChatGenerateRequest,
    DeepSpaceMCPTool,
    ExecutionBatch,
    MCPToolPolicyDecision,
    Sequence,
    ToolPolicyDecision,
    WebSearchRequest,
    WebSearchResponse,
    _pkg_attr,
    _TurnState,
    _unlocked_gate,
    asyncio,
    call_signature,
    conversation_execution_gate,
    datetime,
    is_known_read_only_command,
    logger,
    plan_execution_batches,
    summarize_tool_arguments,
    time,
    tool_requires_human_confirmation,
    uuid,
)  # noqa: F401  # noqa: F401


class _ToolsExecutionAndApprovalsMixin:
    """Cohesive slice of _ToolsMixin."""

    async def _run_tool_call(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        auth: AuthContext,
        conversation_id: uuid.UUID,
        web_provider: Any | None,
        web_candidate: Any | None,
        request: Any | None,
        loop_deadline: float,
        run_id: uuid.UUID | None,
        turn: int | None = None,
        step: int | None = None,
        read_semaphore: asyncio.Semaphore,
        write_lock: asyncio.Lock,
        mcp_binding: DeepSpaceMCPTool | None = None,
        mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
        mcp_approval_granted: bool = False,
        assistant_message_id: uuid.UUID | None = None,
        ignore_existing_tasks: bool = False,
        user_prompt: str | None = None,
        native_tool_names: set[str] | None = None,
        web_search_options: dict[str, tuple[Any, Any]] | None = None,
        mcp_budget: dict[str, int] | None = None,
        progress_callback: Callable[[str], None] | None = None,
        activity_callback: Callable[[dict[str, Any]], None] | None = None,
        thinking_enabled: bool = False,
        reasoning_effort: str | None = None,
    ) -> dict[str, Any]:
        full_access_approved = APPROVED_FULL_ACCESS_CALL.get() == call_signature(
            tool_name, arguments
        )
        effective_permission_mode = (
            "danger-full-access"
            if full_access_approved
            else self._conversation_sandbox_mode(conversation_id, auth)
        )
        decision: Any
        if tool_name in {MCP_SEARCH_TOOLS, MCP_GET_TOOL_SCHEMA, MCP_GET_RESULT, "get_tool_result"}:
            decision = MCPToolPolicyDecision(
                True,
                mode="always_allow",
                risk_level="read",
                approval_requirement="auto",
                reason="DeepSpace MCP broker metadata operation.",
            )
        else:
            decision = (
                self.mcp_bridge.policy_for_tool(
                    auth=auth,
                    conversation_id=conversation_id,
                    binding=mcp_binding,
                    permission_mode=effective_permission_mode,
                )
                if mcp_binding is not None
                else self.tool_policy.before_tool(tool_name, arguments)
            )
            if (
                not decision.allowed
                and full_access_approved
                and getattr(decision, "mode", None) == "mode_required"
            ):
                decision = ToolPolicyDecision(
                    True,
                    mode=decision.mode,
                    risk_level="high",
                    reason=decision.reason,
                )
        if not decision.allowed:
            if getattr(decision, "mode", None) == "mode_required" and not full_access_approved:
                reason_text = (
                    decision.reason or "Switch to Full access before asking DeepSpace to use it."
                )
                return self._normalize_tool_failure_result(
                    tool_name,
                    {
                        "success": False,
                        "error": reason_text,
                        "error_category": "policy",
                        "error_code": "MODE_REQUIRED",
                        "payload": {
                            "status": "mode_required",
                            "required_mode": "danger-full-access",
                            "message": reason_text,
                        },
                    },
                )
            return self._normalize_tool_failure_result(
                tool_name,
                {
                    "success": False,
                    "error": decision.reason or "Tool blocked by policy.",
                    "error_category": "policy",
                    "error_code": "TOOL_BLOCKED_BY_POLICY",
                },
            )

        # The typed log records every tool call, whatever the outcome, so a
        # projection can rebuild the timeline without reading the frames.
        self._record_session_event(
            auth=auth,
            conversation_id=conversation_id,
            run_id=run_id,
            turn=turn,
            step=step,
            event_type=TOOL_CALL,
            tool_name=tool_name,
            payload={"arguments": summarize_tool_arguments(arguments)},
        )

        gate: AbstractAsyncContextManager[Any]
        is_shared_read = (
            getattr(decision, "mode", None) == "read"
            or getattr(decision, "risk_level", None) == "read"
        )
        is_waiting_for_child = (
            tool_name == "get_agent"
            and isinstance(arguments, dict)
            and int(arguments.get("wait_timeout_seconds") or 0) > 0
        )
        if tool_name in CHILD_TURN_TOOL_NAMES or is_waiting_for_child:
            # The delegated child's turn runs in the child's own context, so
            # it does not hold the parent's write lock while it works. A
            # bounded get_agent wait also cannot hold a lease the child needs.
            gate = _unlocked_gate()
        elif is_shared_read:
            gate = read_semaphore
        else:
            gate = write_lock
        async with conversation_execution_gate(
            gate,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            is_read=is_shared_read,
            max_parallel_reads=int(getattr(self.settings, "deepspace_max_concurrent_tools", 8)),
            timeout_seconds=self._tool_call_budget(loop_deadline),
            shared=not is_waiting_for_child,
        ) as capacity_error:
            if capacity_error is not None:
                return self._normalize_tool_failure_result(
                    tool_name,
                    {
                        "success": False,
                        "error": str(capacity_error),
                        "error_category": "capacity",
                        "error_code": capacity_error.code,
                    },
                )
            for attempt in range(MAX_TOOL_RETRIES + 1):
                if time.monotonic() >= loop_deadline:
                    return self._normalize_tool_failure_result(
                        tool_name,
                        {
                            "success": False,
                            "error": "Tool execution stopped by the runtime policy timeout.",
                            "error_category": "timeout",
                            "error_code": "TOOL_TIMEOUT",
                        },
                    )
                if run_id is not None and self.runtime.is_cancel_requested(run_id=run_id):
                    return self._normalize_tool_failure_result(
                        tool_name,
                        {
                            "success": False,
                            "error": "Tool execution cancelled by the user.",
                            "error_category": "cancelled",
                            "error_code": "TOOL_CANCELLED",
                        },
                    )
                try:

                    async def body() -> Any:
                        return await self._execute_productivity_tool(
                            tool_name=tool_name,
                            arguments=arguments,
                            auth=auth,
                            conversation_id=conversation_id,
                            web_provider=web_provider,
                            web_candidate=web_candidate,
                            web_search_options=web_search_options,
                            request=request,
                            mcp_binding=mcp_binding,
                            mcp_bindings=mcp_bindings,
                            mcp_approval_granted=mcp_approval_granted,
                            assistant_message_id=assistant_message_id,
                            ignore_existing_tasks=ignore_existing_tasks,
                            user_prompt=user_prompt,
                            native_tool_names=native_tool_names,
                            mcp_budget=mcp_budget,
                            run_id=run_id,
                            turn=turn,
                            step=step,
                            progress_callback=progress_callback,
                            activity_callback=activity_callback,
                            thinking_enabled=thinking_enabled,
                            reasoning_effort=reasoning_effort,
                        )

                    outcome = await self.tool_pipeline.run(
                        tool_name=tool_name,
                        arguments=arguments,
                        body=body,
                        timeout_seconds=self._tool_call_budget(loop_deadline),
                    )
                    if not outcome.success:
                        self._record_session_event(
                            auth=auth,
                            conversation_id=conversation_id,
                            run_id=run_id,
                            turn=turn,
                            step=step,
                            event_type=TOOL_RESULT,
                            tool_name=tool_name,
                            payload={
                                "status": "failed",
                                "error": outcome.error,
                                "stages": list(outcome.stages),
                            },
                        )
                        failure = {
                            "success": False,
                            "error": outcome.error or f"{tool_name} failed safely.",
                            "error_category": outcome.error_category or "tool",
                        }
                        if outcome.error_code:
                            failure["error_code"] = outcome.error_code
                        if outcome.requires_approval:
                            # A hook asked about the call instead of
                            # refusing it.  The call did not run, and the
                            # turn hands it to the approval flow.
                            failure["requires_approval"] = True
                            failure["approval_reason"] = outcome.error
                        return self._normalize_tool_failure_result(tool_name, failure)
                    present_result = outcome.payload if tool_name == "present" else None
                    is_present_result = isinstance(present_result, dict)
                    result_event_payload: dict[str, Any] = {
                        "status": (
                            "failed"
                            if is_present_result
                            and present_result.get("status") not in {"ok", "partial"}
                            else "completed"
                        ),
                        "duration_ms": outcome.duration_ms,
                        "stages": list(outcome.stages),
                    }
                    if is_present_result:
                        result_event_payload.update(
                            {
                                "presented_paths": list(
                                    present_result.get("presented_paths") or []
                                ),
                                "result_status": present_result.get("status"),
                            }
                        )
                    self._record_session_event(
                        auth=auth,
                        conversation_id=conversation_id,
                        run_id=run_id,
                        turn=turn,
                        step=step,
                        event_type=TOOL_RESULT,
                        tool_name=tool_name,
                        payload=result_event_payload,
                    )
                    return {"success": True, "payload": outcome.payload}
                except Exception as exc:  # noqa: BLE001
                    logger.warning("DeepSpace tool failed: %s", tool_name, exc_info=True)
                    # A failed SQLAlchemy write leaves the session in a
                    # pending-rollback state. Recover before retrying or
                    # checking the task ledger so one tool failure cannot
                    # terminate the whole SSE stream.
                    rollback = getattr(self.db, "rollback", None)
                    if callable(rollback):
                        try:
                            rollback()
                        except Exception:  # noqa: BLE001
                            logger.warning("DeepSpace tool rollback failed", exc_info=True)
                    if attempt >= MAX_TOOL_RETRIES:
                        result: dict[str, Any] = {
                            "success": False,
                            "error": f"{tool_name} failed safely: {exc}",
                            "error_category": "tool",
                        }
                        if tool_name == "web_fetch":
                            result["recovery"] = (
                                "The URL could not be read safely. Continue with web_search "
                                "using the URL host/title, or ask the user for another source; "
                                "do not retry the same blocked URL repeatedly."
                            )
                        self._record_session_event(
                            auth=auth,
                            conversation_id=conversation_id,
                            run_id=run_id,
                            turn=turn,
                            step=step,
                            event_type=TOOL_RESULT,
                            tool_name=tool_name,
                            payload={"status": "failed", "error": str(result.get("error"))[:500]},
                        )
                        return self._normalize_tool_failure_result(tool_name, result)
        return self._normalize_tool_failure_result(
            tool_name,
            {"success": False, "error": f"{tool_name} failed safely.", "error_category": "tool"},
        )

    @staticmethod
    def _domain_allowed_by_config(domain: str, configured: object) -> bool:
        if not isinstance(configured, list) or not configured:
            return True
        host = domain.lower().lstrip(".")
        return any(
            isinstance(item, str)
            and (
                host == item.strip().lower().lstrip(".")
                or host.endswith(f".{item.strip().lower().lstrip('.')}")
            )
            for item in configured
        )

    async def _run_web_search(
        self,
        *,
        provider: Any,
        candidate: Any,
        arguments: dict[str, Any],
        auth: AuthContext,
        request: Any | None,
    ) -> tuple[WebSearchResponse, dict[str, Any]]:
        query = str(arguments.get("query") or "").strip()[:512]
        max_results_raw = arguments.get("max_results", 5)
        try:
            max_results = max(1, min(int(max_results_raw), 10))
        except (TypeError, ValueError):
            max_results = 5
        configured_allowed = candidate.metadata.get("allowed_domains")
        requested_domains = arguments.get("domains")
        if isinstance(requested_domains, list) and requested_domains:
            allowed_domains = [
                str(item).strip().lower()
                for item in requested_domains
                if isinstance(item, str)
                and str(item).strip()
                and self._domain_allowed_by_config(str(item), configured_allowed)
            ][:20]
        else:
            allowed_domains = configured_allowed
        metadata: dict[str, Any] = {
            **dict(candidate.metadata),
            "allowed_domains": allowed_domains,
            "time_range": arguments.get("time_range"),
            "current_date": datetime.now(UTC).date().isoformat(),
            "date_policy": "Prefer results published within the requested time range and verify publication dates.",
            "tenant_id": str(auth.tenant_id),
            "user_id": str(auth.user_id),
        }
        if request is not None:
            metadata["rate_limit_request"] = request
        search_request = WebSearchRequest(
            query=query,
            max_results=max_results,
            timeout_seconds=15,
            include_answer=False,
            include_raw_content=False,
            provider_name=candidate.provider_type,
            metadata=metadata,
        )
        response = await asyncio.to_thread(provider.search, search_request)
        citations = [
            {
                "id": index,
                "title": item.title,
                "url": item.url,
                "snippet": item.content[:800],
                "favicon": item.favicon,
                "published_date": item.published_date,
                "source": item.source,
            }
            for index, item in enumerate(response.results, start=1)
        ]
        return response, {
            "query": response.query,
            "provider": candidate.provider_type,
            "citations": citations,
            "results": citations,
        }

    @staticmethod
    def _append_citations(answer: str, citations: list[dict[str, Any]]) -> str:
        if not citations:
            return answer
        lines = ["", "### Sources"]
        for item in citations[:8]:
            title = str(item.get("title") or "Source").replace("[", "(").replace("]", ")")
            url = str(item.get("url") or "").strip()
            if url.startswith(("http://", "https://")):
                status = str(item.get("retrieval_status") or "")
                note = {
                    "read_full": " — read in full",
                    "search_snippet_only": " — search snippet only",
                    "blocked": " — blocked; not read",
                    "unavailable": " — unavailable; not read",
                }.get(status, "")
                lines.append(f"[R{item.get('id', '?')}] [{title}]({url}){note}")
        return answer.rstrip() + "\n" + "\n".join(lines) if len(lines) > 2 else answer

    @staticmethod
    def _native_research_summary(stats: dict[str, int]) -> str:
        """Describe completed native research calls without executing anything."""
        parts: list[str] = []
        for key, singular, plural in (
            ("searches", "search", "searches"),
            ("results", "result considered", "results considered"),
            ("pages", "page fetched", "pages fetched"),
            ("blocked_pages", "page blocked", "pages blocked"),
            ("images", "image inspected", "images inspected"),
        ):
            count = stats.get(key, 0)
            if count:
                label = singular if count == 1 else plural
                parts.append(f"{count} {label}")
        if not parts:
            return ""
        return f"> *Native web research · {' · '.join(parts)}*"

    @staticmethod
    def _is_independent_native_read_call(
        item: dict[str, Any],
        *,
        mcp_bindings: dict[str, DeepSpaceMCPTool],
    ) -> bool:
        """Identify native reads, including strictly allowlisted shell queries."""
        name = str(item.get("tool_name") or "")
        if (
            name == "discover_tools"
            or mcp_bindings.get(name) is not None
            or not NATIVE_TOOL_REGISTRY.contains(name)
        ):
            return False
        arguments = item.get("arguments")
        if (
            name == "get_agent"
            and isinstance(arguments, dict)
            and int(arguments.get("wait_timeout_seconds") or 0) > 0
        ):
            # Waiting is a scheduling barrier, not an independent read batch.
            return False
        spec = NATIVE_TOOL_REGISTRY.spec(name)
        if spec.mode == "read":
            return True
        if name not in {"bash", "pwsh"}:
            return False
        if not isinstance(arguments, dict):
            return False
        command = str(arguments.get("command") or "")
        return is_known_read_only_command(command) and not tool_requires_human_confirmation(
            name,
            arguments,
            permission_mode="danger-full-access",
        )

    @staticmethod
    def _is_parallel_safe_call(
        item: dict[str, Any],
        *,
        mcp_bindings: dict[str, DeepSpaceMCPTool],
    ) -> bool:
        """Identify calls eligible to join a parallel execution batch."""
        service_cls = _pkg_attr("DeepSpaceChatService", None)
        if service_cls._is_independent_native_read_call(item, mcp_bindings=mcp_bindings):
            return True
        name = str(item.get("tool_name") or "")
        arguments = item.get("arguments")
        if (
            name == "get_agent"
            and isinstance(arguments, dict)
            and int(arguments.get("wait_timeout_seconds") or 0) > 0
        ):
            return False
        if not NATIVE_TOOL_REGISTRY.contains(name):
            return False
        return NATIVE_TOOL_REGISTRY.spec(name).concurrency == "read_parallel"

    @staticmethod
    def _plan_tool_execution_batches(
        valid_calls: list[dict[str, Any]],
        *,
        mcp_bindings: dict[str, DeepSpaceMCPTool],
    ) -> list[ExecutionBatch]:
        """Keep batch policy outside the stream orchestration loop."""

        return plan_execution_batches(
            valid_calls,
            is_read=lambda item: _pkg_attr("DeepSpaceChatService", None)._is_parallel_safe_call(
                item,
                mcp_bindings=mcp_bindings,
            ),
        )

    @staticmethod
    def _is_parallel_managed_work_batch(
        calls: Sequence[dict[str, Any]],
        *,
        stage: str,
        mcp_bindings: dict[str, DeepSpaceMCPTool],
        max_calls: int,
    ) -> bool:
        """Allow only bounded, native read batches while a task is being worked.

        A persisted task's lifecycle mutations must remain one-at-a-time so the
        ledger is an accurate record of the work. The work itself can include
        independent research and workspace reads. Those calls already use the
        execution batcher's semaphore and result-order preservation, but this
        separate admission check prevents discovery, MCP, and every write from
        sharing a managed-task model turn.
        """

        if stage != "work" or len(calls) < 2 or len(calls) > max_calls:
            return False
        service_cls = _pkg_attr("DeepSpaceChatService", None)
        for call in calls:
            tool_name = service_cls._tool_name(call)
            arguments = service_cls._parse_tool_arguments(call)
            item = {
                "tool_name": tool_name,
                "arguments": arguments or {},
            }
            if not service_cls._is_independent_native_read_call(
                item,
                mcp_bindings=mcp_bindings,
            ):
                return False
        return True

    def _hook_approval_request(self, state: _TurnState) -> dict[str, Any]:
        """Build the approval request a hook's question produces.

        A hook that asks about a call does not refuse it: the call did not
        run, and the user decides whether it may.  The request carries the
        hook's own question, so the user sees why the agent is waiting.

        Args:
            state: The turn's state.

        Returns:
            The approval request, in the shape the approval flow reads.
        """
        reason = str(
            state.result.get("approval_reason")
            or state.result.get("error")
            or "A hook asked to confirm this tool call."
        )
        binding = state.mcp_bindings.get(state.tool_name)
        return {
            "approval_id": str(uuid.uuid4()),
            "call_id": state.call_id,
            "turn_index": state.round_index,
            "step_id": state.step_id,
            "tool_name": state.tool_name,
            "mcp_server": binding.server.name if binding is not None else None,
            "mcp_tool": binding.raw_name if binding is not None else None,
            "tool_input": state.item["arguments"],
            "risk_level": state.risk_level,
            "permission_level": "human",
            "message": reason,
            "decision": "pending",
            "requested_at": self._now(),
        }

    async def _run_approved_tool_call(
        self,
        *,
        state: _TurnState,
        tool_name: str,
        arguments: dict[str, Any],
        auth: AuthContext,
        conversation_id: uuid.UUID,
        web_provider: Any | None,
        web_candidate: Any | None,
        request: Any | None,
        loop_deadline: float,
        run_id: uuid.UUID | None,
        mcp_binding: DeepSpaceMCPTool | None = None,
        mcp_bindings: dict[str, DeepSpaceMCPTool] | None = None,
        assistant_message_id: uuid.UUID | None = None,
        user_prompt: str | None = None,
        native_tool_names: set[str] | None = None,
        web_search_options: dict[str, tuple[Any, Any]] | None = None,
        mcp_budget: dict[str, int] | None = None,
        progress_callback: Callable[[str], None] | None = None,
        activity_callback: Callable[[dict[str, Any]], None] | None = None,
        thinking_enabled: bool = False,
        reasoning_effort: str | None = None,
    ) -> dict[str, Any]:
        """Run a call the user approved.

        The hooks are not asked about the call again: the user has already
        answered for it, and an approval that asked again would never end.

        Args:
            state: The turn's state.
            tool_name: The tool the model called.
            arguments: The validated arguments.
            auth: The caller's identity.
            conversation_id: The conversation the call belongs to.
            web_provider: The web provider, when the turn has one.
            web_candidate: The provider candidate, when the turn has one.
            request: The request, when the turn has one.
            loop_deadline: The turn's deadline.
            run_id: The run the call belongs to.
            mcp_binding: The connected service the call belongs to.
            mcp_bindings: Every connected service the turn knows.
            assistant_message_id: The assistant message the call belongs to.
            user_prompt: The prompt the turn answers.
            native_tool_names: The native tools the turn offers.
            web_search_options: The web providers available to this turn.
            mcp_budget: The shared MCP call and result budgets for this turn.

        Returns:
            The call's result.
        """
        signature = call_signature(tool_name, arguments)
        token = APPROVED_CALL.set(signature)
        resumed_pending = getattr(state, "resumed_pending", None)
        full_access_token = (
            APPROVED_FULL_ACCESS_CALL.set(signature)
            if isinstance(resumed_pending, dict)
            and resumed_pending.get("required_mode") == "danger-full-access"
            else None
        )
        try:
            return await self._run_tool_call(
                tool_name=tool_name,
                arguments=arguments,
                auth=auth,
                conversation_id=conversation_id,
                web_provider=web_provider,
                web_candidate=web_candidate,
                request=request,
                loop_deadline=loop_deadline,
                run_id=run_id,
                turn=state.turn_number,
                step=state.round_index,
                read_semaphore=asyncio.Semaphore(1),
                write_lock=asyncio.Lock(),
                mcp_binding=mcp_binding,
                mcp_bindings=mcp_bindings,
                mcp_approval_granted=True,
                web_search_options=(
                    web_search_options
                    if web_search_options is not None
                    else state.web_search_options
                ),
                assistant_message_id=assistant_message_id,
                user_prompt=user_prompt,
                native_tool_names=native_tool_names,
                mcp_budget=mcp_budget if mcp_budget is not None else state.mcp_budget,
                progress_callback=progress_callback,
                activity_callback=activity_callback,
            )
        finally:
            if full_access_token is not None:
                APPROVED_FULL_ACCESS_CALL.reset(full_access_token)
            APPROVED_CALL.reset(token)

    async def _auto_review_tool_call(
        self,
        state: _TurnState,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> Any:
        """Ask the turn's model whether a tool may skip human approval.

        Args:
            state: The current turn, whose selected provider answers.
            tool_name: The tool awaiting approval.
            arguments: The validated arguments.

        Returns:
            A ``ReviewDecision``, or ``None`` when auto-review is disabled or
            the turn has no bound provider.
        """
        if not bool(getattr(self.settings, "deepspace_auto_review_enabled", False)):
            return None
        candidate = state.candidate
        provider = state.provider
        if provider is None or candidate is None:
            return None

        async def review(system_prompt: str, user_prompt: str) -> str:
            """Call the turn's provider once with the reviewer prompt."""
            request = ChatGenerateRequest(
                model=str(candidate.model_name),
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.0,
                max_tokens=300,
                base_url=str(candidate.base_url or ""),
                api_key=candidate.api_key,
                stream=False,
            )
            response = await asyncio.to_thread(provider.generate, request)
            if not isinstance(response.content, str):
                raise TypeError("The provider returned a non-text review response.")
            return response.content

        return await AutoReviewEngine(self.settings, reviewer=review).review(
            tool_name,
            arguments,
            {
                "conversation_id": str(state.conversation_id),
                "round": state.round_index,
                "risk_level": state.risk_level,
            },
        )
