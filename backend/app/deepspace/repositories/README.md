# DeepSpace Repositories (`app/deepspace/repositories`)

## Overview

`app/deepspace/repositories/` provides tenant- and user-scoped persistence queries for core DeepSpace conversation entities.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `chat.py` | `DeepSpaceChatRepository` for conversations, messages, and turn persistence. |
| `context_summaries.py` | `DeepSpaceContextSummaryRepository` for compaction context summaries. |
| `request_metrics.py` | `DeepSpaceRequestMetricsRepository` for provider/turn request telemetry. |
