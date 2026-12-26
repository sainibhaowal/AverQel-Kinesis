"""OpenAICompatibleProvider package (façade preserving exact class & import parity)."""

from __future__ import annotations

from .chat_completions import OpenAICompatibleProviderChatCompletionsMixin
from .models_and_embeddings import OpenAICompatibleProviderModelsAndEmbeddingsMixin
from .responses_api import OpenAICompatibleProviderResponsesApiMixin
from .shared import (
    _STREAM_USAGE_AUTO_PROVIDERS,
    Any,
    AsyncIterator,
    ChatGenerateRequest,
    ChatGenerateResponse,
    EmbeddingRequest,
    EmbeddingResponse,
    HealthCheckResult,
    Iterator,
    OpenAICompatibleEndpointSettings,
    ProviderCapabilityError,
    ProviderModelInfo,
    ProviderRequestError,
    Sequence,
    _UnsupportedStreamUsageOptionError,
    cast,
    extract_context_window,
    extract_max_output_tokens,
    image_data_url,
    json,
    lazy_import,
    math,
    merge_reasoning_capabilities,
    model_supports_reasoning,
    openai_compatible_settings,
    quote,
    replace,
    resolve_provider_base_url,
    resolve_verified_context_window,
    set_json_path,
    supports_required_tool_choice,
    time,
    unique_tool_definitions,
    urlsplit,
    urlunsplit,
    uses_deepseek_reasoning_protocol,
    uses_enable_thinking_controls,
    uses_gemma_think_trigger,
    uses_groq_reasoning_api,
    uses_slash_think_controls,
)  # noqa: F401  # noqa: F401
from .streaming_and_tools import OpenAICompatibleProviderStreamingAndToolsMixin


class OpenAICompatibleProvider(
    OpenAICompatibleProviderChatCompletionsMixin,
    OpenAICompatibleProviderResponsesApiMixin,
    OpenAICompatibleProviderStreamingAndToolsMixin,
    OpenAICompatibleProviderModelsAndEmbeddingsMixin,
):
    provider_name = "openai-compatible"

    supports_tool_calling = True

    _GEMMA_CHANNEL_THOUGHT = "<|channel>thought"

    _GEMMA_CHANNEL_END = "<channel|>"

    def __init__(
        self,
        *,
        supports_embeddings: bool = False,
        base_url: str | None = None,
        api_key: str | None = None,
        provider_name: str | None = None,
        provider_metadata: dict[str, object] | None = None,
    ) -> None:
        # Registry-created instances use this to retain the concrete catalog
        # provider (Groq, OpenRouter, vLLM, custom, …) while sharing the
        # OpenAI-compatible transport and stream parser.
        self.provider_name = provider_name or type(self).provider_name
        self.supports_embeddings = supports_embeddings
        self.base_url = resolve_provider_base_url(base_url)
        self.api_key = api_key
        self.provider_metadata = dict(provider_metadata or {})
        self.endpoint_settings = openai_compatible_settings(
            self.provider_metadata, provider_type=self.provider_name
        )


__all__ = [
    "Any",
    "AsyncIterator",
    "ChatGenerateRequest",
    "ChatGenerateResponse",
    "EmbeddingRequest",
    "EmbeddingResponse",
    "HealthCheckResult",
    "Iterator",
    "OpenAICompatibleEndpointSettings",
    "OpenAICompatibleProvider",
    "OpenAICompatibleProviderChatCompletionsMixin",
    "OpenAICompatibleProviderModelsAndEmbeddingsMixin",
    "OpenAICompatibleProviderResponsesApiMixin",
    "OpenAICompatibleProviderStreamingAndToolsMixin",
    "ProviderCapabilityError",
    "ProviderModelInfo",
    "ProviderRequestError",
    "Sequence",
    "_STREAM_USAGE_AUTO_PROVIDERS",
    "_UnsupportedStreamUsageOptionError",
    "cast",
    "extract_context_window",
    "extract_max_output_tokens",
    "image_data_url",
    "json",
    "lazy_import",
    "math",
    "merge_reasoning_capabilities",
    "model_supports_reasoning",
    "openai_compatible_settings",
    "quote",
    "replace",
    "resolve_provider_base_url",
    "resolve_verified_context_window",
    "set_json_path",
    "supports_required_tool_choice",
    "time",
    "unique_tool_definitions",
    "urlsplit",
    "urlunsplit",
    "uses_deepseek_reasoning_protocol",
    "uses_enable_thinking_controls",
    "uses_gemma_think_trigger",
    "uses_groq_reasoning_api",
    "uses_slash_think_controls",
]
