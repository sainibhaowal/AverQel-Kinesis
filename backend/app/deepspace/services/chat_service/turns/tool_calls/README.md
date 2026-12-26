# Turn Tool Calls Mixin (`app/deepspace/services/chat_service/turns/tool_calls`)

Extracts `_TurnToolCallsMixin` into `shared.py`, `subagent_polling.py` (837 LOC — subagent activity recording and background polling), and `dispatch.py` (1,888 LOC — `_handle_tool_calls` orchestration) behind `__init__.py` (preserves exact `_TurnToolCallsMixin` import path).
