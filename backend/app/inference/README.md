# Inference Package (`backend/app/inference`)

## Overview

`app/inference/` implements the standalone local inference service entry point and its request/response schemas. It is distinct from the primary FastAPI API runtime in `app/main.py` and is launched via `backend/scripts/runtime/start_inference_server.sh` when running the inference profile.

## Module Layout

```text
app/inference/
├── __init__.py
├── main.py                          # Standalone inference FastAPI application entry point
├── runtime.py                       # Model loading and inference execution runtime
└── schemas/
    ├── __init__.py
    └── inference.py                 # Inference request/response Pydantic contracts
```

## Boundaries

- Does not own relational persistence, tenant auth tables, or document ingestion.
- Heavy ML frameworks excluded from the PyInstaller desktop bundle (see `backend/averqel-backend.spec`) must not be imported unconditionally from the main API startup path.
