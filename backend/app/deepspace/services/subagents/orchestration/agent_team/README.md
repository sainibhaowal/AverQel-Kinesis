# DeepSpace Agent Team Service (`app/deepspace/services/subagents/orchestration/agent_team`)

Decomposes the former 2,362-line `AgentTeamService` into 3 cohesive mixins (`members_and_messages.py`, `tasks.py`, `execution.py`) plus `shared.py` behind `__init__.py` (owns `__all__`).
