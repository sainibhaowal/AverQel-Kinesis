# DeepSpace Session Query (`app/deepspace/services/sessions/session_query`)

Decomposes the former 2,313-line `session_query.py` into `shared.py`, `query_service.py` (`SessionQueryService`, `ToolObservation`), and `corpus_and_export.py` (`ColdReadService`, `CorpusSearchService`, `SessionExportService`) behind `__init__.py` (owns `__all__`).
