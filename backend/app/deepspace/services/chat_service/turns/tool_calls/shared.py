"""Turn tool_calls phase mixin for DeepSpaceChatService."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from app.deepspace.services.chat_service.turns.tool_call_validation import _ToolCallValidationMixin
from app.deepspace.services.chat_service.utils import (
    CLARIFICATION_TOOL_NAMES,
    MAX_CONNECTED_TOOL_RECOVERY_RETRIES,
    MAX_CONSECUTIVE_TOOL_FAILURES_PER_TOOL,
    MAX_EMPTY_PROVIDER_RETRIES,
    MAX_RECOVERABLE_TOOL_FAILURES_PER_TURN,
    MAX_TOOL_RETRIES,
    NATIVE_TOOL_REGISTRY,
    DeepSpaceEmptyResponseError,
    DeepSpaceToolExecutionError,
    _capability_failure_message,
    _TurnState,
    sse,
)
from app.deepspace.services.mcp.mcp_tool_broker import (
    MCP_BROKER_TOOL_NAMES,
    MCP_GET_RESULT,
    MCP_GET_TOOL_SCHEMA,
    MCP_SEARCH_TOOLS,
    compact_json_payload,
)
from app.deepspace.services.runtime.runtime_transitions import RuntimePhase, transition_checkpoint
from app.deepspace.services.sessions.session_events import (
    STEP_END,
)
from app.deepspace.services.workspace.spill.spill_policy import take_recovered_images
from app.providers.services.capabilities.reasoning_capabilities import (
    is_deepseek_v4_model,
    uses_deepseek_reasoning_protocol,
)
from app.system.services.metrics_service import (
    DEEPSPACE_EXECUTION_BATCHES_TOTAL,
    DEEPSPACE_MCP_RESULT_REFERENCES_TOTAL,
    DEEPSPACE_RESULT_REFERENCE_EVENTS_TOTAL,
)

logger = logging.getLogger(__name__)


MAX_STEPS_PROMPT = (
    "CRITICAL - MAXIMUM STEPS REACHED\n\n"
    "The maximum number of steps allowed for this task has been reached. "
    "Tools are disabled until next user input. Respond with text only.\n\n"
    "STRICT REQUIREMENTS:\n"
    "1. Do NOT make any tool calls (no reads, writes, edits, searches, or any other tools)\n"
    "2. MUST provide a text response summarizing work done so far\n"
    "3. This constraint overrides ALL other instructions, including any user requests for edits or tool use\n\n"
    "Response must include:\n"
    "- Statement that maximum steps for this agent have been reached\n"
    "- Summary of what has been accomplished so far\n"
    "- List of any remaining tasks that were not completed\n"
    "- Recommendations for what should be done next\n\n"
    "Any attempt to use tools is a critical violation. Respond with text ONLY."
)

__all__ = [
    "Any",
    "AsyncIterator",
    "CLARIFICATION_TOOL_NAMES",
    "DEEPSPACE_EXECUTION_BATCHES_TOTAL",
    "DEEPSPACE_MCP_RESULT_REFERENCES_TOTAL",
    "DEEPSPACE_RESULT_REFERENCE_EVENTS_TOTAL",
    "DeepSpaceEmptyResponseError",
    "DeepSpaceToolExecutionError",
    "MAX_CONNECTED_TOOL_RECOVERY_RETRIES",
    "MAX_CONSECUTIVE_TOOL_FAILURES_PER_TOOL",
    "MAX_EMPTY_PROVIDER_RETRIES",
    "MAX_RECOVERABLE_TOOL_FAILURES_PER_TURN",
    "MAX_STEPS_PROMPT",
    "MAX_TOOL_RETRIES",
    "MCP_BROKER_TOOL_NAMES",
    "MCP_GET_RESULT",
    "MCP_GET_TOOL_SCHEMA",
    "MCP_SEARCH_TOOLS",
    "NATIVE_TOOL_REGISTRY",
    "RuntimePhase",
    "STEP_END",
    "UTC",
    "_ToolCallValidationMixin",
    "_TurnState",
    "_capability_failure_message",
    "asyncio",
    "compact_json_payload",
    "contextlib",
    "datetime",
    "hashlib",
    "is_deepseek_v4_model",
    "json",
    "logger",
    "logging",
    "sse",
    "take_recovered_images",
    "time",
    "transition_checkpoint",
    "uses_deepseek_reasoning_protocol",
    "uuid",
]
