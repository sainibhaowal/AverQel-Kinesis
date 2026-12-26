# `delegation` Package

Façade package for DeepSpace subagent delegation tools (split from `delegation.py`). All public symbols and `DELEGATION_TOOLS` remain importable from `app.deepspace.services.tools.coordination.delegation`.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 233 | Façade re-exporting helpers, tool handlers, `DELEGATION_TOOLS`, and `__all__`. |
| `shared.py` | 622 | Pydantic argument models, child dispatch/event helpers, skill scope propagation, and snapshot builders. |
| `lifecycle.py` | 690 | `_start_child`, `_subagent`, `_subagent_fork`, `_interrupt_agent`, `_list_agents`, and `_get_agent`. |
| `messaging.py` | 162 | `_pending_messages`, `_store_pending_messages`, and `_send_message`. |
