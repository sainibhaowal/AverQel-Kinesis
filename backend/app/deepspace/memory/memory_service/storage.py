from __future__ import annotations

from typing import Literal

from .shared import (
    MAX_AUTO_MEMORY_CANDIDATES,
    MEMORY_DECAY_HALF_LIFE_DAYS,
    MEMORY_SCHEMA_VERSION,
    MEMORY_STATUS_ACTIVE,
    MEMORY_STATUS_PENDING,
    SESSION_MEMORY_RETENTION_DAYS,
    UTC,
    AgentMemory,
    AgentMemoryPreferences,
    Any,
    EmbeddingService,
    StorageLifecycleService,
    StorageQuotaService,
    and_,
    case,
    datetime,
    get_settings,
    hashlib,
    json,
    math,
    or_,
    re,
    select,
)  # noqa: F401


class MemoryServiceStorageMixin:
    """Storage mixin for _memory_service_cls()."""

    @staticmethod
    def _normalize_owner_id(value: Any) -> str:
        return str(value)

    @staticmethod
    def _memory_to_dict(memory: AgentMemory) -> dict[str, Any]:
        return {
            "id": str(memory.id),
            "key": memory.key,
            "value": memory.value,
            "scope": memory.scope,
            "tags": list(memory.tags or []),
            "importance_score": float(memory.importance_score or 0.0),
            "confidence_score": float(memory.confidence_score or 0.0),
            "status": str(memory.status or MEMORY_STATUS_ACTIVE),
            "source": memory.source,
            "conversation_id": memory.conversation_id,
            "expires_at": memory.expires_at.isoformat() if memory.expires_at else None,
            "access_count": int(memory.access_count or 0),
            "last_accessed_at": (
                memory.last_accessed_at.isoformat() if memory.last_accessed_at else None
            ),
            "metadata": dict(memory.metadata_json or {}),
            "embedding_provider": memory.embedding_provider,
            "embedding_model": memory.embedding_model,
            "embedding_version": memory.embedding_version,
            "pgvector_ready": memory.embedding_vector is not None,
            "decay_score": None,
            "created_at": memory.created_at.isoformat() if memory.created_at else None,
            "updated_at": memory.updated_at.isoformat() if memory.updated_at else None,
        }

    @staticmethod
    def _active_memory_clause(*, now: datetime | None = None):
        now = now or datetime.now(UTC)
        return and_(
            AgentMemory.status == MEMORY_STATUS_ACTIVE,
            or_(AgentMemory.expires_at.is_(None), AgentMemory.expires_at > now),
        )

    @staticmethod
    def _accessible_memory_clause(*, user_id: str, conversation_id: str | None = None):
        user_scopes = AgentMemory.scope.in_(("user", "session"))
        user_owned = and_(AgentMemory.user_id == user_id, user_scopes)
        if conversation_id is not None:
            user_owned = and_(
                user_owned,
                or_(
                    AgentMemory.scope != "session",
                    AgentMemory.conversation_id == str(conversation_id),
                ),
            )
        return or_(user_owned, AgentMemory.scope == "global")

    @staticmethod
    def _preferences_to_dict(preferences: AgentMemoryPreferences) -> dict[str, bool]:
        return {
            "automatic_capture_enabled": bool(preferences.automatic_capture_enabled),
            "review_inferred_memories": bool(preferences.review_inferred_memories),
            "memory_retrieval_enabled": bool(preferences.memory_retrieval_enabled),
        }

    @staticmethod
    def _tokenize(value: str) -> set[str]:
        return {token for token in re.findall(r"[a-z0-9][a-z0-9_\-]{1,}", value.lower()) if token}

    @staticmethod
    def _normalize_scope(scope: str | None) -> str:
        normalized = str(scope or "user").strip().lower()
        if normalized in {"global", "shared"}:
            return "global"
        if normalized in {"session", "temporary"}:
            return "session"
        if normalized in {"persistent", "user", ""}:
            return "user"
        return "user"

    @staticmethod
    def _scope_priority_clause():
        return case(
            (AgentMemory.scope == "session", 0),
            (AgentMemory.scope == "user", 1),
            (AgentMemory.scope == "global", 2),
            else_=3,
        ).asc()

    @staticmethod
    def _scope_priority_value(scope: str | None) -> int:
        return {
            "session": 0,
            "user": 1,
            "global": 2,
        }.get(str(scope or "user"), 3)

    @staticmethod
    def _content_hash(*, key: str, value: str, scope: str) -> str:
        normalized = "\n".join([key.strip().lower(), value.strip(), scope.strip().lower()])
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @staticmethod
    def _cosine_similarity(left: list[float] | None, right: list[float] | None) -> float:
        if not left or not right or len(left) != len(right):
            return 0.0
        dot = sum(a * b for a, b in zip(left, right, strict=False))
        left_norm = math.sqrt(sum(a * a for a in left))
        right_norm = math.sqrt(sum(b * b for b in right))
        if left_norm == 0 or right_norm == 0:
            return 0.0
        return max(0.0, min(1.0, dot / (left_norm * right_norm)))

    @staticmethod
    def _freshness_score(memory: AgentMemory, *, now: datetime) -> float:
        timestamp = memory.updated_at or memory.created_at
        if timestamp is None:
            return 0.5
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        age_days = max(0.0, (now - timestamp).total_seconds() / 86400)
        return math.exp(-math.log(2) * age_days / MEMORY_DECAY_HALF_LIFE_DAYS)

    @staticmethod
    def _decay_score(memory: AgentMemory, *, now: datetime) -> float:
        freshness = _memory_service_cls()._freshness_score(memory, now=now)
        return max(0.0, min(1.0, 1.0 - freshness))

    @staticmethod
    def _activity_timestamp(memory: AgentMemory) -> datetime | None:
        timestamp = memory.last_accessed_at or memory.updated_at or memory.created_at
        if timestamp is None:
            return None
        if timestamp.tzinfo is None:
            return timestamp.replace(tzinfo=UTC)
        return timestamp

    @staticmethod
    def _age_days(memory: AgentMemory, *, now: datetime) -> float:
        timestamp = _memory_service_cls()._activity_timestamp(memory)
        if timestamp is None:
            return 0.0
        return max(0.0, (now - timestamp).total_seconds() / 86400)

    @staticmethod
    def _retention_window_days(memory: AgentMemory) -> int | None:
        metadata = dict(memory.metadata_json or {})
        explicit = metadata.get("retention_days")
        if isinstance(explicit, int) and explicit > 0:
            return explicit
        if str(memory.scope or "user") == "session":
            return SESSION_MEMORY_RETENTION_DAYS
        return None

    @staticmethod
    def _memory_retention_state(memory: AgentMemory, *, now: datetime) -> str:
        retention_days = _memory_service_cls()._retention_window_days(memory)
        if retention_days is None:
            return "persistent"
        return (
            "stale"
            if _memory_service_cls()._age_days(memory, now=now) > retention_days
            else "active"
        )

    @staticmethod
    def _importance_from_inputs(
        *, key: str, value: str, tags: list[str] | None, explicit: float | None
    ) -> float:
        if explicit is not None:
            return max(0.0, min(1.0, float(explicit)))
        text = f"{key} {value}".lower()
        score = 0.45
        if any(term in text for term in ("always", "never", "prefer", "important")):
            score += 0.2
        if tags and any(tag in {"preference", "identity", "workflow"} for tag in tags):
            score += 0.2
        if len(value) > 240:
            score += 0.05
        return max(0.1, min(1.0, score))

    @staticmethod
    def _dedupe_key(memory: AgentMemory) -> str:
        if memory.content_hash:
            return str(memory.content_hash)
        scope = str(memory.scope or "user")
        return hashlib.sha256(
            "\n".join([memory.key.strip().lower(), memory.value.strip(), scope]).encode("utf-8")
        ).hexdigest()

    def _related_memory_ids(
        self,
        *,
        tenant_id: str,
        user_id: str,
        key: str,
        value: str,
        tags: list[str] | None,
    ) -> list[str]:
        """Build small tenant-scoped graph links using safe lexical overlap."""
        current_tokens = self._tokenize(f"{key} {value} {' '.join(tags or [])}")
        if not current_tokens:
            return []
        rows = (
            self.db.execute(
                select(AgentMemory)
                .where(
                    AgentMemory.tenant_id == tenant_id,
                    AgentMemory.user_id == user_id,
                    AgentMemory.scope == "user",
                    AgentMemory.status.in_((MEMORY_STATUS_ACTIVE, MEMORY_STATUS_PENDING)),
                )
                .order_by(AgentMemory.updated_at.desc())
                .limit(64)
            )
            .scalars()
            .all()
        )
        ranked: list[tuple[float, AgentMemory]] = []
        for memory in rows:
            metadata = dict(memory.metadata_json or {})
            other_tokens = self._tokenize(
                f"{memory.key} {memory.value} {' '.join(memory.tags or [])} "
                f"{' '.join(str(item) for item in metadata.get('entities', []))}"
            )
            overlap = len(current_tokens & other_tokens)
            if overlap:
                ranked.append((overlap / max(1, len(current_tokens)), memory))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [str(memory.id) for _score, memory in ranked[:8]]

    def _embed_text(
        self,
        text: str,
        *,
        tenant_id: str,
        user_id: str,
        input_type: Literal["query", "passage"] = "passage",
    ) -> tuple[list[float], dict[str, Any]]:
        settings = self.settings or get_settings()
        service = EmbeddingService(settings, self.db)
        result = service.embed_many_with_metadata(
            [text],
            tenant_id=self._uuid_or_none(tenant_id),
            actor_user_id=self._uuid_or_none(user_id),
            input_type=input_type,
        )
        vector = result.vectors[0]
        metadata = result.metadata
        return vector, {
            "provider": metadata.provider,
            "model": metadata.model,
            "fallback_used": metadata.fallback_used,
            "failure_code": metadata.failure_code,
        }

    @staticmethod
    def _uuid_or_none(value: str) -> Any | None:
        import uuid

        try:
            return uuid.UUID(str(value))
        except (TypeError, ValueError):
            return None

    def _touch_lifecycle_source(
        self,
        *,
        tenant_id: str,
        user_id: str,
        source_type: str,
        source_id: str,
        activity_kind: str,
        dependency_group_id: str | None = None,
    ) -> None:
        """Write only retention identity metadata for a successful memory/task mutation."""
        tenant_uuid = self._uuid_or_none(tenant_id)
        if tenant_uuid is None:
            # Legacy non-UUID test/storage identities remain conservatively
            # outside automatic lifecycle archive rather than being guessed.
            return
        StorageLifecycleService(self.db).touch_source(
            tenant_id=tenant_uuid,
            category="queues" if source_type == "agent_todo" else "memory",
            source_type=source_type,
            source_id=source_id,
            owner_user_id=self._uuid_or_none(user_id),
            dependency_group_id=dependency_group_id,
            activity_kind=activity_kind,
        )

    def _ensure_storage_capacity(
        self,
        *,
        tenant_id: str,
        user_id: str,
        additional_bytes: int,
        replacing_bytes: int = 0,
    ) -> None:
        tenant_uuid = self._uuid_or_none(tenant_id)
        if tenant_uuid is None:
            return
        StorageQuotaService(self.db).ensure_capacity(
            tenant_id=tenant_uuid,
            user_id=self._uuid_or_none(user_id),
            additional_bytes=additional_bytes,
            replacing_bytes=replacing_bytes,
        )

    async def get_preferences(self, *, tenant_id: str, user_id: str) -> dict[str, bool]:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        preferences = self.db.execute(
            select(AgentMemoryPreferences).where(
                AgentMemoryPreferences.tenant_id == tenant_id,
                AgentMemoryPreferences.user_id == user_id,
            )
        ).scalar_one_or_none()
        if preferences is None:
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=3,
            )
            preferences = AgentMemoryPreferences(tenant_id=tenant_id, user_id=user_id)
            self.db.add(preferences)
            self.db.flush()
            self._touch_lifecycle_source(
                tenant_id=tenant_id,
                user_id=user_id,
                source_type="memory_preferences",
                source_id=str(preferences.id),
                activity_kind="memory_preferences_created",
            )
            self.db.commit()
        return self._preferences_to_dict(preferences)

    async def update_preferences(
        self,
        *,
        tenant_id: str,
        user_id: str,
        automatic_capture_enabled: bool | None = None,
        review_inferred_memories: bool | None = None,
        memory_retrieval_enabled: bool | None = None,
    ) -> dict[str, bool]:
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        preferences = self.db.execute(
            select(AgentMemoryPreferences).where(
                AgentMemoryPreferences.tenant_id == tenant_id,
                AgentMemoryPreferences.user_id == user_id,
            )
        ).scalar_one_or_none()
        if preferences is None:
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=3,
            )
            preferences = AgentMemoryPreferences(tenant_id=tenant_id, user_id=user_id)
            self.db.add(preferences)
        if automatic_capture_enabled is not None:
            preferences.automatic_capture_enabled = bool(automatic_capture_enabled)
        if review_inferred_memories is not None:
            preferences.review_inferred_memories = bool(review_inferred_memories)
        if memory_retrieval_enabled is not None:
            preferences.memory_retrieval_enabled = bool(memory_retrieval_enabled)
        preferences.updated_at = datetime.now(UTC)
        self.db.flush()
        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_type="memory_preferences",
            source_id=str(preferences.id),
            activity_kind="memory_preferences_updated",
        )
        self.db.commit()
        return self._preferences_to_dict(preferences)

    @staticmethod
    def _is_sensitive_candidate(value: str) -> bool:
        lowered = value.lower()
        blocked_terms = (
            "password",
            "api key",
            "access token",
            "refresh token",
            "secret key",
            "private key",
            "credential",
            "credit card",
            "social security",
            "medical",
            "diagnosis",
            "health condition",
        )
        return any(term in lowered for term in blocked_terms)

    @staticmethod
    def _slug(value: str, *, fallback: str = "memory") -> str:
        words = re.findall(r"[a-z0-9]+", value.lower())
        return "_".join(words[:8])[:80] or fallback

    @classmethod
    def _structured_candidate(
        cls,
        *,
        key: str,
        value: str,
        memory_type: str,
        predicate: str,
        confidence: float,
        tags: list[str],
        explicit: bool,
        subject: str = "user",
    ) -> dict[str, Any] | None:
        normalized_value = " ".join(value.strip().split())
        if len(normalized_value) < 8 or len(normalized_value) > 1000:
            return None
        if cls._is_sensitive_candidate(normalized_value):
            return None
        entity_tokens = [
            token
            for token in sorted(cls._tokenize(normalized_value))
            if token not in {"prefer", "always", "never", "remember", "please"}
        ][:16]
        return {
            "key": key[:120],
            "value": normalized_value,
            "tags": sorted({*tags, memory_type, "explicit" if explicit else "inferred"}),
            "confidence": max(0.0, min(1.0, confidence)),
            "importance": 0.9 if explicit else 0.65,
            "explicit": explicit,
            "metadata": {
                "schema": MEMORY_SCHEMA_VERSION,
                "memory_type": memory_type,
                "subject": subject,
                "predicate": predicate,
                "object": normalized_value,
                "entities": entity_tokens,
                "temporal_scope": "persistent",
                "capture_mode": "explicit" if explicit else "automatic",
                "source_message": ("explicit_user_request" if explicit else "latest_user_turn"),
            },
        }

    @staticmethod
    def _strip_code_and_logs(text: str) -> str:
        """Remove fenced code blocks, stack traces, and inline code before salience checks."""
        raw = str(text or "")
        without_fences = re.sub(r"```[\s\S]*?```", " ", raw)
        without_inline = re.sub(r"`[^`]{2,}`", " ", without_fences)
        kept_lines: list[str] = []
        for line in without_inline.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(
                r'^(?:Traceback \(most recent call last\)|File ".*", line \d+|at\s+\S+\(.*\)|[A-Z][A-Za-z0-9_]*Error:|\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2})',
                stripped,
            ):
                continue
            kept_lines.append(stripped)
        return " ".join(" ".join(kept_lines).split())

    @classmethod
    def _salience_pre_gate(cls, prompt: str) -> tuple[bool, bool, str]:
        """Stage 1 zero-cost gate: decide whether a turn may contain a rare durable memory."""
        raw = str(prompt or "").strip()
        cleaned = cls._strip_code_and_logs(raw)
        if len(cleaned) < 12:
            return False, False, cleaned

        is_explicit = bool(
            re.search(
                r"\b(?:please\s+)?(?:remember\b|keep\s+in\s+mind\b|don'?t\s+forget\b|for\s+(?:next|future)\s+(?:time|reference)\b|save\s+this\s+to\s+memory\b)",
                cleaned,
                flags=re.IGNORECASE,
            )
        )
        if is_explicit:
            return True, True, cleaned

        # Reject turns dominated by pasted code/logs or short confirmations.
        if len(raw) > 80 and len(cleaned) < 0.35 * len(raw):
            return False, False, cleaned
        if re.fullmatch(
            r"(?:ok|okay|yes|no|sure|thanks|thank you|got it|sounds good|fix this|try again|continue|go ahead)[.!?\s]*",
            cleaned,
            flags=re.IGNORECASE,
        ):
            return False, False, cleaned

        # Trigger on deterministic structured facts/preferences, boundary corrections,
        # or rare conceptual/skill/personal-knowledge/idea signals.
        if cls._candidates_from_prompt(cleaned):
            return True, False, cleaned

        correction_or_rule = re.search(
            r"\b(?:actually\s+we|no,\s*never|always\s+use|never\s+use|from\s+now\s+on|in\s+my\s+workflow)\b",
            cleaned,
            flags=re.IGNORECASE,
        )
        if correction_or_rule:
            return True, False, cleaned

        insight_signal = re.search(
            r"\b(?:my\s+rule|lesson\s+learned|insight|principle|mental\s+model|technique|skill|idea\s*:|concept\s*:|the\s+real\s+reason|instead\s+of\s+.+\s+we\s+should|my\s+background|my\s+experience|i\s+specialize|critical\s+thinking)\b",
            cleaned,
            flags=re.IGNORECASE,
        )
        if insight_signal and len(cleaned) >= 24:
            return True, False, cleaned

        return False, False, cleaned

    @staticmethod
    def build_salience_judge_messages(
        cleaned_prompt: str, assistant_answer: str = ""
    ) -> list[dict[str, str]]:
        """Stage 2 prompt: judge whether the turn contains a rare, durable memory."""
        system_prompt = (
            "You are the DeepSpace Memory Salience Judge. Memories are RARE and HIGH-PRECISION.\n"
            "Evaluate whether the user turn contains a genuinely durable insight worth remembering across future chats.\n"
            "Pass ALL 4 tests before emitting an item:\n"
            "1. Cross-Session Longevity: Will this still matter 30+ days from now in a brand-new conversation?\n"
            "2. Specificity & Rarity: Is it a specific skill/method, critical-thinking rule, original idea, personal knowledge, lasting preference, or key project decision?\n"
            "3. Distilled Form: Express as 1-2 crisp, self-contained sentences. NEVER store raw code, stack traces, one-off bug fixes, or temporary tasks.\n"
            "4. Salience >= 0.80: Average of durability, specificity, actionability, and novelty must be >= 0.80.\n\n"
            'Return ONLY valid JSON: {"memories": [{"key": "snake_case_key", "value": "...", '
            '"memory_type": "skill_method|critical_thinking|original_idea|personal_knowledge|preference|project_decision", '
            '"tags": ["..."], "salience": 0.0-1.0}]}.\n'
            'If nothing qualifies, return {"memories": []}.'
        )
        trimmed_answer = " ".join(str(assistant_answer or "").split())[:500]
        user_content = f"User turn (code/logs stripped):\n{cleaned_prompt[:1500]}"
        if trimmed_answer:
            user_content += f"\n\nAssistant outcome summary:\n{trimmed_answer}"
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

    @classmethod
    def parse_salience_judge_response(
        cls, raw_text: str, *, explicit: bool = False
    ) -> list[dict[str, Any]] | None:
        """Parse Stage 2 JSON response; return None if unparseable so caller can fall back."""
        text = str(raw_text or "").strip()
        if not text:
            return None
        fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
        if fenced:
            text = fenced.group(1).strip()
        try:
            parsed = json.loads(text)
        except Exception:
            brace = re.search(r"\{[\s\S]*\}", text)
            if not brace:
                return None
            try:
                parsed = json.loads(brace.group(0))
            except Exception:
                return None

        items = parsed.get("memories") if isinstance(parsed, dict) else parsed
        if not isinstance(items, list):
            return None

        allowed_types = {
            "skill_method",
            "critical_thinking",
            "original_idea",
            "personal_knowledge",
            "preference",
            "project_decision",
        }
        results: list[dict[str, Any]] = []
        for raw_item in items[:MAX_AUTO_MEMORY_CANDIDATES]:
            if not isinstance(raw_item, dict):
                continue
            value = " ".join(str(raw_item.get("value") or "").split())[:500]
            if len(value) < 10 or cls._is_sensitive_candidate(value):
                continue
            try:
                salience = float(raw_item.get("salience", 0.0))
            except (TypeError, ValueError):
                salience = 0.0
            if not explicit and salience < 0.80:
                continue
            mem_type = str(raw_item.get("memory_type") or "personal_knowledge").strip().lower()
            if mem_type not in allowed_types:
                mem_type = "personal_knowledge"
            raw_key = str(raw_item.get("key") or "").strip()
            key = f"{mem_type}_{cls._slug(raw_key or value)}"
            raw_tags = raw_item.get("tags")
            tags = [
                str(t).strip().lower()
                for t in (raw_tags if isinstance(raw_tags, list) else [])
                if str(t).strip()
            ][:5]
            if mem_type not in tags:
                tags.insert(0, mem_type)
            results.append(
                cls._structured_candidate(
                    key=key,
                    value=value,
                    memory_type=mem_type,
                    predicate="salience_judged",
                    confidence=min(1.0, max(0.80 if not explicit else 0.90, salience)),
                    tags=tags,
                    explicit=explicit,
                )
            )
        return results

    @classmethod
    def _candidates_from_prompt(cls, prompt: str) -> list[dict[str, Any]]:
        """Extract conservative, structured durable facts from one user turn.

        This is intentionally bounded and deterministic. It never treats an ordinary
        question or transcript as memory, and it never stores sensitive credentials.
        Explicit remember requests bypass the automatic-capture preference because the
        user has given direct consent for that specific fact.
        """
        normalized = " ".join(cls._strip_code_and_logs(prompt).split())
        if len(normalized) < 8 or len(normalized) > 2000:
            return []
        candidates: list[dict[str, Any]] = []

        explicit_match = re.search(
            r"\b(?:please\s+)?(?:remember\b|save\b|keep\s+in\s+mind\b|don'?t\s+forget\b)(?:\s+this)?\s*(?:for\s+(?:next|future)\s+time)?\s*(?:that|:|-)?\s*(.+)$",
            normalized,
            flags=re.IGNORECASE,
        )
        explicit_text = explicit_match.group(1).strip() if explicit_match else ""

        fact_match = re.search(
            r"\bmy\s+([a-z][a-z0-9 _-]{1,50})\s+is\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if fact_match:
            subject_name = fact_match.group(1).strip()
            value = f"My {subject_name} is {fact_match.group(2).strip()}"
            candidates.append(
                cls._structured_candidate(
                    key=f"fact_{cls._slug(subject_name)}",
                    value=value,
                    memory_type="fact",
                    predicate="has_value",
                    confidence=0.98 if explicit_match else 0.86,
                    tags=["identity" if subject_name in {"name", "role", "job"} else "fact"],
                    explicit=bool(explicit_match),
                )
            )

        preference_match = re.search(
            r"\b(?:i|we)\s+(prefer|always|never)\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if preference_match:
            predicate = preference_match.group(1).lower()
            preference_value = f"I {predicate} {preference_match.group(2).strip()}"
            candidates.append(
                cls._structured_candidate(
                    key=f"preference_{cls._slug(preference_match.group(2))}",
                    value=preference_value,
                    memory_type="preference" if predicate == "prefer" else "workflow",
                    predicate=predicate,
                    confidence=0.98 if explicit_match else 0.88,
                    tags=["preference" if predicate == "prefer" else "workflow"],
                    explicit=bool(explicit_match),
                )
            )

        workflow_match = re.search(
            r"\b(?:for|when)\s+(.+?)\s*,?\s*(?:always|never)\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if workflow_match:
            workflow_value = (
                f"For {workflow_match.group(1).strip()}, {workflow_match.group(2).strip()}"
            )

        decision_match = re.search(
            r"\b(?:we|i)\s+(?:have\s+)?decided\s+(?:that\s+)?(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if decision_match:
            decision_text = decision_match.group(1).strip()
            candidates.append(
                cls._structured_candidate(
                    key=f"decision_{cls._slug(decision_text)}",
                    value=f"Decision: {decision_text}",
                    memory_type="decision",
                    predicate="decided",
                    confidence=0.97 if explicit_match else 0.86,
                    tags=["decision", "project_state"],
                    explicit=bool(explicit_match),
                )
            )

        commitment_match = (
            re.search(
                r"\b(?:i|we)\s+(?:will|must|need\s+to)\s+(.+)$",
                explicit_text,
                flags=re.IGNORECASE,
            )
            if explicit_match
            else None
        )
        if commitment_match:
            commitment_text = commitment_match.group(1).strip()
            candidates.append(
                cls._structured_candidate(
                    key=f"commitment_{cls._slug(commitment_text)}",
                    value=f"Commitment: {commitment_text}",
                    memory_type="commitment",
                    predicate="committed_action",
                    confidence=0.94 if explicit_match else 0.8,
                    tags=["commitment", "project_state"],
                    explicit=bool(explicit_match),
                )
            )

        goal_match = re.search(
            r"\b(?:the\s+)?(?:project\s+goal|goal|objective)\s*(?:is|:|-)?\s*(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if goal_match:
            goal_text = goal_match.group(1).strip()
            candidates.append(
                cls._structured_candidate(
                    key=f"goal_{cls._slug(goal_text)}",
                    value=f"Project goal: {goal_text}",
                    memory_type="project_goal",
                    predicate="has_goal",
                    confidence=0.96 if explicit_match else 0.84,
                    tags=["project_goal", "project_state"],
                    explicit=bool(explicit_match),
                )
            )

        artifact_match = re.search(
            r"\b(?:the\s+)?(?:important\s+)?(?:file|document|artifact|library\s+item)\s+([\w./-]{2,200})\s+(?:is|contains|tracks|refers\s+to)\s+(.+)$",
            explicit_text or normalized,
            flags=re.IGNORECASE,
        )
        if artifact_match:
            artifact_name = artifact_match.group(1).strip()
            artifact_value = artifact_match.group(2).strip()
            candidates.append(
                cls._structured_candidate(
                    key=f"artifact_{cls._slug(artifact_name)}",
                    value=f"Artifact {artifact_name}: {artifact_value}",
                    memory_type="artifact_reference",
                    predicate="references_artifact",
                    confidence=0.93 if explicit_match else 0.78,
                    tags=["artifact_reference", "project_state"],
                    explicit=bool(explicit_match),
                    subject="workspace",
                )
            )
            candidates.append(
                cls._structured_candidate(
                    key=f"workflow_{cls._slug(workflow_match.group(1))}",
                    value=workflow_value,
                    memory_type="workflow",
                    predicate="workflow_rule",
                    confidence=0.96 if explicit_match else 0.82,
                    tags=["workflow", "rule"],
                    explicit=bool(explicit_match),
                )
            )

        # An explicit request can contain a durable statement that does not match one
        # of the structured forms above. Keep it as a single general fact instead of
        # silently dropping the user's direct instruction.
        if explicit_match and not candidates and explicit_text:
            candidates.append(
                cls._structured_candidate(
                    key=f"fact_{cls._slug(explicit_text)}",
                    value=explicit_text,
                    memory_type="fact",
                    predicate="remembered_fact",
                    confidence=0.95,
                    tags=["fact"],
                    explicit=True,
                )
            )

        return [candidate for candidate in candidates if candidate][:MAX_AUTO_MEMORY_CANDIDATES]


def _memory_service_cls() -> Any:
    from app.deepspace.memory.memory_service import MemoryService

    return MemoryService
