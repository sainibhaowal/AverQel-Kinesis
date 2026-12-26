# DeepSpace Memory Service (`app/deepspace/memory/memory_service`)

Decomposes the former 2,403-line `memory_service.py` into `shared.py` (including `TodoService`) plus 3 `MemoryService` mixins (`storage.py`, `retrieval.py`, `lifecycle.py`) behind `__init__.py`.
