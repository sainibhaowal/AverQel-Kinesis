# Query Services (`app/query/services`)

## Overview

`app/query/services/` implements the grounded RAG and read-only agentic retrieval runtime across **4 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

For the full Query domain architecture and numbered manual, see [`../README.md`](../README.md) and [`../../../docs/query/README.md`](../../../docs/query/README.md).

## Directory Tree

```text
app/query/services/
├── __init__.py
├── README.md
├── agent/                    # Agentic query loop, planner, RAG tools, evidence plan, events
│   ├── __init__.py
│   ├── README.md
│   ├── agent_events.py
│   ├── agentic_runtime.py
│   ├── evidence_plan.py
│   ├── query_service.py
│   ├── rag_tools.py
│   └── streaming_planner.py
├── retrieval/                # Classification, hybrid/SQLite retrieval, reranking, snippets
│   ├── __init__.py
│   ├── README.md
│   ├── query_classifier.py
│   ├── reranker_service.py
│   ├── retrieval_quality.py
│   ├── retrieval_service.py
│   ├── snippet_service.py
│   └── sqlite_retrieval.py
├── indexing/                 # Vector indexes (Qdrant Edge, sqlite-vec), dataset indexing, caches
│   ├── __init__.py
│   ├── README.md
│   ├── cache_service.py
│   ├── chunk_cache.py
│   ├── dataset_indexing.py
│   ├── edge_vector_index.py
│   └── sqlite_vector_index.py
└── synthesis/                # Answer synthesis, prompts, followups, traces, visual blocks
    ├── __init__.py
    ├── README.md
    ├── answer_service.py
    ├── followup_service.py
    ├── prompt_templates.py
    ├── synthesis_service.py
    ├── trace_service.py
    └── visual_blocks.py
```
