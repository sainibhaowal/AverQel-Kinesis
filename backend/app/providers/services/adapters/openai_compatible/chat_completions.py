from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import OpenAICompatibleProvider


from .shared import (
    Any,
    ChatGenerateRequest,
    ChatGenerateResponse,
    OpenAICompatibleEndpointSettings,
    ProviderCapabilityError,
    ProviderRequestError,
    extract_context_window,
    lazy_import,
    quote,
    resolve_provider_base_url,
    unique_tool_definitions,
    urlsplit,
    urlunsplit,
)  # noqa: F401  # noqa: F401


class OpenAICompatibleProviderChatCompletionsMixin:
    """Chat Completions mixin for _openai_compat_cls()."""

    @property
    def supports_model_listing(self) -> bool:
        return self.endpoint_settings.models_path is not None

    def bind(self, base_url: str, api_key: str | None = None) -> OpenAICompatibleProvider:
        self.base_url = resolve_provider_base_url(base_url)
        self.api_key = api_key
        return self  # type: ignore[return-value]

    @staticmethod
    def _httpx(request: ChatGenerateRequest | None = None) -> Any:
        if request is not None:
            injected = request.metadata.get("httpx_module")
            if injected is not None:
                return injected
        return lazy_import("httpx")

    @staticmethod
    def _build_headers(
        api_key: str | None,
        extra_headers: dict[str, str] | None = None,
        *,
        settings: OpenAICompatibleEndpointSettings | None = None,
    ) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if api_key:
            header_name = settings.auth_header_name if settings else "Authorization"
            auth_value = (
                f"Bearer {api_key}"
                if settings is None or settings.auth_scheme == "bearer"
                else api_key
            )
            headers[header_name] = auth_value
        if extra_headers:
            headers.update(
                {
                    str(name): str(value)
                    for name, value in extra_headers.items()
                    if str(name).strip() and str(value).strip()
                }
            )
        return headers

    def _endpoint_url(
        self,
        base_url: str | None,
        path: str | None,
        *,
        model: str | None = None,
    ) -> str:
        resolved_base = resolve_provider_base_url(base_url)
        if not resolved_base:
            raise ProviderCapabilityError("provider request requires a configured base URL")
        if not path:
            raise ProviderCapabilityError("this OpenAI-compatible endpoint is disabled in settings")
        parsed = urlsplit(resolved_base)
        base_path = parsed.path.rstrip("/")
        # Accept a commonly pasted full endpoint URL without duplicating its
        # final route when using a different operation on the same API root.
        known_suffixes = {
            "/chat/completions",
            "/responses",
            "/embeddings",
            "/models",
            *(
                candidate
                for candidate in (
                    self.endpoint_settings.chat_completions_path,
                    self.endpoint_settings.responses_path,
                    self.endpoint_settings.models_path,
                    self.endpoint_settings.embeddings_path,
                )
                if candidate
            ),
        }
        for known_suffix in sorted(known_suffixes, key=len, reverse=True):
            if base_path.endswith(known_suffix):
                base_path = base_path[: -len(known_suffix)].rstrip("/")
                break
        route = path
        if model is not None and "{model}" in route:
            route = route.replace("{model}", quote(model, safe=""))
        joined_path = f"{base_path}/{route.lstrip('/')}" if base_path else route
        return urlunsplit((parsed.scheme, parsed.netloc, joined_path, parsed.query, ""))

    @staticmethod
    def _extract_context_window(item: dict[str, Any]) -> int | None:
        candidate_keys = (
            "context_window",
            "context_length",
            "contextWindow",
            "contextLength",
            "max_context_length",
            "maxContextLength",
            "max_input_tokens",
            "maxInputTokens",
            "input_token_limit",
            "inputTokenLimit",
            "n_ctx",
            "max_model_len",
            "maxModelLen",
        )
        return extract_context_window(item, candidate_keys=candidate_keys)

    @staticmethod
    def _safe_model_metadata(item: dict[str, Any]) -> dict[str, Any]:
        """Keep useful vendor model metadata without persisting arbitrary payloads."""
        allowed = {
            "object",
            "owned_by",
            "created",
            "context_length",
            "context_window",
            "supports_image_in",
            "supports_video_in",
            "supports_reasoning",
            "reasoning_capabilities_known",
            "max_output_tokens",
            "supported_reasoning_efforts",
            "supported_efforts",
            "reasoning_effort_values",
            "effort_values",
            "reasoning_visibility",
            "supports_thinking_summary_stream",
            "supports_thinking_toggle",
            "request_controls_on",
            "request_controls_off",
            "input_modalities",
            "output_modalities",
        }
        result: dict[str, Any] = {}
        for key in allowed:
            value = item.get(key)
            if isinstance(value, bool | int | float):
                result[key] = value
            elif isinstance(value, str) and len(value) <= 256:
                result[key] = value
            elif key in {"reasoning_effort_values", "effort_values"} and isinstance(value, dict):
                safe_effort_values = {
                    str(name)[:64]: native_value.strip()
                    for name, native_value in list(value.items())[:33]
                    if isinstance(name, str)
                    and isinstance(native_value, str)
                    and len(native_value.strip()) <= 128
                }
                if safe_effort_values:
                    result[key] = safe_effort_values
            elif isinstance(value, list) and len(value) <= 32:
                safe_values = [
                    entry
                    for entry in value
                    if isinstance(entry, bool | int | float)
                    or (isinstance(entry, str) and len(entry) <= 128)
                    or (
                        isinstance(entry, dict)
                        and key == "reasoning_effort_values"
                        and len(entry) <= 16
                    )
                ]
                if safe_values:
                    result[key] = safe_values
        nested = item.get("capabilities")
        if isinstance(nested, dict):
            safe_nested: dict[str, Any] = {}
            for key, value in list(nested.items())[:32]:
                if isinstance(value, bool | int | float) or (
                    isinstance(value, str) and len(value) <= 256
                ):
                    safe_nested[str(key)[:64]] = value
                elif str(key) in {"reasoning", "reasoning_capabilities"} and isinstance(
                    value, dict
                ):
                    safe_reasoning: dict[str, Any] = {}
                    for reasoning_key, reasoning_value in list(value.items())[:16]:
                        normalized_key = str(reasoning_key)[:64]
                        if normalized_key in {
                            "supports_reasoning",
                            "reasoning_capabilities_known",
                            "supports_thinking_toggle",
                            "supports_thinking_summary_stream",
                        } and isinstance(reasoning_value, bool):
                            safe_reasoning[normalized_key] = reasoning_value
                        elif normalized_key in {
                            "supported_reasoning_efforts",
                            "supported_efforts",
                            "request_controls_on",
                            "request_controls_off",
                        } and isinstance(reasoning_value, list | tuple):
                            safe_reasoning[normalized_key] = [
                                item.strip()
                                for item in reasoning_value[:32]
                                if isinstance(item, str) and len(item.strip()) <= 128
                            ]
                        elif normalized_key in {"reasoning_effort_values", "effort_values"} and (
                            isinstance(reasoning_value, dict)
                        ):
                            safe_reasoning[normalized_key] = {
                                str(name)[:64]: native_value.strip()
                                for name, native_value in list(reasoning_value.items())[:33]
                                if isinstance(name, str)
                                and isinstance(native_value, str)
                                and len(native_value.strip()) <= 128
                            }
                        elif normalized_key == "reasoning_visibility" and reasoning_value in {
                            "hidden",
                            "provider_exposed",
                        }:
                            safe_reasoning[normalized_key] = reasoning_value
                    if safe_reasoning:
                        safe_nested[str(key)[:64]] = safe_reasoning
                elif (
                    str(key)
                    in {
                        "supported_reasoning_efforts",
                        "supported_efforts",
                        "request_controls_on",
                        "request_controls_off",
                    }
                    and isinstance(value, list)
                    and len(value) <= 32
                ):
                    safe_nested[str(key)[:64]] = [
                        item for item in value if isinstance(item, str) and len(item) <= 128
                    ]
            if safe_nested:
                result["capabilities"] = safe_nested
        return result

    @staticmethod
    def _extract_provider_error_message(
        *, payload: dict[str, Any] | None = None, text: str | None = None
    ) -> str | None:
        message: str | None = None
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                detail = error.get("message")
                if isinstance(detail, str) and detail.strip():
                    message = detail.strip()
        if not message:
            if isinstance(text, str) and text.strip():
                message = text.strip()
        return message

    @staticmethod
    def _unwrap_success_envelope(payload: Any, *, operation: str) -> Any:
        """Unwrap gateways that return successful results inside ``data``."""
        if not isinstance(payload, dict) or "success" not in payload:
            return payload
        if payload.get("success") is not True:
            raise RuntimeError(f"{operation} endpoint reported an unsuccessful response")
        if "data" not in payload:
            raise RuntimeError(f"{operation} endpoint returned a success envelope without data")
        return payload["data"]

    def _raise_provider_error(
        self,
        response: Any,
        *,
        payload: dict[str, Any] | None = None,
        text: str | None = None,
    ) -> None:
        if payload is None and text is None:
            try:
                payload = response.json()
            except Exception:  # noqa: BLE001
                payload = None
            try:
                response_text = getattr(response, "text", None)
            except Exception:  # noqa: BLE001
                response_text = None
            if isinstance(response_text, str):
                text = response_text
        raise ProviderRequestError(
            provider_name=self.provider_name,
            status_code=int(response.status_code),
            message=self._extract_provider_error_message(payload=payload, text=text),
        )

    def generate(self, request: ChatGenerateRequest) -> ChatGenerateResponse:
        if self.endpoint_settings.api_mode == "responses":
            return self._generate_responses(request)
        httpx_module = self._httpx(request)
        base_url = resolve_provider_base_url(
            request.base_url,
            provider_type=str(request.metadata.get("provider_type") or ""),
        )
        if not base_url:
            raise ProviderCapabilityError("provider request requires a configured base URL")
        messages = self._prepare_messages(request)
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
        }
        self._apply_common_generation_limits(payload, request)
        tools = unique_tool_definitions(request.tools)
        if tools:
            payload["tools"] = tools
        effective_tool_choice = self._effective_tool_choice(request)
        if effective_tool_choice:
            payload["tool_choice"] = effective_tool_choice

        self._apply_reasoning_request_settings(payload, request)
        response = httpx_module.post(
            self._endpoint_url(
                base_url, self.endpoint_settings.chat_completions_path, model=request.model
            ),
            headers=self._build_headers(
                request.api_key,
                request.metadata.get("extra_headers"),
                settings=self.endpoint_settings,
            ),
            json=payload,
            timeout=float(request.metadata.get("timeout_seconds", 8.0)),
        )
        if response.status_code >= 400:
            self._raise_provider_error(response)
        payload_obj = self._unwrap_success_envelope(response.json(), operation="Chat Completions")
        if not isinstance(payload_obj, dict):
            raise RuntimeError("Chat Completions endpoint returned an invalid response object")
        if isinstance(payload_obj.get("error"), dict):
            self._raise_provider_error(response, payload=payload_obj)
        choices = payload_obj.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RuntimeError("provider response missing choices")
        choice = choices[0]
        if not isinstance(choice, dict):
            raise RuntimeError("provider response contains an invalid choice")
        message = choice.get("message", {})
        if not isinstance(message, dict):
            raise RuntimeError("provider response contains an invalid message")
        content = message.get("content", "")
        # Capture reasoning whenever the provider returns it. The request flag
        # controls provider-side generation settings, not response visibility.
        thinking_content = (
            self._extract_reasoning_text(message) if self._response_reasoning_is_visible() else None
        )
        content_text, content_thinking = self._split_text_and_reasoning(content)
        if content_text is not None:
            content = content_text
        elif isinstance(content, list) and content_thinking:
            content = ""
        if not thinking_content and self._response_reasoning_is_visible():
            thinking_content = content_thinking
        if content is None and isinstance(message.get("tool_calls"), list):
            content = ""
        if not isinstance(content, str):
            raise RuntimeError("provider response missing message content")
        if not thinking_content:
            extracted_thinking, extracted_content = self._extract_tagged_reasoning_content(
                content,
                enabled=(
                    self._reasoning_observation_enabled(request)
                    and self._response_reasoning_is_visible()
                ),
                model=request.model,
            )
            if extracted_content is not None:
                content = extracted_content
            if extracted_thinking:
                thinking_content = extracted_thinking
        usage = payload_obj.get("usage", {})
        tool_calls = message.get("tool_calls")

        return ChatGenerateResponse(
            content=content,
            thinking_content=thinking_content,
            tool_calls=tool_calls if isinstance(tool_calls, list) else None,
            usage=usage if isinstance(usage, dict) else {},
        )

    def _apply_common_generation_limits(
        self, payload: dict[str, Any], request: ChatGenerateRequest
    ) -> None:
        if self.endpoint_settings.send_temperature:
            payload["temperature"] = request.temperature
        max_tokens_parameter = self.endpoint_settings.max_tokens_parameter or (
            "max_output_tokens" if self.endpoint_settings.api_mode == "responses" else "max_tokens"
        )
        if self.endpoint_settings.send_max_tokens and request.max_tokens is not None:
            payload[max_tokens_parameter] = request.max_tokens

    def _generate_responses(self, request: ChatGenerateRequest) -> ChatGenerateResponse:
        httpx_module = self._httpx(request)
        base_url = resolve_provider_base_url(
            request.base_url,
            provider_type=str(request.metadata.get("provider_type") or ""),
        )
        payload = self._build_responses_payload(request, stream=False)
        response = httpx_module.post(
            self._endpoint_url(
                base_url, self.endpoint_settings.responses_path, model=request.model
            ),
            headers=self._build_headers(
                request.api_key,
                request.metadata.get("extra_headers"),
                settings=self.endpoint_settings,
            ),
            json=payload,
            timeout=float(request.metadata.get("timeout_seconds", 8.0)),
        )
        if response.status_code >= 400:
            self._raise_provider_error(response)
        response_payload = self._unwrap_success_envelope(response.json(), operation="Responses")
        if not isinstance(response_payload, dict):
            raise RuntimeError("Responses endpoint returned an invalid response object")
        return self._parse_responses_result(response_payload)

    def _build_responses_payload(
        self, request: ChatGenerateRequest, *, stream: bool
    ) -> dict[str, Any]:
        base_url = resolve_provider_base_url(
            request.base_url,
            provider_type=str(request.metadata.get("provider_type") or self.provider_name),
        )
        if not base_url:
            raise ProviderCapabilityError("provider request requires a configured base URL")
        payload: dict[str, Any] = {
            "model": request.model,
            "input": self._chat_messages_to_responses_input(self._prepare_messages(request)),
        }
        if self.provider_name == "meta":
            # Use the stateless Responses mode. AverQel sends the conversation
            # history explicitly and does not need a vendor-stored response ID.
            payload["store"] = False
        if stream:
            payload["stream"] = True
        self._apply_common_generation_limits(payload, request)
        tools = unique_tool_definitions(request.tools)
        if tools:
            payload["tools"] = self._chat_tools_to_responses_tools(tools)
        effective_tool_choice = self._effective_tool_choice(request)
        if effective_tool_choice:
            payload["tool_choice"] = self._chat_tool_choice_to_responses(effective_tool_choice)
        self._apply_reasoning_request_settings(payload, request)
        return payload

    @classmethod
    def _chat_messages_to_responses_input(
        cls, messages: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for message in messages:
            role = message.get("role")
            content = message.get("content", "")
            if role == "tool":
                tool_call_id = message.get("tool_call_id")
                if isinstance(tool_call_id, str) and tool_call_id:
                    items.append(
                        {
                            "type": "function_call_output",
                            "call_id": tool_call_id,
                            "output": cls._responses_text(content),
                        }
                    )
                continue
            if role not in {"system", "developer", "user", "assistant"}:
                continue
            tool_calls = message.get("tool_calls")
            if role == "assistant" and isinstance(tool_calls, list):
                if cls._responses_text(content).strip():
                    items.append(
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": cls._responses_content(content, role="assistant"),
                        }
                    )
                for call in tool_calls:
                    if not isinstance(call, dict):
                        continue
                    function = call.get("function")
                    if not isinstance(function, dict):
                        continue
                    call_id = call.get("id")
                    name = function.get("name")
                    if not isinstance(call_id, str) or not isinstance(name, str):
                        continue
                    items.append(
                        {
                            "type": "function_call",
                            "call_id": call_id,
                            "name": name,
                            "arguments": str(function.get("arguments") or "{}"),
                        }
                    )
                continue
            items.append(
                {
                    "type": "message",
                    "role": role,
                    "content": cls._responses_content(content, role=role),
                }
            )
        return items

    @staticmethod
    def _responses_text(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                str(item.get("text") or "")
                for item in content
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            )
        return ""

    @classmethod
    def _responses_content(cls, content: Any, *, role: str) -> str | list[dict[str, Any]]:
        if isinstance(content, str):
            return content
        if not isinstance(content, list):
            return ""
        converted: list[dict[str, Any]] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            kind = item.get("type")
            if kind in {"text", "input_text", "output_text"} and isinstance(item.get("text"), str):
                converted.append(
                    {
                        "type": "output_text" if role == "assistant" else "input_text",
                        "text": item["text"],
                    }
                )
            elif kind in {"image_url", "input_image"}:
                image_url = item.get("image_url")
                if isinstance(image_url, dict):
                    image_url = image_url.get("url")
                if isinstance(image_url, str) and image_url:
                    converted.append({"type": "input_image", "image_url": image_url})
        return converted

    @staticmethod
    def _chat_tools_to_responses_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        converted: list[dict[str, Any]] = []
        for tool in tools:
            if tool.get("type") != "function":
                converted.append(tool)
                continue
            function = tool.get("function")
            if not isinstance(function, dict) or not isinstance(function.get("name"), str):
                continue
            converted_tool = {
                "type": "function",
                "name": function["name"],
                "parameters": function.get("parameters", {"type": "object"}),
            }
            for key in ("description", "strict"):
                if key in function:
                    converted_tool[key] = function[key]
            converted.append(converted_tool)
        return converted

    @staticmethod
    def _chat_tool_choice_to_responses(
        choice: str | dict[str, Any],
    ) -> str | dict[str, Any]:
        if isinstance(choice, str):
            return choice
        if choice.get("type") == "function":
            function = choice.get("function")
            if isinstance(function, dict) and isinstance(function.get("name"), str):
                return {"type": "function", "name": function["name"]}
        return choice

    def _parse_responses_result(self, payload: dict[str, Any]) -> ChatGenerateResponse:
        if isinstance(payload.get("error"), dict):
            error = payload["error"]
            message = error.get("message")
            raise ProviderRequestError(
                provider_name=self.provider_name,
                status_code=400,
                message=message if isinstance(message, str) else None,
            )
        if payload.get("status") == "failed":
            error = payload.get("error")
            message = error.get("message") if isinstance(error, dict) else None
            raise ProviderRequestError(
                provider_name=self.provider_name,
                status_code=400,
                message=(
                    message
                    if isinstance(message, str)
                    else "Responses endpoint reported a failure."
                ),
            )
        output = payload.get("output")
        content_parts: list[str] = []
        thinking_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        if isinstance(output, list):
            for item in output:
                if not isinstance(item, dict):
                    continue
                item_type = item.get("type")
                if item_type == "message":
                    content = item.get("content")
                    if isinstance(content, str):
                        content_parts.append(content)
                    elif isinstance(content, list):
                        for part in content:
                            if not isinstance(part, dict):
                                continue
                            text = part.get("text")
                            if isinstance(text, str) and part.get("type") in {
                                "output_text",
                                "text",
                            }:
                                content_parts.append(text)
                            elif isinstance(text, str) and part.get("type") == "refusal":
                                content_parts.append(text)
                elif item_type == "function_call":
                    call_id = item.get("call_id") or item.get("id")
                    name = item.get("name")
                    if isinstance(call_id, str) and isinstance(name, str):
                        tool_calls.append(
                            {
                                "id": call_id,
                                "type": "function",
                                "function": {
                                    "name": name,
                                    "arguments": str(item.get("arguments") or "{}"),
                                },
                            }
                        )
                elif (
                    item_type == "reasoning"
                    and self._response_reasoning_is_visible()
                    and self.endpoint_settings.reasoning.expose_response_reasoning
                ):
                    summary = item.get("summary")
                    if isinstance(summary, list):
                        thinking_parts.extend(
                            part["text"]
                            for part in summary
                            if isinstance(part, dict) and isinstance(part.get("text"), str)
                        )
        if not content_parts and isinstance(payload.get("output_text"), str):
            content_parts.append(payload["output_text"])
        return ChatGenerateResponse(
            content="".join(content_parts),
            thinking_content="".join(thinking_parts) or None,
            tool_calls=tool_calls or None,
            usage=self._normalize_responses_usage(payload.get("usage")),
        )


def _openai_compat_cls() -> Any:
    from app.providers.services.adapters.openai_compatible import OpenAICompatibleProvider

    return OpenAICompatibleProvider
