"""Tools mixin for DeepSpaceChatService."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.auth.dependencies import AuthContext
from app.core.config import DEFAULT_DEEPSPACE_TOOL_TIMEOUT_SECONDS
from app.deepspace.services.chat_service.productivity_tools import _ProductivityToolsMixin
from app.deepspace.services.chat_service.utils import (
    _FAKE_TOOL_MARKER_RE,
    FATAL_TOOL_ERROR_CATEGORIES,
    MAX_COORDINATION_READS_WITHOUT_PROGRESS_PER_TOOL,
    MAX_TOOL_RETRIES,
    MIN_TOOL_CALL_SECONDS,
    NATIVE_TOOL_REGISTRY,
    RECOVERABLE_RESEARCH_TOOL_NAMES,
    RECOVERABLE_TOOL_ERROR_CATEGORIES,
    RECOVERABLE_TOOL_ERROR_CODES,
    TODO_WRITE_EVIDENCE_COMPACTION_MARKER,
    TODO_WRITE_EVIDENCE_MAX_CHARS,
    _cached_native_tool_schema_json,
    _pkg_attr,
    _request_run_id,
    _TurnState,
    _unlocked_gate,
    summarize_tool_arguments,
)
from app.deepspace.services.context.execution.conversation_execution_limiter import (
    SharedExecutionLimitError,
    conversation_execution_gate,
    shared_conversation_execution_slot,
)
from app.deepspace.services.context.execution.execution_batches import (
    ExecutionBatch,
    plan_execution_batches,
)
from app.deepspace.services.context.guards.loop_guard import (
    COORDINATION_PROGRESS_READ_TOOLS,
    REPEATABLE_COORDINATION_READ_TOOLS,
    LoopGuardLimits,
    guard_result,
    loop_guard_registry,
)
from app.deepspace.services.context.guards.reasoning_privacy import (
    redact_reasoning_text,
)
from app.deepspace.services.context.guards.repeat_tool_reminder import repeat_tool_reminder_registry
from app.deepspace.services.integrations.bridges.host_access import (
    is_known_read_only_command,
    tool_requires_human_confirmation,
)
from app.deepspace.services.mcp.mcp_bridge import DeepSpaceMCPTool
from app.deepspace.services.mcp.mcp_tool_broker import (
    MCP_BROKER_TOOL,
    MCP_GET_RESULT,
    MCP_GET_TOOL_SCHEMA,
    MCP_SEARCH_TOOLS,
)
from app.deepspace.services.permissions.hook_gate import (
    APPROVED_CALL,
    APPROVED_FULL_ACCESS_CALL,
    call_signature,
)
from app.deepspace.services.permissions.permission_presets import AutoReviewEngine
from app.deepspace.services.permissions.tool_pipeline import DeepSpaceToolPipeline
from app.deepspace.services.permissions.tool_requirements import (
    requires_connected_service_action,
)
from app.deepspace.services.plugins.presets import (
    PresetResolution,
)
from app.deepspace.services.runtime.runtime_policy import ToolPolicyDecision
from app.deepspace.services.sessions.session_events import (
    TOOL_CALL,
    TOOL_RESULT,
)
from app.deepspace.services.subagents.orchestration.subagent_runner import CHILD_TURN_TOOL_NAMES
from app.deepspace.services.tools import (
    NATIVE_TOOL_DEADLINES,
    ToolContext,
    dispatch_native_tool,
)
from app.deepspace.services.workspace.spill.spill_store import (
    SpillRef,
    SpillStoreError,
    spill_result,
)
from app.integrations.services.mcp.mcp_runtime import MCPToolPolicyDecision
from app.providers.services import ChatGenerateRequest
from app.providers.services.core.types import WebSearchRequest, WebSearchResponse

logger = logging.getLogger(__name__)

__all__ = [
    "APPROVED_CALL",
    "APPROVED_FULL_ACCESS_CALL",
    "AbstractAsyncContextManager",
    "Any",
    "AuthContext",
    "AutoReviewEngine",
    "CHILD_TURN_TOOL_NAMES",
    "COORDINATION_PROGRESS_READ_TOOLS",
    "Callable",
    "ChatGenerateRequest",
    "DEFAULT_DEEPSPACE_TOOL_TIMEOUT_SECONDS",
    "DeepSpaceMCPTool",
    "DeepSpaceToolPipeline",
    "ExecutionBatch",
    "FATAL_TOOL_ERROR_CATEGORIES",
    "LoopGuardLimits",
    "MAX_COORDINATION_READS_WITHOUT_PROGRESS_PER_TOOL",
    "MAX_TOOL_RETRIES",
    "MCPToolPolicyDecision",
    "MCP_BROKER_TOOL",
    "MCP_GET_RESULT",
    "MCP_GET_TOOL_SCHEMA",
    "MCP_SEARCH_TOOLS",
    "MIN_TOOL_CALL_SECONDS",
    "NATIVE_TOOL_DEADLINES",
    "NATIVE_TOOL_REGISTRY",
    "Path",
    "PresetResolution",
    "RECOVERABLE_RESEARCH_TOOL_NAMES",
    "RECOVERABLE_TOOL_ERROR_CATEGORIES",
    "RECOVERABLE_TOOL_ERROR_CODES",
    "REPEATABLE_COORDINATION_READ_TOOLS",
    "Sequence",
    "SharedExecutionLimitError",
    "SpillRef",
    "SpillStoreError",
    "TODO_WRITE_EVIDENCE_COMPACTION_MARKER",
    "TODO_WRITE_EVIDENCE_MAX_CHARS",
    "TOOL_CALL",
    "TOOL_RESULT",
    "ToolContext",
    "ToolPolicyDecision",
    "UTC",
    "WebSearchRequest",
    "WebSearchResponse",
    "_FAKE_TOOL_MARKER_RE",
    "_ProductivityToolsMixin",
    "_TurnState",
    "_cached_native_tool_schema_json",
    "_pkg_attr",
    "_request_run_id",
    "_unlocked_gate",
    "asyncio",
    "call_signature",
    "conversation_execution_gate",
    "datetime",
    "dispatch_native_tool",
    "guard_result",
    "hashlib",
    "is_known_read_only_command",
    "json",
    "logger",
    "logging",
    "loop_guard_registry",
    "plan_execution_batches",
    "redact_reasoning_text",
    "repeat_tool_reminder_registry",
    "requires_connected_service_action",
    "shared_conversation_execution_slot",
    "spill_result",
    "summarize_tool_arguments",
    "time",
    "tool_requires_human_confirmation",
    "uuid",
]
