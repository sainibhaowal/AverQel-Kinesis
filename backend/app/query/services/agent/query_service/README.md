# Query Service Package (`app/query/services/agent/query_service`)

## Overview

`query_service/` decomposes the former 6,935-line `query_service.py` into focused mixin modules composed inside `__init__.py`, preserving the exact `app.query.services.agent.query_service.QueryService` public import path.

## Module Map

| File | LOC | Responsibility |
| --- | ---: | --- |
| `__init__.py` | ~220 | Public façade composing `QueryService` from all mixins and re-exporting shared types. |
| `types.py` | ~197 | `DocumentWorkspaceRecord`, `QueryExecutionResult`, shared constants. |
| `streaming.py` | ~1,775 | `QueryStreamingMixin`: primary `stream_execute` flow. |
| `regeneration.py` | ~386 | `QueryRegenerationMixin`: `regenerate_message_stream`, `edit_and_regenerate_message_stream`, and message helpers. |
| `sync.py` | ~642 | `QuerySyncMixin`: synchronous `execute` path. |
| `inventory.py` | ~1,137 | `QueryInventoryMixin`: document inventory, outline grounding, metadata filters. |
| `analysis.py` | ~900 | `QueryAnalysisMixin`: comparison, collection analysis, health, persistence helpers. |
| `rag_planner.py` | ~1,158 | `QueryRagPlannerMixin`: quota, conversation resolution, planner, tool schemas, subagents. |
| `rag_tools_exec.py` | ~1,117 | `QueryRagToolExecutionMixin`: tool execution, search cache keys, parallel batching. |
| `formatting.py` | ~949 | `QueryFormattingMixin`: citations, followups, status history, dataset chunks, cache keys. |
