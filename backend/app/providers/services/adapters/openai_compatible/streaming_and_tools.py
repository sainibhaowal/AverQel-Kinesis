from __future__ import annotations

from .shared import (
    Any,
    ChatGenerateRequest,
    EmbeddingRequest,
    EmbeddingResponse,
    HealthCheckResult,
    ProviderCapabilityError,
    ProviderModelInfo,
    Sequence,
    cast,
    extract_max_output_tokens,
    image_data_url,
    math,
    merge_reasoning_capabilities,
    model_supports_reasoning,
    replace,
    resolve_provider_base_url,
    resolve_verified_context_window,
    set_json_path,
    supports_required_tool_choice,
    time,
    uses_deepseek_reasoning_protocol,
    uses_gemma_think_trigger,
)  # noqa: F401  # noqa: F401


class OpenAICompatibleProviderStreamingAndToolsMixin:
    """Streaming And Tools mixin for _openai_compat_cls()."""

    def list_models(self) -> Sequence[ProviderModelInfo]:
        if self.endpoint_settings.models_path is None:
            raise ProviderCapabilityError("model discovery is disabled for this endpoint")
        if not self.base_url:
            raise ProviderCapabilityError("model listing requires a configured provider endpoint")
        data = self._fetch_model_listing_items()
        infos: list[ProviderModelInfo] = []
        for item in data:
            model_name = item.get("id") or item.get("name") or item.get("model")
            if not isinstance(model_name, str) or not model_name:
                continue
            if self.provider_name == "meta" and self._is_meta_non_chat_model(model_name):
                continue
            if self.provider_name == "orcarouter" and not self._orcarouter_model_has_text_output(
                item
            ):
                continue
            is_custom_chat_model = (
                self.provider_name == "custom" and not self._is_embedding_model_name(model_name)
            )
            if not is_custom_chat_model and not self._is_chat_model_name(model_name):
                continue
            live_context_window = self._extract_context_window(item)
            max_output_tokens = extract_max_output_tokens(item)
            verified_context_window = resolve_verified_context_window(
                model_name,
                provider_type=self.provider_name,
            )
            context_window = live_context_window or verified_context_window.context_window
            context_window_source = (
                "live_model" if live_context_window is not None else verified_context_window.source
            )
            infos.append(
                ProviderModelInfo(
                    name=model_name,
                    kind="chat",
                    context_window=context_window,
                    context_window_source=context_window_source,
                    max_output_tokens=max_output_tokens,
                    display_name=None,
                    capabilities={
                        **self._safe_model_metadata(item),
                        "object": item.get("object", "model"),
                        **(
                            {"context_window_source": context_window_source}
                            if context_window_source
                            else {}
                        ),
                        **(
                            {"max_output_tokens": max_output_tokens}
                            if max_output_tokens is not None
                            else {}
                        ),
                        **self._reasoning_capabilities_for_model(item),
                    },
                )
            )
        return infos

    def list_embedding_models(self) -> Sequence[ProviderModelInfo]:
        if not self.supports_embeddings:
            raise ProviderCapabilityError(
                "embedding model listing requires an embedding-capable provider"
            )
        if not self.base_url:
            raise ProviderCapabilityError("model listing requires a configured provider endpoint")
        if self.endpoint_settings.models_path is None:
            raise ProviderCapabilityError("model discovery is disabled for this endpoint")
        data = self._fetch_model_listing_items()
        models: list[ProviderModelInfo] = []
        for item in data:
            model_name = item.get("id") or item.get("name") or item.get("model")
            if not isinstance(model_name, str) or not model_name:
                continue
            if not self._is_embedding_model_name(model_name):
                continue
            models.append(
                ProviderModelInfo(
                    name=model_name,
                    kind="embedding",
                    context_window=None,
                    capabilities={"object": item.get("object", "model")},
                    display_name=None,
                )
            )
        return [
            ProviderModelInfo(
                name=model.name,
                kind="embedding",
                context_window=model.context_window,
                capabilities=dict(model.capabilities),
                display_name=model.display_name,
            )
            for model in models
        ]

    def _fetch_model_listing_items(self) -> list[dict[str, Any]]:
        httpx_module = self._httpx()
        listing_api_key = None if self.provider_name == "cline" else self.api_key
        response = httpx_module.get(
            self._endpoint_url(self.base_url, self.endpoint_settings.models_path),
            headers=self._build_headers(listing_api_key, settings=self.endpoint_settings),
            timeout=8.0,
        )
        if response.status_code >= 400:
            self._raise_provider_error(response)
        payload_obj = self._unwrap_success_envelope(response.json(), operation="Model listing")
        if isinstance(payload_obj, dict) and isinstance(payload_obj.get("error"), dict):
            self._raise_provider_error(response, payload=payload_obj)
        if isinstance(payload_obj, list):
            raw_items = payload_obj
        elif isinstance(payload_obj, dict):
            raw_items = payload_obj.get("data", payload_obj.get("models", []))
        else:
            raise RuntimeError("model listing response must be a JSON object or array")
        if not isinstance(raw_items, list):
            raise RuntimeError("model listing response must contain a model array")
        return [
            item if isinstance(item, dict) else {"id": item}
            for item in raw_items
            if isinstance(item, dict) or isinstance(item, str)
        ]

    def list_reranker_models(self) -> Sequence[ProviderModelInfo]:
        return []

    def embed_many(self, request: EmbeddingRequest) -> EmbeddingResponse:
        if not self.supports_embeddings:
            raise ProviderCapabilityError("embeddings not supported by this provider adapter")
        httpx_module = self._httpx()
        base_url = resolve_provider_base_url(
            str(request.metadata.get("base_url") or ""),
            provider_type=request.provider_name,
        )
        if not base_url:
            raise ProviderCapabilityError("embedding request requires a configured base URL")
        if self.endpoint_settings.embeddings_path is None:
            raise ProviderCapabilityError("embeddings are disabled for this endpoint")
        payload: dict[str, Any] = {"model": request.model, "input": request.texts}
        if request.provider_name == "nvidia-nim" and request.input_type in {"query", "passage"}:
            if any(
                token in request.model.casefold()
                for token in ("embedqa", "nemoretriever", "nemotron-embed", "nv-embed-v")
            ):
                payload["input_type"] = request.input_type
        supports_orcarouter_embedding_dimensions = (
            self.provider_name == "orcarouter"
            and request.model.casefold().startswith("openai/text-embedding-3")
        )
        if (
            self.endpoint_settings.send_embedding_dimensions
            or supports_orcarouter_embedding_dimensions
        ):
            payload["dimensions"] = request.dimension
        response = httpx_module.post(
            self._endpoint_url(
                base_url, self.endpoint_settings.embeddings_path, model=request.model
            ),
            headers=self._build_headers(
                str(request.metadata.get("api_key") or "") or None,
                request.metadata.get("extra_headers"),
                settings=self.endpoint_settings,
            ),
            json=payload,
            timeout=float(request.timeout_seconds),
        )
        if response.status_code >= 400:
            self._raise_provider_error(response)
        payload_obj = self._unwrap_success_envelope(response.json(), operation="Embedding")
        if not isinstance(payload_obj, dict):
            raise RuntimeError("embedding endpoint returned an invalid response object")
        if isinstance(payload_obj.get("error"), dict):
            self._raise_provider_error(response, payload=payload_obj)
        data = payload_obj.get("data")
        if not isinstance(data, list):
            raise RuntimeError("provider response missing embedding data")
        if len(data) != len(request.texts):
            raise RuntimeError("provider returned a different number of embeddings than requested")
        if all(isinstance(item, dict) and isinstance(item.get("index"), int) for item in data):
            data = sorted(data, key=lambda item: item["index"])
        vectors: list[list[float]] = []
        for item in data:
            embedding = item.get("embedding") if isinstance(item, dict) else None
            if not isinstance(embedding, list):
                raise RuntimeError("provider response missing embedding vector")
            if any(
                isinstance(value, bool) or not isinstance(value, int | float) for value in embedding
            ):
                raise RuntimeError("provider returned a non-numeric embedding value")
            vector = [float(value) for value in embedding]
            if any(not math.isfinite(value) for value in vector):
                raise RuntimeError("provider returned a non-finite embedding value")
            if request.dimension > 0 and len(vector) != request.dimension:
                raise RuntimeError(
                    f"provider returned {len(vector)} embedding dimensions; "
                    f"AverQel expects {request.dimension}"
                )
            vectors.append(vector)
        return EmbeddingResponse(vectors=vectors)

    def health_check(self) -> HealthCheckResult:
        start = time.monotonic()
        try:
            discovered = list(self.list_models())
            if not discovered and self.supports_embeddings:
                discovered = list(self.list_embedding_models())
            if self.provider_name == "cline" and discovered:
                return HealthCheckResult(
                    status="degraded",
                    latency_ms=int((time.monotonic() - start) * 1000),
                    error_code="chat_access_not_verified",
                    error_message_redacted=(
                        "Cline's public model catalog is reachable; chat access was not probed."
                    ),
                    metadata={
                        "listing": "public_catalog",
                        "chat_probe": "not_run",
                        "model_count": len(discovered),
                    },
                )
            if not discovered:
                return HealthCheckResult(
                    status="degraded",
                    latency_ms=int((time.monotonic() - start) * 1000),
                    error_code="provider_models_unavailable",
                    error_message_redacted="The endpoint returned no discoverable models.",
                    metadata={"listing": "empty", "chat_probe": "not_run"},
                )
        except ProviderCapabilityError:
            return HealthCheckResult(
                status="degraded",
                latency_ms=0,
                error_code="model_listing_unsupported",
                error_message_redacted=(
                    "Model discovery is disabled; chat connectivity was not probed."
                ),
                metadata={"listing": "unsupported", "chat_probe": "not_run"},
            )
        except Exception as exc:  # noqa: BLE001
            return HealthCheckResult(
                status="unhealthy",
                latency_ms=int((time.monotonic() - start) * 1000),
                error_code="provider_health_failed",
                error_message_redacted=str(exc),
            )
        return HealthCheckResult(
            status="healthy", latency_ms=int((time.monotonic() - start) * 1000)
        )

    def model_supports_reasoning(self, model_name: str) -> bool:
        if self.provider_name == "custom":
            return bool(self.endpoint_settings.reasoning.supported_efforts)
        return model_supports_reasoning(self.provider_name, model_name)

    def _reasoning_capabilities_for_model(self, model_info: dict[str, Any]) -> dict[str, Any]:
        if self.provider_name != "custom":
            return merge_reasoning_capabilities(
                self.provider_name,
                str(model_info.get("id") or ""),
                base_url=self.base_url,
                advertised=model_info,
            )
        configured = self.endpoint_settings.reasoning
        advertised_efforts = self._advertised_reasoning_efforts(model_info)
        efforts = [
            effort
            for effort in configured.supported_efforts
            if effort in configured.effort_values
            and (advertised_efforts is None or effort in advertised_efforts)
        ]
        if not configured.effort_parameter:
            efforts = []
        return {
            "supports_reasoning": bool(efforts or configured.toggle_parameter),
            "reasoning_capabilities_known": True,
            "reasoning_visibility": "provider_exposed" if efforts else "hidden",
            "supports_thinking_summary_stream": bool(efforts)
            and configured.expose_response_reasoning,
            "supported_reasoning_efforts": efforts,
            "supports_thinking_toggle": bool(
                configured.toggle_parameter or configured.effort_off_value is not None
            ),
            "request_controls_on": (
                [configured.effort_parameter] if configured.effort_parameter else []
            )
            + ([configured.toggle_parameter] if configured.toggle_parameter else []),
            "request_controls_off": (
                [configured.toggle_parameter] if configured.toggle_parameter else []
            )
            + ([configured.effort_parameter] if configured.effort_off_value is not None else []),
            "response_formats": (
                ["reasoning_content"] if configured.expose_response_reasoning else []
            ),
        }

    @staticmethod
    def _advertised_reasoning_efforts(model_info: dict[str, Any]) -> list[str] | None:
        capabilities = merge_reasoning_capabilities(
            "openai-compatible",
            str(model_info.get("id") or ""),
            advertised=model_info,
        )
        if capabilities.get("reasoning_capabilities_known") is not True:
            return None
        efforts = capabilities.get("supported_reasoning_efforts")
        return list(efforts) if isinstance(efforts, list) else []

    def _response_reasoning_is_visible(self) -> bool:
        if self.provider_name == "meta":
            return False
        return (
            self.provider_name != "custom"
            or self.endpoint_settings.reasoning.expose_response_reasoning
        )

    @staticmethod
    def _extract_reasoning_text(payload: dict[str, Any]) -> str | None:
        candidates = (
            payload.get("reasoning_content"),
            payload.get("reasoning"),
            payload.get("thinking"),
        )
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.strip():
                return candidate
            if isinstance(candidate, list):
                parts = [
                    item.get("text", "")
                    for item in candidate
                    if isinstance(item, dict) and isinstance(item.get("text"), str)
                ]
                text = "".join(parts).strip()
                if text:
                    return text
        _, content_reasoning = _openai_compat_cls()._split_text_and_reasoning(
            payload.get("content")
        )
        if content_reasoning and content_reasoning.strip():
            return content_reasoning
        return None

    @classmethod
    def _extract_stream_text(cls, *, choice: dict[str, Any], delta: dict[str, Any]) -> str | None:
        direct_candidates = (
            delta.get("content"),
            delta.get("text"),
            choice.get("text"),
        )
        for candidate in direct_candidates:
            normalized = cls._normalize_text_candidate(candidate)
            if normalized:
                return normalized

        message = choice.get("message")
        if isinstance(message, dict):
            normalized = cls._normalize_text_candidate(message.get("content"))
            if normalized:
                return normalized

        return None

    @staticmethod
    def _normalize_text_candidate(candidate: Any) -> str | None:
        text, _ = _openai_compat_cls()._split_text_and_reasoning(candidate)
        return text

    @staticmethod
    def _split_text_and_reasoning(candidate: Any) -> tuple[str | None, str | None]:
        """Separate typed reasoning blocks from user-facing text blocks."""
        if isinstance(candidate, str):
            return candidate or None, None
        if isinstance(candidate, list):
            text_parts: list[str] = []
            reasoning_parts: list[str] = []
            for item in candidate:
                if isinstance(item, str):
                    text_parts.append(item)
                    continue
                if not isinstance(item, dict):
                    continue
                block_type = str(item.get("type") or "").lower()
                reasoning_value = item.get("thinking", item.get("reasoning"))
                if reasoning_value is None and block_type in {"thinking", "reasoning"}:
                    reasoning_value = item.get("text", item.get("content"))
                if isinstance(reasoning_value, str):
                    reasoning_parts.append(reasoning_value)
                elif isinstance(reasoning_value, list):
                    nested_reasoning, _ = _openai_compat_cls()._split_text_and_reasoning(
                        reasoning_value
                    )
                    if nested_reasoning:
                        reasoning_parts.append(nested_reasoning)
                if block_type not in {"thinking", "reasoning"}:
                    text_value = item.get("text")
                    if isinstance(text_value, str):
                        text_parts.append(text_value)
                    nested_text = item.get("content")
                    if isinstance(nested_text, str):
                        text_parts.append(nested_text)
            text = "".join(text_parts)
            reasoning = "".join(reasoning_parts)
            return text or None, reasoning or None
        return None, None

    def _prepare_messages(self, request: ChatGenerateRequest) -> list[dict[str, Any]]:
        messages = [dict(message) for message in request.messages]
        if not messages:
            return messages
        reasoning_enabled = self._reasoning_enabled_for_request(request)
        if (
            self._uses_slash_think_controls(request)
            and request.metadata.get("reasoning_mode") != "auto"
        ):
            command = "/think" if reasoning_enabled else "/no_think"
            for index in range(len(messages) - 1, -1, -1):
                if messages[index].get("role") != "user":
                    continue

                content = str(messages[index].get("content", ""))
                normalized = self._strip_slash_think_commands(content).strip()
                final_text = f"{command}\n{normalized}".strip() if normalized else command

                if request.images:
                    # Convert content to list format for multimodal
                    multimodal_content: list[dict[str, Any]] = [
                        {"type": "text", "text": final_text},
                    ]
                    for img_b64 in request.images:
                        multimodal_content.append(
                            {
                                "type": "image_url",
                                "image_url": {"url": self._image_input_url(img_b64)},
                            }
                        )
                    messages[index]["content"] = cast(Any, multimodal_content)
                else:
                    messages[index]["content"] = final_text
                break
        elif request.images:
            # DeepSpace may attach an image after a tool call even when the
            # selected model does not use slash-think controls. Keep this
            # provider-local and additive: requests without images are
            # unchanged.
            for index in range(len(messages) - 1, -1, -1):
                if messages[index].get("role") != "user":
                    continue
                content = messages[index].get("content", "")
                text = content if isinstance(content, str) else str(content)
                messages[index]["content"] = [
                    {"type": "text", "text": text},
                    *[
                        {
                            "type": "image_url",
                            "image_url": {"url": self._image_input_url(img_b64)},
                        }
                        for img_b64 in request.images
                    ],
                ]
                break
        if reasoning_enabled == request.reasoning_enabled:
            return self._prepare_gemma_thinking(messages, request)
        return self._prepare_gemma_thinking(
            messages, replace(request, reasoning_enabled=reasoning_enabled)
        )

    @staticmethod
    def _image_input_url(image: str) -> str:
        if image.startswith("https://"):
            return image
        try:
            return image_data_url(image)
        except ValueError as exc:
            raise ProviderCapabilityError(str(exc)) from exc

    def _reasoning_enabled_for_request(self, request: ChatGenerateRequest) -> bool:
        """Avoid an unsupported forced-tool/reasoning combination.

        Some upstream OpenAI-compatible gateways reject
        ``tool_choice=required`` when reasoning controls are present. Tool
        execution remains required; only provider-side reasoning controls are
        omitted for that planning round. Any reasoning or thinking events
        emitted naturally are still parsed.
        """
        provider_type = str(request.metadata.get("provider_type") or self.provider_name).lower()
        if request.tool_choice == "required":
            if provider_type == "ollama":
                return request.reasoning_enabled
            capabilities = request.metadata.get("model_reasoning_capabilities")
            if not (
                provider_type == "lmstudio"
                and isinstance(capabilities, dict)
                and capabilities.get("reasoning_capabilities_known") is True
                and capabilities.get("supports_reasoning") is True
                and capabilities.get("request_controls_on")
            ):
                return False
        return request.reasoning_enabled

    @staticmethod
    def _reasoning_observation_enabled(request: ChatGenerateRequest) -> bool:
        """Observe provider-emitted reasoning without forcing request controls."""
        return bool(request.reasoning_enabled or request.metadata.get("reasoning_mode") == "auto")

    @staticmethod
    def _effective_tool_choice(
        request: ChatGenerateRequest,
    ) -> str | dict[str, Any] | None:
        choice = request.tool_choice
        if choice == "required" and not supports_required_tool_choice(
            str(request.metadata.get("provider_type") or ""), request.model
        ):
            # DeepSeek V4 rejects forced choice in its always-thinking mode;
            # keep the tools available and let the model select them.
            return "auto"
        return choice

    def _prepare_gemma_thinking(
        self,
        messages: list[dict[str, Any]],
        request: ChatGenerateRequest,
    ) -> list[dict[str, Any]]:
        provider_type = str(request.metadata.get("provider_type") or self.provider_name).lower()
        if (
            not request.reasoning_enabled
            or provider_type in {"custom", "openai-compatible"}
            or not uses_gemma_think_trigger(request.model)
        ):
            return messages
        prepared = [dict(message) for message in messages]
        for message in prepared:
            if message.get("role") != "system":
                continue
            content = str(message.get("content") or "")
            if "<|think|>" in content:
                return prepared
            message["content"] = f"<|think|>\n{content}".strip() if content.strip() else "<|think|>"
            return prepared
        prepared.insert(0, {"role": "system", "content": "<|think|>"})
        return prepared

    @staticmethod
    def _strip_slash_think_commands(content: str) -> str:
        lines = [line for line in content.splitlines() if line.strip()]
        filtered_lines = [line for line in lines if line.strip() not in {"/think", "/no_think"}]
        return "\n".join(filtered_lines)

    def _apply_reasoning_request_settings(
        self, payload: dict[str, Any], request: ChatGenerateRequest
    ) -> None:
        reasoning_enabled = self._reasoning_enabled_for_request(request)
        if request.metadata.get("reasoning_mode") == "auto" and not reasoning_enabled:
            # Auto mode observes provider-emitted reasoning without sending a
            # provider-specific enable/disable switch. This preserves model
            # defaults and avoids forcing unsupported thinking combinations.
            return
        model_capabilities = request.metadata.get("model_reasoning_capabilities")
        if (
            isinstance(model_capabilities, dict)
            and model_capabilities.get("reasoning_capabilities_known") is True
            and model_capabilities.get("supports_reasoning") is not True
        ):
            return
        if self.provider_name == "custom":
            self._apply_custom_reasoning_settings(payload, request, enabled=reasoning_enabled)
            return
        provider_type = str(request.metadata.get("provider_type") or self.provider_name).lower()
        if provider_type == "orcarouter":
            if self.model_supports_reasoning(request.model):
                if reasoning_enabled:
                    effort = request.reasoning_effort or "medium"
                    payload["reasoning_effort"] = {
                        "minimal": "low",
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                        "very_high": "high",
                        "extreme_high": "high",
                        "max": "high",
                        "ultra": "high",
                    }.get(effort, "medium")
            else:
                self._apply_discovered_reasoning_settings(
                    payload,
                    request,
                    reasoning_enabled=reasoning_enabled,
                )
            return
        if provider_type == "nvidia-nim":
            lowered_model = request.model.casefold().replace("_", "-")
            # Nemotron's NIM API documents reasoning together with tool calls;
            # retain the user's choice when the generic tool guard suppresses
            # reasoning fields for less capable compatible gateways.
            reasoning_enabled = request.reasoning_enabled
            if "nemotron-3-ultra" in lowered_model:
                payload["reasoning_effort"] = (
                    "none"
                    if not reasoning_enabled
                    else {"medium": "medium", "high": "high"}.get(
                        request.reasoning_effort or "high", "high"
                    )
                )
            elif "nemotron-3-super" in lowered_model:
                payload["reasoning_effort"] = (
                    "none"
                    if not reasoning_enabled
                    else {"low": "low", "high": "high"}.get(
                        request.reasoning_effort or "high", "high"
                    )
                )
            elif "nemotron-3-nano-30b-a3b" in lowered_model:
                set_json_path(
                    payload,
                    "chat_template_kwargs.enable_thinking",
                    bool(reasoning_enabled),
                )
            else:
                self._apply_discovered_reasoning_settings(
                    payload,
                    request,
                    reasoning_enabled=reasoning_enabled,
                )
            return
        if provider_type == "moonshot":
            lowered_model = request.model.casefold()
            if "kimi-k3" in lowered_model:
                if reasoning_enabled:
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "medium": "high",
                        "high": "high",
                        "very_high": "max",
                        "extreme_high": "max",
                    }.get(request.reasoning_effort or "extreme_high", "max")
                # K3 always reasons. Omitting this field preserves its default
                # when AverQel's reasoning switch is off.
                return
            if "kimi-k2.7-code" in lowered_model:
                # K2.7-Code cannot disable thinking and rejects a disable value.
                return
            if "kimi-k2.6" in lowered_model:
                payload["thinking"] = {"type": "enabled" if reasoning_enabled else "disabled"}
                return
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if provider_type == "zai":
            lowered_model = request.model.casefold()
            if "glm-5.3" in lowered_model:
                if reasoning_enabled:
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "medium": "high",
                        "high": "high",
                        "very_high": "max",
                        "extreme_high": "max",
                    }.get(request.reasoning_effort or "extreme_high", "max")
                # GLM-5.3 has no thinking toggle and always reasons.
                return
            if "glm-5.2" in lowered_model:
                if reasoning_enabled:
                    payload["thinking"] = {"type": "enabled"}
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                        "very_high": "xhigh",
                        "extreme_high": "max",
                    }.get(request.reasoning_effort or "medium", "medium")
                else:
                    payload["thinking"] = {"type": "disabled"}
                    payload["reasoning_effort"] = "none"
                return
            if any(
                token in lowered_model
                for token in ("glm-5.1", "glm-5", "glm-4.7", "glm-4.6", "glm-4.5")
            ):
                payload["thinking"] = {"type": "enabled" if reasoning_enabled else "disabled"}
                return
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if provider_type in {"mistral", "meta"} and not self.model_supports_reasoning(
            request.model
        ):
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if provider_type == "mistral":
            is_zai = "zai-glm-5-3" in request.model.casefold()
            if reasoning_enabled:
                if is_zai:
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "high": "high",
                        "extreme_high": "max",
                    }.get(request.reasoning_effort or "low", "low")
                else:
                    payload["reasoning_effort"] = {
                        "low": "low",
                        "medium": "medium",
                        "high": "high",
                        "very_high": "xhigh",
                        "extreme_high": "xhigh",
                    }.get(request.reasoning_effort or "medium", "medium")
            else:
                if is_zai:
                    payload.pop("reasoning_effort", None)
                else:
                    payload["reasoning_effort"] = "none"
            return
        if provider_type == "meta":
            # Meta's Muse Spark API accepts reasoning_effort but documents no
            # "none" value. Omit the field when the user selects Off.
            if reasoning_enabled:
                effort = {
                    "low": "low",
                    "medium": "medium",
                    "high": "high",
                    "very_high": "xhigh",
                    "extreme_high": (
                        "xhigh"
                        if "contributor" in request.model.casefold()
                        or "muse-spark-1.3" not in request.model.casefold()
                        else "max"
                    ),
                }.get(request.reasoning_effort or "medium", "medium")
                if self.endpoint_settings.api_mode == "responses":
                    set_json_path(payload, "reasoning.effort", effort)
                else:
                    payload["reasoning_effort"] = effort
            return
        if self._uses_groq_reasoning_api(request):
            if reasoning_enabled:
                payload["reasoning_effort"] = request.reasoning_effort or "medium"
                payload["include_reasoning"] = True
            else:
                payload["include_reasoning"] = False
                payload.pop("reasoning_effort", None)
            return
        if uses_deepseek_reasoning_protocol(
            str(request.metadata.get("provider_type") or self.provider_name),
            request.model,
        ):
            if reasoning_enabled:
                deepseek_effort = {
                    "low": "low",
                    "medium": "high",
                    "high": "high",
                    "very_high": "max",
                    "extreme_high": "max",
                }.get(request.reasoning_effort or "medium", "high")
                payload["thinking"] = {"type": "enabled"}
                payload["reasoning_effort"] = deepseek_effort
            else:
                payload["thinking"] = {"type": "disabled"}
                payload["reasoning_effort"] = "none"
            return
        if str(request.metadata.get("provider_type") or "").lower() == "lmstudio":
            model_capabilities = request.metadata.get("model_reasoning_capabilities")
            if (
                isinstance(model_capabilities, dict)
                and model_capabilities.get("reasoning_capabilities_known") is True
                and model_capabilities.get("request_controls_on")
            ):
                self._apply_discovered_reasoning_settings(
                    payload,
                    request,
                    reasoning_enabled=reasoning_enabled,
                )
                return
            payload["reasoning"] = (
                request.reasoning_effort or "medium" if reasoning_enabled else "none"
            )
            if self._uses_enable_thinking_controls(request):
                payload["enable_thinking"] = bool(reasoning_enabled)
                if reasoning_enabled:
                    payload["reasoning_effort"] = request.reasoning_effort or "medium"
                else:
                    payload.pop("reasoning_effort", None)
            return
        if not self.model_supports_reasoning(request.model):
            self._apply_discovered_reasoning_settings(
                payload,
                request,
                reasoning_enabled=reasoning_enabled,
            )
            return
        if self._uses_enable_thinking_controls(request):
            payload["enable_thinking"] = bool(reasoning_enabled)
            if reasoning_enabled:
                payload["reasoning_effort"] = request.reasoning_effort or "medium"
            else:
                payload.pop("reasoning_effort", None)
        if not reasoning_enabled:
            return
        payload["reasoning"] = {"effort": request.reasoning_effort or "medium"}


def _openai_compat_cls() -> Any:
    from app.providers.services.adapters.openai_compatible import OpenAICompatibleProvider

    return OpenAICompatibleProvider
