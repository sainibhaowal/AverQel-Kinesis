# Query Answer Service (`app/query/services/synthesis/answer_service`)

Decomposes the former 2,887-line `AnswerService` into 4 cohesive mixins behind the `__init__.py` façade:
`shared.py`, `generation.py`, `streaming.py`, `citations.py`, `formatting.py`.
