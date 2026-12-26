# Ingestion Package (`backend/app/ingestion`)

## Overview

`app/ingestion/` implements the document processing pipeline: security scanning, format detection, content extraction (including OCR, audio transcription, vision/layout, and table extraction), quality evaluation, document conversion, chunking, and embedding generation.

## Directory Layout

```text
app/ingestion/
├── __init__.py
├── models/
│   ├── __init__.py
│   └── ingestion_job.py             # Ingestion job lifecycle and dead-letter tracking entity
├── repositories/
│   ├── __init__.py
│   └── ingestion_jobs.py            # Tenant-scoped job persistence queries
├── services/
│   ├── __init__.py
│   ├── audio_transcription.py       # Audio transcription pipeline integration
│   ├── chunking_service.py          # Deterministic text chunking and metadata attachment
│   ├── conversion_service.py        # Format conversion helpers
│   ├── embedding_service.py         # Embedding generation using active provider selection
│   ├── extraction_quality.py        # Extraction quality heuristics and diagnostics
│   ├── ingestion_service.py         # Top-level pipeline orchestrator
│   ├── ocr_service.py               # OCR execution wrapper (RapidOCR/ONNX)
│   ├── office_writer.py             # Office document generation utilities
│   ├── parser_service.py            # High-level document parsing coordinator
│   ├── table_extractor.py           # Structured table extraction
│   ├── vision_service.py            # Vision-assisted document analysis
│   ├── extractors/
│   │   ├── __init__.py
│   │   ├── base.py                  # Extractor interface and result contract
│   │   ├── registry.py              # MIME/extension extractor registry
│   │   ├── router.py                # Format routing and fallback selection
│   │   ├── pdf_extractor.py
│   │   ├── docx_extractor.py
│   │   ├── pptx_extractor.py
│   │   ├── xlsx_extractor.py
│   │   ├── office_fallback.py
│   │   ├── epub_extractor.py
│   │   ├── mbox_extractor.py
│   │   ├── audio_extractor.py
│   │   ├── image_ocr_extractor.py
│   │   ├── layout_vision_extractor.py
│   │   ├── text_extractors.py
│   │   └── fallback_file_extractor.py
│   └── security/
│       ├── __init__.py
│       ├── archive_security.py      # Zip-bomb / path-traversal archive validation
│       └── malware_scan_service.py  # File scanning boundary before parsing
└── workers/
    ├── __init__.py
    └── tasks.py                     # Asynchronous ingestion worker task entry points
```

## Engineering Notes

- All untrusted uploads must pass `services/security/` validation before extraction.
- This package exposes no direct HTTP `api/` or `schemas/` layer; ingestion is triggered through `app/documents/` endpoints, connectors, and background workers.
