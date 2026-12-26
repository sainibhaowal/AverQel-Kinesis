# Ingestion Services (`app/ingestion/services`)

## Overview

`app/ingestion/services/` implements document security scanning, format extraction, OCR/vision/audio processing, conversion, table extraction, chunking, and embedding across **4 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/ingestion/services/
├── __init__.py
├── README.md
├── pipeline/                 # Orchestration, parsing, quality checks, chunking, embedding
│   ├── __init__.py
│   ├── README.md
│   ├── chunking_service.py
│   ├── embedding_service.py
│   ├── extraction_quality.py
│   ├── ingestion_service.py
│   └── parser_service.py
├── processing/               # OCR, vision, audio transcription, conversion, tables, Office writer
│   ├── __init__.py
│   ├── README.md
│   ├── audio_transcription.py
│   ├── conversion_service.py
│   ├── ocr_service.py
│   ├── office_writer.py
│   ├── table_extractor.py
│   └── vision_service.py
├── extractors/               # Format-specific extractors and MIME/extension router (existing)
└── security/                 # Archive safety and malware scanning boundary (existing)
```
