from __future__ import annotations

from .shared import (
    _STREAM_USAGE_AUTO_PROVIDERS,
    Any,
    AsyncIterator,
    ChatGenerateRequest,
    Iterator,
    ProviderCapabilityError,
    ProviderRequestError,
    _UnsupportedStreamUsageOptionError,
    json,
    resolve_provider_base_url,
    unique_tool_definitions,
    uses_deepseek_reasoning_protocol,
)  # noqa: F401  # noqa: F401


class OpenAICompatibleProviderResponsesApiMixin:
    """Responses Api mixin for _openai_compat_cls()."""

    @staticmethod
    def _normalize_responses_usage(usage: Any) -> dict[str, int]:
        if not isinstance(usage, dict):
            return {}
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        normalized: dict[str, int] = {}
        if isinstance(input_tokens, int):
            normalized["prompt_tokens"] = input_tokens
        if isinstance(output_tokens, int):
            normalized["completion_tokens"] = output_tokens
        if isinstance(input_tokens, int) and isinstance(output_tokens, int):
            normalized["total_tokens"] = input_tokens + output_tokens
        return normalized

    async def _stream_responses_events(
        self, request: ChatGenerateRequest
    ) -> AsyncIterator[dict[str, Any]]:
        httpx_module = self._httpx(request)
        base_url = resolve_provider_base_url(
            request.base_url,
            provider_type=str(request.metadata.get("provider_type") or self.provider_name),
        )
        payload = self._build_responses_payload(request, stream=True)
        timeout = httpx_module.Timeout(
            timeout=float(request.metadata.get("timeout_seconds", 8.0)),
            read=float(request.metadata.get("read_timeout_seconds", 300.0)),
        )
        async with httpx_module.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                self._endpoint_url(
                    base_url, self.endpoint_settings.responses_path, model=request.model
                ),
                headers=self._build_headers(
                    request.api_key,
                    request.metadata.get("extra_headers"),
                    settings=self.endpoint_settings,
                ),
                json=payload,
            ) as response:
                if response.status_code >= 400:
                    error_bytes = await response.aread()
                    error_text = bytes(error_bytes).decode("utf-8", errors="replace")
                    try:
                        error_payload = json.loads(error_text)
                    except json.JSONDecodeError:
                        error_payload = None
                    self._raise_provider_error(
                        response,
                        payload=error_payload if isinstance(error_payload, dict) else None,
                        text=error_text,
                    )
                call_ids: dict[int, str] = {}
                call_names: dict[int, str] = {}
                accumulated_arguments: dict[int, str] = {}
                async for raw_line in response.aiter_lines():
                    line = raw_line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        event = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    for normalized in self._normalize_responses_stream_event(
                        event,
                        call_ids=call_ids,
                        call_names=call_names,
                        accumulated_arguments=accumulated_arguments,
                        request=request,
                    ):
                        yield normalized

    def _stream_responses_sync(self, request: ChatGenerateRequest) -> Iterator[str]:
        httpx_module = self._httpx(request)
        base_url = resolve_provider_base_url(
            request.base_url,
            provider_type=str(request.metadata.get("provider_type") or self.provider_name),
        )
        payload = self._build_responses_payload(request, stream=True)
        timeout = httpx_module.Timeout(
            timeout=float(request.metadata.get("timeout_seconds", 8.0)),
            read=float(request.metadata.get("read_timeout_seconds", 300.0)),
        )
        with httpx_module.stream(
            "POST",
            self._endpoint_url(
                base_url, self.endpoint_settings.responses_path, model=request.model
            ),
            headers=self._build_headers(
                request.api_key,
                request.metadata.get("extra_headers"),
                settings=self.endpoint_settings,
            ),
            json=payload,
            timeout=timeout,
        ) as response:
            if response.status_code >= 400:
                self._raise_provider_error(response)
            call_ids: dict[int, str] = {}
            call_names: dict[int, str] = {}
            accumulated_arguments: dict[int, str] = {}
            for raw_line in response.iter_lines():
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                try:
                    event = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if not isinstance(event, dict):
                    continue
                for normalized in self._normalize_responses_stream_event(
                    event,
                    call_ids=call_ids,
                    call_names=call_names,
                    accumulated_arguments=accumulated_arguments,
                    request=request,
                ):
                    if normalized.get("type") == "delta" and isinstance(
                        normalized.get("text"), str
                    ):
                        yield normalized["text"]

    def _normalize_responses_stream_event(
        self,
        event: dict[str, Any],
        *,
        call_ids: dict[int, str],
        call_names: dict[int, str],
        accumulated_arguments: dict[int, str],
        request: ChatGenerateRequest,
    ) -> list[dict[str, Any]]:
        event_type = event.get("type")
        if isinstance(event.get("error"), dict) and event_type not in {
            "error",
            "response.failed",
        }:
            error = event["error"]
            message = error.get("message")
            raise ProviderRequestError(
                provider_name=self.provider_name,
                status_code=400,
                message=message if isinstance(message, str) else None,
            )
        if event_type in {"error", "response.failed"}:
            response = event.get("response")
            error = event.get("error")
            if isinstance(response, dict) and isinstance(response.get("error"), dict):
                error = response["error"]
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
        if event_type in {"response.output_text.delta", "response.refusal.delta"}:
            text = event.get("delta")
            return [{"type": "delta", "text": text}] if isinstance(text, str) and text else []
        if event_type in {"response.reasoning_summary_text.delta", "response.reasoning_text.delta"}:
            text = event.get("delta")
            if (
                isinstance(text, str)
                and text
                and self.endpoint_settings.reasoning.expose_response_reasoning
                and self._reasoning_observation_enabled(request)
            ):
                return [{"type": "thinking", "text": text}]
            return []
        if event_type == "response.output_item.added":
            item = event.get("item")
            output_index = event.get("output_index")
            if (
                not isinstance(item, dict)
                or item.get("type") != "function_call"
                or not isinstance(output_index, int)
            ):
                return []
            call_id = item.get("call_id") or item.get("id")
            name = item.get("name")
            if isinstance(call_id, str):
                call_ids[output_index] = call_id
            if isinstance(name, str):
                call_names[output_index] = name
            arguments = item.get("arguments")
            initial_arguments = arguments if isinstance(arguments, str) else ""
            accumulated_arguments[output_index] = initial_arguments
            return [
                {
                    "type": "tool_calls_delta",
                    "tool_calls": [
                        {
                            "index": output_index,
                            **({"id": call_ids[output_index]} if output_index in call_ids else {}),
                            "type": "function",
                            "function": {
                                **(
                                    {"name": call_names[output_index]}
                                    if output_index in call_names
                                    else {}
                                ),
                                "arguments": initial_arguments,
                            },
                        }
                    ],
                }
            ]
        if event_type == "response.function_call_arguments.delta":
            output_index = event.get("output_index")
            delta = event.get("delta")
            if not isinstance(output_index, int) or not isinstance(delta, str) or not delta:
                return []
            accumulated_arguments[output_index] = (
                accumulated_arguments.get(output_index, "") + delta
            )
            tool_call: dict[str, Any] = {
                "index": output_index,
                "function": {"arguments": delta},
            }
            if output_index in call_ids:
                tool_call["id"] = call_ids[output_index]
            if output_index in call_names:
                tool_call["function"]["name"] = call_names[output_index]
            return [{"type": "tool_calls_delta", "tool_calls": [tool_call]}]
        if event_type == "response.function_call_arguments.done":
            output_index = event.get("output_index")
            arguments = event.get("arguments")
            if not isinstance(output_index, int) or not isinstance(arguments, str):
                return []
            previous = accumulated_arguments.get(output_index, "")
            suffix = arguments[len(previous) :] if arguments.startswith(previous) else ""
            if not suffix:
                return []
            accumulated_arguments[output_index] = arguments
            tool_call = {
                "index": output_index,
                "function": {"arguments": suffix},
            }
            if output_index in call_ids:
                tool_call["id"] = call_ids[output_index]
            if output_index in call_names:
                tool_call["function"]["name"] = call_names[output_index]
            return [{"type": "tool_calls_delta", "tool_calls": [tool_call]}]
        if event_type == "response.completed":
            response = event.get("response")
            if isinstance(response, dict) and isinstance(response.get("usage"), dict):
                return [
                    {
                        "type": "usage",
                        "usage": self._normalize_responses_usage(response["usage"]),
                    }
                ]
        return []

    async def stream_generate(self, request: ChatGenerateRequest) -> AsyncIterator[str]:
        async for event in self.stream_generate_events(request):
            if event["type"] == "delta":
                text = event.get("text")
                if isinstance(text, str) and text:
                    yield text

    async def stream_generate_events(
        self, request: ChatGenerateRequest
    ) -> AsyncIterator[dict[str, Any]]:
        if self.endpoint_settings.api_mode == "responses":
            async for event in self._stream_responses_events(request):
                yield event
            return
        httpx_module = self._httpx(request)
        base_url = resolve_provider_base_url(
            request.base_url,
            provider_type=str(request.metadata.get("provider_type") or ""),
        )
        if not base_url:
            raise ProviderCapabilityError("provider request requires a configured base URL")
        messages = self._prepare_messages(request)
        payload = {
            "model": request.model,
            "messages": messages,
            "stream": True,
        }
        usage_policy = self.endpoint_settings.stream_usage
        usage_provider = (
            str(request.metadata.get("provider_type") or self.provider_name).strip().lower()
        )
        if usage_policy == "enabled" or (
            usage_policy == "auto" and usage_provider in _STREAM_USAGE_AUTO_PROVIDERS
        ):
            # Chat Completions providers that document this standard option
            # return exact completion-token usage in the final stream event.
            # Custom endpoints can opt in through validated provider metadata.
            payload["stream_options"] = {"include_usage": True}
        self._apply_common_generation_limits(payload, request)
        tools = unique_tool_definitions(request.tools)
        if tools:
            payload["tools"] = tools
        effective_tool_choice = self._effective_tool_choice(request)
        if effective_tool_choice:
            payload["tool_choice"] = effective_tool_choice
        self._apply_reasoning_request_settings(payload, request)
        timeout = httpx_module.Timeout(
            timeout=float(request.metadata.get("timeout_seconds", 8.0)),
            read=float(request.metadata.get("read_timeout_seconds", 300.0)),
        )
        async with httpx_module.AsyncClient(timeout=timeout) as client:
            try:
                async for event in self._stream_chat_completion_events(
                    client, request=request, base_url=base_url, payload=payload
                ):
                    yield event
            except _UnsupportedStreamUsageOptionError:
                # Some older or partially compatible OpenAI endpoints reject
                # stream_options. Retry only this explicit optional-parameter
                # rejection, before any stream event has been exposed.
                payload.pop("stream_options", None)
                async for event in self._stream_chat_completion_events(
                    client, request=request, base_url=base_url, payload=payload
                ):
                    yield event

    async def _stream_chat_completion_events(
        self,
        client: Any,
        *,
        request: ChatGenerateRequest,
        base_url: str,
        payload: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        async with client.stream(
            "POST",
            self._endpoint_url(
                base_url, self.endpoint_settings.chat_completions_path, model=request.model
            ),
            headers=self._build_headers(
                request.api_key,
                request.metadata.get("extra_headers"),
                settings=self.endpoint_settings,
            ),
            json=payload,
        ) as response:
            if response.status_code >= 400:
                error_payload: dict[str, Any] | None = None
                error_text: str | None = None
                try:
                    error_bytes = await response.aread()
                except Exception:  # noqa: BLE001
                    error_bytes = None
                if isinstance(error_bytes, bytes | bytearray):
                    error_text = bytes(error_bytes).decode("utf-8", errors="replace")
                    try:
                        decoded = json.loads(error_text)
                    except json.JSONDecodeError:
                        decoded = None
                    if isinstance(decoded, dict):
                        error_payload = decoded
                diagnostic_text = error_text or json.dumps(error_payload or {})
                lowered_error = diagnostic_text.casefold()
                unsupported_markers = (
                    "unknown",
                    "unsupported",
                    "unrecognized",
                    "unexpected",
                    "not allowed",
                    "not permitted",
                    "extra inputs",
                    "invalid",
                )
                if (
                    "stream_options" in lowered_error
                    and response.status_code in {400, 422}
                    and any(marker in lowered_error for marker in unsupported_markers)
                ):
                    raise _UnsupportedStreamUsageOptionError
                self._raise_provider_error(response, payload=error_payload, text=error_text)
            stream_state = "answer"
            emitted_answer_text = ""
            emitted_thinking_text = ""
            async for raw_line in response.aiter_lines():
                line = raw_line.strip()
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk, dict):
                    continue
                if isinstance(chunk.get("error"), dict):
                    error = chunk["error"]
                    message = error.get("message")
                    raise ProviderRequestError(
                        provider_name=self.provider_name,
                        status_code=400,
                        message=message if isinstance(message, str) else None,
                    )
                usage = chunk.get("usage")
                if isinstance(usage, dict):
                    yield {"type": "usage", "usage": usage}
                choices = chunk.get("choices")
                if not isinstance(choices, list) or not choices:
                    continue
                choice = choices[0] if isinstance(choices[0], dict) else {}
                delta = choice.get("delta", {})
                if not isinstance(delta, dict):
                    delta = {}
                continuation = delta.get("reasoning_content")
                if (
                    uses_deepseek_reasoning_protocol(
                        str(request.metadata.get("provider_type") or self.provider_name),
                        request.model,
                    )
                    and isinstance(continuation, str)
                    and continuation
                ):
                    # DeepSeek requires this exact opaque field on the next
                    # tool/clarification request. DeepSpace consumes this
                    # private event for encrypted replay; it is not exposed.
                    yield {
                        "type": "provider_continuation",
                        "reasoning_content": continuation,
                    }
                thinking = (
                    self._extract_reasoning_text(delta)
                    if self._response_reasoning_is_visible()
                    else None
                )
                if thinking:
                    thinking_delta = self._stream_text_suffix(emitted_thinking_text, thinking)
                    if thinking_delta:
                        emitted_thinking_text += thinking_delta
                        yield {"type": "thinking", "text": thinking_delta}
                content = self._extract_stream_text(choice=choice, delta=delta)
                if isinstance(content, str) and content:
                    parsed_events, stream_state = self._split_stream_content_for_reasoning(
                        content,
                        state=stream_state,
                        enabled=(
                            self._reasoning_observation_enabled(request)
                            and self._response_reasoning_is_visible()
                        ),
                        model=request.model,
                    )
                    for event_type, text in parsed_events:
                        if not text:
                            continue
                        if event_type == "thinking":
                            thinking_delta = self._stream_text_suffix(emitted_thinking_text, text)
                            if thinking_delta:
                                emitted_thinking_text += thinking_delta
                                yield {"type": event_type, "text": thinking_delta}
                            continue
                        if event_type == "delta":
                            answer_delta = self._stream_text_suffix(emitted_answer_text, text)
                            if answer_delta:
                                emitted_answer_text += answer_delta
                                yield {"type": event_type, "text": answer_delta}
                            continue
                        yield {"type": event_type, "text": text}

                tool_calls_delta = delta.get("tool_calls")
                if isinstance(tool_calls_delta, list):
                    yield {"type": "tool_calls_delta", "tool_calls": tool_calls_delta}

    @staticmethod
    def _stream_text_suffix(previous: str, incoming: str) -> str:
        """Normalize strict deltas and cumulative snapshots into one clean delta."""
        if not incoming:
            return ""
        if not previous:
            return incoming
        if incoming.startswith(previous):
            return incoming[len(previous) :]
        if previous.startswith(incoming):
            return ""

        max_overlap = min(len(previous), len(incoming))
        for size in range(max_overlap, 0, -1):
            if previous.endswith(incoming[:size]):
                return incoming[size:]
        return incoming

    def stream_generate_sync(self, request: ChatGenerateRequest) -> Iterator[str]:
        if self.endpoint_settings.api_mode == "responses":
            yield from self._stream_responses_sync(request)
            return
        httpx_module = self._httpx(request)
        base_url = resolve_provider_base_url(
            request.base_url,
            provider_type=str(request.metadata.get("provider_type") or ""),
        )
        if not base_url:
            raise ProviderCapabilityError("provider request requires a configured base URL")
        messages = self._prepare_messages(request)
        payload = {
            "model": request.model,
            "messages": messages,
            "stream": True,
        }
        self._apply_common_generation_limits(payload, request)
        tools = unique_tool_definitions(request.tools)
        if tools:
            payload["tools"] = tools
        effective_tool_choice = self._effective_tool_choice(request)
        if effective_tool_choice:
            payload["tool_choice"] = effective_tool_choice
        self._apply_reasoning_request_settings(payload, request)
        timeout = httpx_module.Timeout(
            timeout=float(request.metadata.get("timeout_seconds", 8.0)),
            read=float(request.metadata.get("read_timeout_seconds", 300.0)),
        )
        with httpx_module.stream(
            "POST",
            self._endpoint_url(
                base_url, self.endpoint_settings.chat_completions_path, model=request.model
            ),
            headers=self._build_headers(
                request.api_key,
                request.metadata.get("extra_headers"),
                settings=self.endpoint_settings,
            ),
            json=payload,
            timeout=timeout,
        ) as response:
            if response.status_code >= 400:
                error_payload: dict[str, Any] | None = None
                error_text: str | None = None
                try:
                    error_bytes = response.read()
                except Exception:  # noqa: BLE001
                    error_bytes = None
                if isinstance(error_bytes, bytes | bytearray):
                    error_text = bytes(error_bytes).decode("utf-8", errors="replace")
                    try:
                        decoded = json.loads(error_text)
                    except json.JSONDecodeError:
                        decoded = None
                    if isinstance(decoded, dict):
                        error_payload = decoded
                self._raise_provider_error(response, payload=error_payload, text=error_text)
            stream_state = "answer"
            for raw_line in response.iter_lines():
                line = raw_line.strip()
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if not isinstance(chunk, dict):
                    continue
                if isinstance(chunk.get("error"), dict):
                    error = chunk["error"]
                    message = error.get("message")
                    raise ProviderRequestError(
                        provider_name=self.provider_name,
                        status_code=400,
                        message=message if isinstance(message, str) else None,
                    )
                choices = chunk.get("choices")
                if not isinstance(choices, list) or not choices:
                    continue
                choice = choices[0] if isinstance(choices[0], dict) else {}
                delta = choice.get("delta", {})
                if not isinstance(delta, dict):
                    delta = {}
                content = self._extract_stream_text(choice=choice, delta=delta)
                if isinstance(content, str) and content:
                    parsed_events, stream_state = self._split_stream_content_for_reasoning(
                        content,
                        state=stream_state,
                        enabled=(
                            self._reasoning_observation_enabled(request)
                            and self._response_reasoning_is_visible()
                        ),
                        model=request.model,
                    )
                    for event_type, text in parsed_events:
                        if event_type == "delta" and text:
                            yield text


def _openai_compat_cls() -> Any:
    from app.providers.services.adapters.openai_compatible import OpenAICompatibleProvider

    return OpenAICompatibleProvider
