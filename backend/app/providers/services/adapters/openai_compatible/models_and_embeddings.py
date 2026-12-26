from __future__ import annotations

from .shared import (
    Any,
    ChatGenerateRequest,
    set_json_path,
    uses_enable_thinking_controls,
    uses_groq_reasoning_api,
    uses_slash_think_controls,
)  # noqa: F401  # noqa: F401


class OpenAICompatibleProviderModelsAndEmbeddingsMixin:
    """Models And Embeddings mixin for _openai_compat_cls()."""

    def _apply_discovered_reasoning_settings(
        self,
        payload: dict[str, Any],
        request: ChatGenerateRequest,
        *,
        reasoning_enabled: bool,
    ) -> None:
        """Apply provider-advertised controls for models without a name profile."""
        capabilities = request.metadata.get("model_reasoning_capabilities")
        if not isinstance(capabilities, dict):
            return
        provider_type = str(request.metadata.get("provider_type") or self.provider_name).lower()
        if request.tool_choice == "required" and provider_type not in {"ollama", "lmstudio"}:
            return
        if capabilities.get("reasoning_capabilities_known") is not True:
            return
        if capabilities.get("supports_reasoning") is not True:
            return

        raw_efforts = capabilities.get("supported_reasoning_efforts")
        efforts = (
            [item for item in raw_efforts if isinstance(item, str)]
            if isinstance(raw_efforts, list)
            else []
        )
        raw_values = capabilities.get("reasoning_effort_values")
        effort_values = raw_values if isinstance(raw_values, dict) else {}
        controls_key = "request_controls_on" if reasoning_enabled else "request_controls_off"
        raw_controls = capabilities.get(controls_key)
        controls = (
            {item for item in raw_controls if isinstance(item, str)}
            if isinstance(raw_controls, list)
            else set()
        )
        if not controls and reasoning_enabled and efforts:
            # The catalog gives us exact supported levels but some OpenAI-style
            # catalogs omit the field name. Use only the documented dialects
            # whose provider adapter owns this mapping.
            if provider_type in {
                "openai",
                "nvidia-nim",
                "groq",
                "groq-openai-compatible",
                "lmstudio",
                "mistral",
                "moonshot",
                "zai",
                "orcarouter",
            }:
                controls = {"reasoning_effort"}
                if provider_type in {"groq", "groq-openai-compatible"}:
                    controls.add("include_reasoning")
            elif provider_type == "openrouter":
                controls = {"reasoning"}
            elif provider_type == "meta":
                controls = (
                    {"reasoning"}
                    if self.endpoint_settings.api_mode == "responses"
                    else {"reasoning_effort"}
                )
        if (
            not reasoning_enabled
            and not controls
            and capabilities.get("supports_thinking_toggle") is True
        ):
            if provider_type in {"openai", "nvidia-nim", "mistral", "moonshot", "zai"}:
                controls = {"reasoning_effort_none"}
                if provider_type in {"moonshot", "zai"}:
                    controls.add("thinking_disabled")
            elif provider_type == "lmstudio":
                controls = {"reasoning_effort_none"}
            elif provider_type in {"groq", "groq-openai-compatible"}:
                controls = {"include_reasoning_false"}

        if reasoning_enabled:
            effort = request.reasoning_effort
            if efforts and effort not in efforts:
                return
            if not effort and efforts:
                effort = efforts[0]
            native_effort = effort_values.get(effort, effort) if effort else None
            if provider_type == "lmstudio" and isinstance(native_effort, str):
                # Older cached LM Studio catalogs stored their public binary
                # values directly. The OpenAI-compatible route accepts effort
                # values, so keep old model records from sending invalid on/off.
                native_effort = {
                    "on": "medium",
                    "off": "none",
                }.get(native_effort.strip().casefold(), native_effort)
            if "reasoning_effort" in controls and native_effort:
                payload["reasoning_effort"] = native_effort
            if "reasoning" in controls and native_effort:
                set_json_path(payload, "reasoning.effort", native_effort)
            if "thinking_enabled" in controls:
                payload["thinking"] = {"type": "enabled"}
            if "enable_thinking_true" in controls:
                payload["enable_thinking"] = True
            if "include_reasoning" in controls:
                payload["include_reasoning"] = True
            return

        if "reasoning_effort_none" in controls:
            native_off_effort = effort_values.get("off", "none")
            if (
                provider_type == "lmstudio"
                and isinstance(native_off_effort, str)
                and native_off_effort.strip().casefold() == "off"
            ):
                native_off_effort = "none"
            payload["reasoning_effort"] = native_off_effort
        if "enable_thinking_false" in controls:
            payload["enable_thinking"] = False
        if "thinking_disabled" in controls:
            payload["thinking"] = {"type": "disabled"}
        if "include_reasoning_false" in controls:
            payload["include_reasoning"] = False
        if "omit_reasoning" in controls:
            payload.pop("reasoning", None)
            payload.pop("reasoning_effort", None)
        if "omit_reasoning_effort" in controls:
            payload.pop("reasoning_effort", None)

    def _apply_custom_reasoning_settings(
        self,
        payload: dict[str, Any],
        request: ChatGenerateRequest,
        *,
        enabled: bool,
    ) -> None:
        settings = self.endpoint_settings.reasoning
        if enabled:
            effort = request.reasoning_effort
            if (
                settings.effort_parameter
                and effort in settings.supported_efforts
                and effort in settings.effort_values
            ):
                set_json_path(payload, settings.effort_parameter, settings.effort_values[effort])
            if settings.toggle_parameter:
                set_json_path(payload, settings.toggle_parameter, settings.toggle_enabled_value)
            return
        if settings.toggle_parameter:
            set_json_path(payload, settings.toggle_parameter, settings.toggle_disabled_value)
        if settings.effort_parameter and settings.effort_off_value is not None:
            set_json_path(payload, settings.effort_parameter, settings.effort_off_value)

    @staticmethod
    def _uses_groq_reasoning_api(request: ChatGenerateRequest) -> bool:
        return uses_groq_reasoning_api(
            str(request.metadata.get("provider_type") or ""),
            request.model,
            base_url=request.base_url,
        )

    def _uses_slash_think_controls(self, request: ChatGenerateRequest) -> bool:
        return uses_slash_think_controls(
            str(request.metadata.get("provider_type") or self.provider_name),
            request.model,
        )

    @classmethod
    def _uses_enable_thinking_controls(cls, request: ChatGenerateRequest) -> bool:
        return uses_enable_thinking_controls(
            str(request.metadata.get("provider_type") or cls.provider_name),
            request.model,
        )

    @classmethod
    def _extract_tagged_reasoning_content(
        cls,
        content: str,
        *,
        enabled: bool,
        model: str | None = None,
    ) -> tuple[str | None, str | None]:
        if (
            "<think>" not in content
            and "</think>" not in content
            and not cls._contains_gemma_channel_reasoning(content)
        ):
            return None, None
        state = "answer"
        parsed_events, _ = cls._split_stream_content_for_reasoning(
            content,
            state=state,
            enabled=enabled,
            model=model,
        )
        answer_parts: list[str] = []
        thinking_parts: list[str] = []
        for event_type, text in parsed_events:
            if event_type == "thinking":
                thinking_parts.append(text)
            elif event_type == "delta":
                answer_parts.append(text)
        answer = "".join(answer_parts).strip()
        thinking = "".join(thinking_parts).strip() or None
        return thinking, answer

    @classmethod
    def _contains_gemma_channel_reasoning(cls, content: str) -> bool:
        return cls._GEMMA_CHANNEL_THOUGHT in content or cls._GEMMA_CHANNEL_END in content

    @classmethod
    def _split_stream_content_for_reasoning(
        cls,
        content: str,
        *,
        state: str,
        enabled: bool,
        model: str | None = None,
    ) -> tuple[list[tuple[str, str]], str]:
        if state == "gemma_thought" or cls._contains_gemma_channel_reasoning(content):
            return cls._split_gemma_channel_content(
                content,
                state=state,
                enabled=enabled,
            )
        return cls._split_stream_content_by_reasoning_tags(
            content,
            state=state,
            enabled=enabled,
        )

    @classmethod
    def _split_gemma_channel_content(
        cls,
        content: str,
        *,
        state: str,
        enabled: bool,
    ) -> tuple[list[tuple[str, str]], str]:
        if state == "answer" and not cls._contains_gemma_channel_reasoning(content):
            return ([("delta", content)] if content else []), state

        events: list[tuple[str, str]] = []
        cursor = 0
        mode = state if state in {"answer", "gemma_thought"} else "answer"
        while cursor < len(content):
            if mode == "answer":
                start = content.find(cls._GEMMA_CHANNEL_THOUGHT, cursor)
                if start == -1:
                    remaining = content[cursor:]
                    if remaining:
                        events.append(("delta", remaining))
                    break
                answer_text = content[cursor:start]
                if answer_text:
                    events.append(("delta", answer_text))
                cursor = start + len(cls._GEMMA_CHANNEL_THOUGHT)
                if cursor < len(content) and content[cursor] == "\n":
                    cursor += 1
                mode = "gemma_thought"
                continue

            end = content.find(cls._GEMMA_CHANNEL_END, cursor)
            if end == -1:
                reasoning_text = content[cursor:]
                if reasoning_text:
                    events.append(("thinking", reasoning_text))
                cursor = len(content)
                break
            reasoning_text = content[cursor:end]
            if reasoning_text:
                events.append(("thinking", reasoning_text.rstrip()))
            cursor = end + len(cls._GEMMA_CHANNEL_END)
            if cursor < len(content) and content[cursor] == "\n":
                cursor += 1
            mode = "answer"
        return events, mode

    @classmethod
    def _split_stream_content_by_reasoning_tags(
        cls,
        content: str,
        *,
        state: str,
        enabled: bool,
    ) -> tuple[list[tuple[str, str]], str]:
        if state == "answer" and not cls._should_parse_tagged_reasoning(content):
            return ([("delta", content)] if content else []), state
        events: list[tuple[str, str]] = []

        cursor = 0
        mode = state
        while cursor < len(content):
            if mode == "answer":
                start = content.find("<think>", cursor)
                if start == -1:
                    remaining = content[cursor:]
                    if remaining:
                        events.append(("delta", remaining))
                    break
                answer_text = content[cursor:start]
                if answer_text:
                    events.append(("delta", answer_text))
                cursor = start + len("<think>")
                mode = "thinking"
                continue
            end = content.find("</think>", cursor)
            if end == -1:
                reasoning_text = content[cursor:]
                if reasoning_text:
                    events.append(("thinking", reasoning_text))
                cursor = len(content)
                break
            reasoning_text = content[cursor:end]
            if reasoning_text:
                events.append(("thinking", reasoning_text.rstrip()))
            cursor = end + len("</think>")
            mode = "answer"
        return events, mode

    @classmethod
    def _should_parse_tagged_reasoning(cls, content: str) -> bool:
        return "<think>" in content or "</think>" in content

    @staticmethod
    def _is_embedding_model_name(model_name: str) -> bool:
        lowered = model_name.lower()
        return lowered.startswith("text-embedding") or "embed" in lowered

    @staticmethod
    def _orcarouter_model_has_text_output(model_info: dict[str, Any]) -> bool:
        architecture = model_info.get("architecture")
        if not isinstance(architecture, dict):
            return True
        output_modalities = architecture.get("output_modalities")
        if not isinstance(output_modalities, list) or not output_modalities:
            return True
        normalized = {
            item.strip().casefold() for item in output_modalities if isinstance(item, str)
        }
        # Kinesis's standard model route returns text. Keep image, audio, and
        # video generation-only catalog entries out of its chat model picker.
        return "text" in normalized and not normalized.intersection({"image", "audio", "video"})

    @staticmethod
    def _is_meta_non_chat_model(model_name: str) -> bool:
        lowered = model_name.casefold().replace("_", "-")
        return any(
            token in lowered for token in ("muse-image", "muse-voice", "sam-", "segment-anything")
        )

    @classmethod
    def _is_chat_model_name(cls, model_name: str) -> bool:
        lowered = model_name.lower()
        if cls._is_embedding_model_name(lowered):
            return False
        excluded = (
            "moderation",
            "tts",
            "transcribe",
            "transcription",
            "realtime",
            "audio",
            "image",
            "dall",
            "whisper",
            "sora",
            "rerank",
        )
        if any(token in lowered for token in excluded):
            return False
        return True


def _openai_compat_cls() -> Any:
    from app.providers.services.adapters.openai_compatible import OpenAICompatibleProvider

    return OpenAICompatibleProvider
