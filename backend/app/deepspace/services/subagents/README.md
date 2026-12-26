# DeepSpace Subagents & Teams (`services/subagents`)

## Overview

`app/deepspace/services/subagents/` organizes durable subagent execution, teams, lifecycle management, and external subagent provider backends (15 modules, 8,371 LOC total) into **2 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/deepspace/services/subagents/
├── __init__.py
├── README.md
├── orchestration/            # Lifecycle, runner, teams, dispatch, cold resume, registry (9 modules)
│   ├── __init__.py
│   ├── README.md
│   ├── agent_team.py
│   ├── durable_subagent_manager.py
│   ├── local_subagent_dispatch.py
│   ├── subagent_cold_resume.py
│   ├── subagent_descriptor.py
│   ├── subagent_lifecycle.py
│   ├── subagent_providers.py
│   ├── subagent_runner.py
│   └── subagent_tools.py
└── providers/                # External & in-process subagent backend adapters (6 modules)
    ├── __init__.py
    ├── README.md
    ├── subagent_acp_backend.py
    ├── subagent_provider_claude_code.py
    ├── subagent_provider_codex.py
    ├── subagent_provider_dsh_sdk.py
    ├── subagent_provider_in_process.py
    └── subagent_provider_kinesis_sdk.py
```
