from __future__ import annotations

from .shared import (
    _CASUAL_GREETING_QUERY_RE,
    _FOLLOWUP_ASSISTANT_GREETING_RE,
    _FOLLOWUP_DIRECTIVE_PREFIX_RE,
    _FOLLOWUP_NOISY_QUERY_RE,
    MAX_PROMPT_CONTEXT_CHUNKS,
    STREAM_EVENT_DELTA,
    STREAM_EVENT_ERROR,
    STREAM_EVENT_THINKING,
    UUID,
    AnswerResult,
    Any,
    AsyncIterator,
    FollowupSuggestions,
    Iterator,
    NonRetryableLlmError,
    ProviderSelectionCandidate,
    QueryType,
    RetrievedChunk,
    RetryableLlmError,
    StreamEvent,
    StructuredAnswerResponse,
    logger,
    re,
)  # noqa: F401  # noqa: F401


class AnswerServiceGenerationMixin:
    """Generation mixin for _answer_service()."""

    @staticmethod
    def _build_open_chat_fallback_answer(query_text: str) -> str:
        normalized_query = query_text.strip()
        if normalized_query:
            return (
                "I could not get a live model response for that request just now.\n\n"
                "Please retry in a moment. If it keeps happening, switch the selected model or provider and try again."
            )
        return (
            "I could not get a live model response just now.\n\n"
            "Please retry in a moment. If it keeps happening, switch the selected model or provider and try again."
        )

    def synthesize(
        self,
        *,
        retrieved_chunks: list[RetrievedChunk],
        query_text: str | None = None,
        tenant_id: UUID | None = None,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_candidates: list[ProviderSelectionCandidate] | None = None,
    ) -> AnswerResult:
        ranked = self._rank_chunks(retrieved_chunks)
        confidence = self._calculate_confidence(ranked)
        citations = self._build_citations(ranked)
        local_answer = self._build_local_fallback_answer(ranked)

        answer: str | StructuredAnswerResponse = local_answer or self.no_result_answer_text

        if (
            self._llm_generation_enabled(provider_candidates=provider_candidates)
            and query_text is not None
            and tenant_id is not None
        ):
            context_str = self._build_prompt_context(ranked[:MAX_PROMPT_CONTEXT_CHUNKS])
            estimated_input_tokens = self._estimate_tokens(
                self._build_llm_messages(
                    query_text,
                    context_str,
                    previous_messages,
                    query_type,
                )[
                    0
                ]["content"]
                + context_str
                + query_text
            )

            if not self._allow_llm_usage(
                tenant_id=tenant_id,
                estimated_input_tokens=estimated_input_tokens,
                provider_candidates=provider_candidates,
            ):
                logger.info(
                    "LLM usage denied by budget/rate guard.",
                    extra={"tenant_id": str(tenant_id)},
                )
                return AnswerResult(
                    answer=answer,
                    confidence=round(confidence, 6),
                    citations=citations,
                    usage={},
                )

            if self._llm_is_circuit_open():
                logger.info("LLM circuit open; using fallback answer.")
                return AnswerResult(
                    answer=answer,
                    confidence=round(confidence, 6),
                    citations=citations,
                    usage={},
                    fallback_used=True,
                )

            candidates = provider_candidates or [self._env_provider_candidate()]
            last_retryable = False
            for index, candidate in enumerate(candidates):
                try:
                    content, usage = self._call_llm_with_retry(
                        query_text=query_text,
                        context=context_str,
                        previous_messages=previous_messages,
                        query_type=query_type,
                        provider_override=candidate,
                    )
                    structured = self._try_parse_structured_answer(content)
                    resolved_answer: str | StructuredAnswerResponse
                    if structured is not None:
                        structured.confidence_score = round(confidence, 6)
                        resolved_answer = structured
                    else:
                        fallback_structured = StructuredAnswerResponse.fallback(content)
                        fallback_structured.confidence_score = round(confidence, 6)
                        resolved_answer = fallback_structured
                    self._record_llm_success()
                    return AnswerResult(
                        answer=resolved_answer,
                        confidence=round(confidence, 6),
                        citations=citations,
                        usage=usage,
                        provider_type=candidate.provider_type,
                        model_name=candidate.model_name,
                        provider_source=candidate.source,
                        fallback_used=index > 0,
                    )
                except RetryableLlmError:
                    last_retryable = True
                    continue
                except NonRetryableLlmError:
                    logger.info("Non-retryable LLM failure; trying next provider candidate if any.")
                    continue
            if last_retryable:
                self._record_llm_failure()

        if isinstance(answer, StructuredAnswerResponse):
            answer.confidence_score = round(confidence, 6)

        return AnswerResult(
            answer=answer,
            confidence=round(confidence, 6),
            citations=citations,
            usage={},
            fallback_used=False,
        )

    def generate_followups(
        self,
        *,
        query_text: str,
        answer_text: str,
        tenant_id: UUID,
        previous_messages: list[dict[str, str]] | None = None,
        provider_candidates: list[ProviderSelectionCandidate] | None = None,
        retrieved_chunks: list[Any] | None = None,
    ) -> list[str]:
        if _CASUAL_GREETING_QUERY_RE.match(query_text or "") and not retrieved_chunks:
            return []
        structured = self._try_parse_structured_answer(answer_text)
        if structured is not None and structured.follow_up_suggestions:
            sanitized = self._sanitize_followup_candidates(
                structured.follow_up_suggestions, query_text=query_text
            )
            if sanitized:
                return sanitized
        extracted = self._extract_markdown_suggestions(answer_text)
        if not extracted:
            extracted = self._extract_followups_from_text(answer_text)
        if extracted:
            sanitized = self._sanitize_followup_candidates(extracted, query_text=query_text)
            if sanitized:
                return sanitized
        if retrieved_chunks:
            grounded = self._grounded_followups_from_chunks(
                query_text=query_text, retrieved_chunks=retrieved_chunks
            )
            if grounded:
                return grounded
        if _CASUAL_GREETING_QUERY_RE.match(query_text or ""):
            return []
        return self._fallback_followups(query_text=query_text, answer_text=answer_text)

    @staticmethod
    def _grounded_followups_from_chunks(
        *,
        query_text: str,
        retrieved_chunks: list[Any],
    ) -> list[str]:
        candidates: list[str] = []
        seen_docs: list[str] = []
        seen_sections: set[str] = set()

        for chunk in retrieved_chunks[:8]:
            filename = str(getattr(chunk, "filename", "") or "").strip()
            section = str(getattr(chunk, "section_header", "") or "").strip()
            page = getattr(chunk, "page_number", None)
            if filename and filename not in seen_docs:
                seen_docs.append(filename)
            if section and section not in seen_sections and filename:
                seen_sections.add(section)
                candidates.append(f"What are the key details in {filename} under '{section}'?")
            elif filename and isinstance(page, int) and page > 0 and len(candidates) < 2:
                candidates.append(
                    f"Show the exact supporting evidence from {filename} (page {page})."
                )

        if len(seen_docs) >= 2:
            candidates.append(f"Compare the findings between {seen_docs[0]} and {seen_docs[1]}.")
        elif seen_docs:
            candidates.append(f"What additional metrics or dates appear in {seen_docs[0]}?")

        sanitized = _answer_service()._sanitize_followup_candidates(
            candidates, query_text=query_text
        )
        return sanitized[:3]

    @staticmethod
    def _extract_followups_from_text(content: str) -> list[str]:
        items: list[str] = []
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            line = re.sub(r"^[-*]\s+", "", line)
            line = re.sub(r"^\d+[.)]\s+", "", line)
            if len(line) < 8:
                continue
            if not line.endswith("?"):
                continue
            items.append(line)
            if len(items) == 3:
                break
        return items

    @staticmethod
    def _fallback_followups(*, query_text: str, answer_text: str) -> list[str]:
        answer = answer_text.strip()
        subject = _answer_service()._followup_subject_from_query(query_text)
        if _answer_service()._looks_like_syntax_or_diagram_issue(query_text, answer_text):
            suggestions = [
                "Can you show the corrected version step by step?",
                "What is the exact syntax error causing this failure?",
                "Can you explain the fix in simpler terms?",
            ]
        else:
            suggestions = [
                (
                    f"Can you explain {subject} in more detail?"
                    if subject
                    else "Can you explain this more clearly?"
                ),
                "What is the most important takeaway here?",
                "Can you show the exact evidence from the documents?",
            ]
        if answer:
            lowered = answer.lower()
            if "compare" in lowered or "difference" in lowered:
                suggestions[1] = "Can you compare the main differences more clearly?"
            elif "step" in lowered or "process" in lowered:
                suggestions[1] = "Can you break this down step by step?"
            elif "summary" in lowered or "overview" in lowered:
                suggestions[1] = "Can you expand the summary with more detail?"
        return FollowupSuggestions(follow_ups=suggestions).follow_ups

    @staticmethod
    def _followup_subject_from_query(query_text: str) -> str | None:
        query = re.sub(r"\s+", " ", query_text.strip())
        query = query.strip("`\"'").rstrip("?.! ")
        if not query:
            return None
        if len(query) > 80 or "\n" in query_text or _FOLLOWUP_NOISY_QUERY_RE.search(query):
            return None

        subject = _FOLLOWUP_DIRECTIVE_PREFIX_RE.sub("", query).strip()
        subject = re.sub(r"^(?:me\s+)?(?:the\s+)?", "", subject, flags=re.IGNORECASE)
        subject = subject[:1].lower() + subject[1:] if subject else ""
        word_count = len(subject.split())
        if not subject or word_count < 2 or word_count > 10:
            return None
        return subject

    @staticmethod
    def _looks_like_syntax_or_diagram_issue(query_text: str, answer_text: str) -> bool:
        haystack = f"{query_text}\n{answer_text}".lower()
        return any(
            token in haystack
            for token in (
                "parse error",
                "syntax error",
                "mermaid",
                "diagram",
                "flowchart",
                "graph lr",
                "graph td",
                "expecting",
            )
        )

    @staticmethod
    def _sanitize_followup_candidates(items: list[str], *, query_text: str) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()

        for item in items:
            normalized = " ".join(item.split()).strip()
            if not normalized:
                continue
            if len(normalized) > 160:
                continue
            if _answer_service()._should_drop_followup_candidate(normalized, query_text=query_text):
                continue

            dedupe_key = normalized.casefold()
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            cleaned.append(normalized)
            if len(cleaned) == 3:
                break

        return FollowupSuggestions(follow_ups=cleaned).follow_ups

    @staticmethod
    def _should_drop_followup_candidate(item: str, *, query_text: str) -> bool:
        if _FOLLOWUP_NOISY_QUERY_RE.search(item) or _FOLLOWUP_ASSISTANT_GREETING_RE.search(item):
            return True

        query = " ".join(query_text.split()).strip().casefold()
        if not query:
            return False

        core = _answer_service()._followup_core_text(item)
        if len(core) >= 24 and core in query:
            return True

        return False

    @staticmethod
    def _followup_core_text(item: str) -> str:
        normalized = item.strip().casefold()
        patterns = (
            (
                r"^can you explain\s+(.+?)\s+in more detail\?$",
                1,
            ),
            (
                r"^can you explain\s+(.+?)\s+more clearly\?$",
                1,
            ),
            (
                r"^can you show\s+(.+?)\??$",
                1,
            ),
            (
                r"^can you fix\s+(.+?)\??$",
                1,
            ),
        )
        for pattern, group in patterns:
            match = re.match(pattern, normalized)
            if match:
                return match.group(group).strip()
        return normalized

    def stream_synthesize(
        self,
        *,
        retrieved_chunks: list[RetrievedChunk],
        query_text: str | None = None,
        tenant_id: UUID | None = None,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_candidates: list[ProviderSelectionCandidate] | None = None,
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> Iterator[str]:
        """
        Compatibility path:
        yields plain text chunks only, suitable for older consumers.
        """
        for event in self.stream_synthesize_events(
            retrieved_chunks=retrieved_chunks,
            query_text=query_text,
            tenant_id=tenant_id,
            previous_messages=previous_messages,
            query_type=query_type,
            provider_candidates=provider_candidates,
            response_directive=response_directive,
            temperature_override=temperature_override,
            thinking_enabled=thinking_enabled,
        ):
            if event.event == STREAM_EVENT_DELTA:
                text = str(event.data.get("text", ""))
                if text:
                    yield text

    def stream_synthesize_events(
        self,
        *,
        retrieved_chunks: list[RetrievedChunk],
        query_text: str | None = None,
        tenant_id: UUID | None = None,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_candidates: list[ProviderSelectionCandidate] | None = None,
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
    ) -> Iterator[StreamEvent]:
        """
        Rich streaming path:
        emits structured events for premium chat UIs / SSE adapters.
        """
        ranked = self._rank_chunks(retrieved_chunks)

        if (
            not self._llm_generation_enabled(provider_candidates=provider_candidates)
            or query_text is None
            or tenant_id is None
        ):
            yield StreamEvent(
                event=STREAM_EVENT_ERROR,
                data=self._build_provider_failure_event_data(
                    code="STREAM_LLM_UNAVAILABLE",
                    message="No chat model is configured for live answers.",
                    provider_candidate=None,
                    fallback_used=False,
                    reason="chat generation is disabled or unavailable",
                ),
            )
            return

        if self._llm_is_circuit_open():
            logger.info("LLM circuit open during streaming.")
            fallback_text = self._build_local_fallback_answer(ranked) or self.no_result_answer_text
            yield from self._emit_buffered_text_with_events(fallback_text, query_type)
            return

        context_str = self._build_prompt_context(ranked[:MAX_PROMPT_CONTEXT_CHUNKS])
        estimated_input_tokens = self._estimate_tokens(
            self._build_llm_messages(
                query_text,
                context_str,
                previous_messages,
                query_type,
                structured_output=False,
                response_directive=response_directive,
            )[0]["content"]
            + context_str
            + query_text
        )

        if not self._allow_llm_usage(
            tenant_id=tenant_id,
            estimated_input_tokens=estimated_input_tokens,
            provider_candidates=provider_candidates,
        ):
            logger.info(
                "Streaming LLM usage denied by budget/rate guard.",
                extra={"tenant_id": str(tenant_id)},
            )
            fallback_text = self._build_local_fallback_answer(ranked) or self.no_result_answer_text
            yield from self._emit_buffered_text_with_events(fallback_text, query_type)
            return

        candidates = provider_candidates or [self._env_provider_candidate()]
        failed_candidate: ProviderSelectionCandidate | None = None
        try:
            full_text = ""
            for candidate in candidates:
                emitted_any = False
                try:
                    for chunk in self._stream_provider_text(
                        query_text=query_text,
                        context=context_str,
                        previous_messages=previous_messages,
                        query_type=query_type,
                        provider_override=candidate,
                        structured_output=False,
                        response_directive=response_directive,
                        temperature_override=temperature_override,
                        thinking_enabled=thinking_enabled,
                    ):
                        if chunk:
                            emitted_any = True
                            full_text += chunk
                            yield StreamEvent(event=STREAM_EVENT_DELTA, data={"text": chunk})
                    break
                except (RetryableLlmError, NonRetryableLlmError):
                    failed_candidate = candidate
                    if emitted_any or candidate is candidates[-1]:
                        raise
                    continue

            if not full_text.strip():
                yield StreamEvent(
                    event=STREAM_EVENT_ERROR,
                    data=self._build_provider_failure_event_data(
                        code="STREAM_EMPTY_PROVIDER_RESPONSE",
                        message="The chat model did not return an answer.",
                        provider_candidate=failed_candidate,
                        fallback_used=False,
                        reason="provider returned an empty streamed response",
                    ),
                )
                return

            self._record_llm_success()
            yield from self._emit_post_stream_events(full_text, query_type, emit_done=True)
        except RetryableLlmError as exc:
            self._record_llm_failure()
            yield StreamEvent(
                event=STREAM_EVENT_ERROR,
                data=self._build_provider_failure_event_data(
                    code="STREAM_RETRYABLE_FAILURE",
                    message="Streaming interrupted; using fallback answer.",
                    provider_candidate=failed_candidate,
                    fallback_used=False,
                    reason=str(exc),
                ),
            )
        except NonRetryableLlmError as exc:
            yield StreamEvent(
                event=STREAM_EVENT_ERROR,
                data=self._build_provider_failure_event_data(
                    code="STREAM_PROVIDER_FAILURE",
                    message="The chat model failed to answer. Check the provider and selected model.",
                    provider_candidate=failed_candidate,
                    fallback_used=False,
                    reason=str(exc),
                ),
            )

    async def stream_synthesize_events_async(
        self,
        *,
        retrieved_chunks: list[RetrievedChunk],
        query_text: str | None = None,
        tenant_id: UUID | None = None,
        previous_messages: list[dict[str, str]] | None = None,
        query_type: QueryType = QueryType.FACTUAL,
        provider_candidates: list[ProviderSelectionCandidate] | None = None,
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
        agentic_messages: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """
        Async rich streaming path used by the FastAPI SSE runtime.
        Emits text deltas immediately and progressively surfaces structured blocks
        as soon as they can be derived from the accumulated content.
        """
        ranked = self._rank_chunks(retrieved_chunks)

        if (
            not self._llm_generation_enabled(provider_candidates=provider_candidates)
            or query_text is None
            or tenant_id is None
        ):
            yield StreamEvent(
                event=STREAM_EVENT_ERROR,
                data=self._build_provider_failure_event_data(
                    code="STREAM_LLM_UNAVAILABLE",
                    message="No chat model is configured for live answers.",
                    provider_candidate=None,
                    fallback_used=False,
                    reason="chat generation is disabled or unavailable",
                ),
            )
            return

        if self._llm_is_circuit_open():
            logger.info("LLM circuit open during async streaming.")
            fallback_text = self._build_local_fallback_answer(ranked) or self.no_result_answer_text
            for event in self._emit_buffered_text_with_events(fallback_text, query_type):
                yield event
            return

        context_str = self._build_prompt_context(ranked[:MAX_PROMPT_CONTEXT_CHUNKS])
        provider_usage: dict[str, int] = {}
        estimated_input_tokens = self._estimate_tokens(
            self._build_llm_messages(
                query_text,
                context_str,
                previous_messages,
                query_type,
                structured_output=False,
                response_directive=response_directive,
            )[0]["content"]
            + context_str
            + query_text
        )

        if not self._allow_llm_usage(
            tenant_id=tenant_id,
            estimated_input_tokens=estimated_input_tokens,
            provider_candidates=provider_candidates,
        ):
            logger.info(
                "Async streaming LLM usage denied by budget/rate guard.",
                extra={"tenant_id": str(tenant_id)},
            )
            fallback_text = self._build_local_fallback_answer(ranked) or self.no_result_answer_text
            for event in self._emit_buffered_text_with_events(fallback_text, query_type):
                yield event
            return

        emitted_payloads: dict[str, dict[str, str]] = {
            "table": {},
            "chart": {},
            "diagram": {},
            "card": {},
        }

        try:
            full_text = ""
            candidates = provider_candidates or [self._env_provider_candidate()]
            failed_candidate: ProviderSelectionCandidate | None = None
            for candidate in candidates:
                emitted_any = False
                try:
                    async for provider_event in self._astream_provider_events(
                        query_text=query_text,
                        context=context_str,
                        previous_messages=previous_messages,
                        query_type=query_type,
                        provider_override=candidate,
                        structured_output=False,
                        response_directive=response_directive,
                        temperature_override=temperature_override,
                        thinking_enabled=thinking_enabled,
                        agentic_messages=agentic_messages,
                    ):
                        event_type = str(provider_event.get("type", "delta"))
                        if event_type == "usage":
                            raw_usage = provider_event.get("usage")
                            if isinstance(raw_usage, dict):
                                provider_usage.update(
                                    {
                                        str(key): int(value)
                                        for key, value in raw_usage.items()
                                        if isinstance(value, int | float)
                                    }
                                )
                            continue
                        chunk = str(provider_event.get("text", ""))
                        if not chunk:
                            continue

                        emitted_any = True
                        if event_type == "thinking":
                            yield StreamEvent(
                                event=STREAM_EVENT_THINKING,
                                data={"text": chunk},
                            )
                            continue
                        full_text += chunk

                        yield StreamEvent(event=STREAM_EVENT_DELTA, data={"text": chunk})

                        for event in self._emit_progressive_rich_events(
                            full_text=full_text,
                            emitted_payloads=emitted_payloads,
                        ):
                            yield event
                    break
                except (RetryableLlmError, NonRetryableLlmError):
                    failed_candidate = candidate
                    if emitted_any or candidate is candidates[-1]:
                        raise
                    continue

            if not full_text.strip():
                yield StreamEvent(
                    event=STREAM_EVENT_ERROR,
                    data=self._build_provider_failure_event_data(
                        code="STREAM_EMPTY_PROVIDER_RESPONSE",
                        message="The chat model did not return an answer.",
                        provider_candidate=failed_candidate,
                        fallback_used=False,
                        reason="provider returned an empty streamed response",
                    ),
                )
                return

            if provider_usage:
                yield StreamEvent(event="usage", data=provider_usage)
            self._record_llm_success()
            for event in self._emit_post_stream_events(
                full_text,
                query_type,
                emit_done=True,
                emitted_payloads=emitted_payloads,
            ):
                yield event
        except RetryableLlmError as exc:
            self._record_llm_failure()
            yield StreamEvent(
                event=STREAM_EVENT_ERROR,
                data=self._build_provider_failure_event_data(
                    code="STREAM_RETRYABLE_FAILURE",
                    message="Streaming was interrupted before the chat model finished answering.",
                    provider_candidate=failed_candidate,
                    fallback_used=False,
                    reason=str(exc),
                ),
            )
        except NonRetryableLlmError as exc:
            yield StreamEvent(
                event=STREAM_EVENT_ERROR,
                data=self._build_provider_failure_event_data(
                    code="STREAM_PROVIDER_FAILURE",
                    message="The chat model failed to answer. Check the provider and selected model.",
                    provider_candidate=failed_candidate,
                    fallback_used=False,
                    reason=str(exc),
                ),
            )


def _answer_service() -> Any:
    from app.query.services.synthesis.answer_service import AnswerService

    return AnswerService
