# OpenAI-Compatible Provider (`app/providers/services/adapters/openai_compatible`)

Decomposes the former 2,507-line `OpenAICompatibleProvider` into 4 cohesive mixins behind the `__init__.py` façade:
`shared.py`, `chat_completions.py`, `responses_api.py`, `streaming_and_tools.py`, `models_and_embeddings.py`.
