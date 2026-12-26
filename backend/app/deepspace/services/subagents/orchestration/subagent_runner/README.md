# `subagent_runner` Package

Façade package for DeepSpace child subagent turn execution and provider streaming (split from `subagent_runner.py`). All public symbols remain importable from `app.deepspace.services.subagents.orchestration.subagent_runner`.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 34 | Façade re-exporting all shared helpers, streaming utilities, and runner functions. |
| `shared.py` | 550 | `SubagentOutcome`, child tool filtering, preset/depth policy helpers, history snapshots, and activity emitters. |
| `streaming.py` | 394 | Provider turn streaming, streamed tool-call accumulation, descriptor construction, message formatting, and candidate resolution. |
| `runner.py` | 911 | `run_child_turn`, `child_reported_status`, `_record_child_tool_event`, `_summarize_arguments`, and `new_child_record`. |
