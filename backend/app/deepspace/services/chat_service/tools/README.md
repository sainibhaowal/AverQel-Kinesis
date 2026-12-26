# `chat_service.tools` Package

Façade package composing `_ToolsMixin` for `DeepSpaceChatService` (split from `tools.py`). All callers continue importing `_ToolsMixin` from `app.deepspace.services.chat_service.tools`.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 15 | Composes `_ToolsMixin` from the three cohesive domain mixins and `_ProductivityToolsMixin`. |
| `shared.py` | 96 | Shared imports, helper references, and module constants. |
| `context_and_policy.py` | 433 | `_ToolsContextAndPolicyMixin`: tool pipeline/context construction, schema/argument repair, screenshot handling, output spilling, and web search state. |
| `dispatch_and_mcp.py` | 695 | `_ToolsDispatchAndMcpMixin`: package tool executor, nested MCP broker calls, loop guard checks, budgets, and failure recovery normalization. |
| `execution_and_approvals.py` | 741 | `_ToolsExecutionAndApprovalsMixin`: `_run_tool_call`, web search/citation handling, parallel batch planning, hook approvals, and auto-review. |
