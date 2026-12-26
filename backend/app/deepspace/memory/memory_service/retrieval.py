from __future__ import annotations

from .shared import (
    MAX_MEMORY_RETRIEVAL_ITEMS,
    MEMORY_EMBEDDING_VERSION,
    MEMORY_SCHEMA_VERSION,
    MEMORY_STATUS_ACTIVE,
    MEMORY_STATUS_ARCHIVED,
    MEMORY_STATUS_PENDING,
    SESSION_MEMORY_RETENTION_DAYS,
    UTC,
    AgentMemory,
    Any,
    Awaitable,
    Callable,
    StorageQuotaService,
    datetime,
    generate_uuid7_with_fallback,
    logger,
    select,
    timedelta,
)  # noqa: F401


class MemoryServiceRetrievalMixin:
    """Retrieval mixin for MemoryService."""

    @classmethod
    def _candidate_from_prompt(cls, prompt: str) -> tuple[str, str, list[str], float] | None:
        """Backward-compatible view of the first structured candidate."""
        candidate = cls._candidates_from_prompt(prompt)
        if not candidate:
            return None
        item = candidate[0]
        return item["key"], item["value"], item["tags"], item["confidence"]

    async def consolidate_turn(
        self,
        *,
        tenant_id: str,
        user_id: str,
        conversation_id: str,
        prompt: str,
        answer: str | None = None,
        llm_judge: Callable[[list[dict[str, str]]], Awaitable[str | None]] | None = None,
    ) -> dict[str, Any] | None:
        """Consolidate explicit or rare high-salience facts after a successful turn."""
        preferences = await self.get_preferences(tenant_id=tenant_id, user_id=user_id)
        if self._is_sensitive_candidate(prompt):
            return {"status": "blocked_sensitive", "reason": "sensitive_content"}

        should_trigger, is_explicit, cleaned_prose = self._salience_pre_gate(prompt)
        if not should_trigger and not is_explicit:
            return None
        if not is_explicit and not preferences["automatic_capture_enabled"]:
            return None

        candidates: list[dict[str, Any]] | None = None
        if llm_judge is not None:
            try:
                judge_raw = await llm_judge(
                    self.build_salience_judge_messages(cleaned_prose, answer or "")
                )
                if judge_raw is not None:
                    parsed_judge = self.parse_salience_judge_response(
                        judge_raw, explicit=is_explicit
                    )
                    if parsed_judge is not None:
                        if not parsed_judge and not is_explicit:
                            return None
                        if parsed_judge:
                            candidates = parsed_judge
            except Exception:  # noqa: BLE001 - fall back to deterministic rules
                logger.debug(
                    "DeepSpace memory salience judge failed; using fallback", exc_info=True
                )

        if candidates is None:
            candidates = self._candidates_from_prompt(prompt)
        if not candidates:
            return None
        explicit_candidates = [item for item in candidates if item["explicit"]]
        if not preferences["automatic_capture_enabled"]:
            candidates = explicit_candidates
        if not candidates:
            return None

        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        existing_user_memories = (
            self.db.execute(
                select(AgentMemory)
                .where(
                    AgentMemory.tenant_id == tenant_id,
                    AgentMemory.user_id == user_id,
                    AgentMemory.scope == "user",
                    AgentMemory.status != MEMORY_STATUS_ARCHIVED,
                )
                .order_by(AgentMemory.updated_at.desc())
                .limit(50)
            )
            .scalars()
            .all()
        )
        results: list[dict[str, Any]] = []
        for candidate in candidates:
            key = str(candidate["key"])
            value = str(candidate["value"])
            explicit = bool(candidate["explicit"])
            status = (
                MEMORY_STATUS_ACTIVE
                if explicit or not preferences["review_inferred_memories"]
                else MEMORY_STATUS_PENDING
            )
            normalized_val = " ".join(value.casefold().split())
            try:
                candidate_vec: list[float] | None = self._embed_text(
                    f"{key} {value}", tenant_id=tenant_id, user_id=user_id
                )
            except Exception:  # noqa: BLE001 - embedding is best-effort for dedup
                candidate_vec = None
            duplicate_match: AgentMemory | None = None
            for mem in existing_user_memories:
                if " ".join(str(mem.value or "").casefold().split()) == normalized_val:
                    duplicate_match = mem
                    break
                mem_vec = mem.embedding if isinstance(mem.embedding, list) else None
                if (
                    candidate_vec
                    and mem_vec
                    and self._cosine_similarity(candidate_vec, mem_vec) >= 0.90
                ):
                    duplicate_match = mem
                    break

            if duplicate_match is not None:
                duplicate_match.importance_score = min(
                    1.0, float(duplicate_match.importance_score or 0.5) + 0.05
                )
                duplicate_match.updated_at = datetime.now(UTC)
                self.db.commit()
                results.append(
                    {
                        "memory_id": str(duplicate_match.id),
                        "status": "reinforced",
                        "key": duplicate_match.key,
                        "memory_type": candidate["metadata"].get("memory_type"),
                        "explicit": explicit,
                    }
                )
                continue

            existing = next((mem for mem in existing_user_memories if mem.key == key), None)
            metadata = dict(candidate["metadata"])
            if existing is not None and existing.value.strip() != value.strip():
                metadata["supersedes_memory_id"] = str(existing.id)
                if explicit and status == MEMORY_STATUS_ACTIVE:
                    existing.status = MEMORY_STATUS_ARCHIVED
                    existing.metadata_json = {
                        **dict(existing.metadata_json or {}),
                        "superseded_at": datetime.now(UTC).isoformat(),
                        "superseded_by": key,
                    }
                    self.db.commit()
            memory_id = await self.store_fact(
                tenant_id=tenant_id,
                user_id=user_id,
                key=key,
                value=value,
                scope="user",
                tags=list(candidate["tags"]),
                importance_score=float(candidate["importance"]),
                confidence_score=float(candidate["confidence"]),
                source=("explicit_memory_request" if explicit else "conversation_consolidation"),
                conversation_id=conversation_id,
                status=status,
                metadata_json=metadata,
            )
            results.append(
                {
                    "memory_id": memory_id,
                    "status": "saved" if status == MEMORY_STATUS_ACTIVE else "pending",
                    "key": key,
                    "memory_type": metadata.get("memory_type"),
                    "explicit": explicit,
                }
            )
        if not results:
            return None
        primary = results[0]
        return {
            "status": primary["status"],
            "memory_id": primary["memory_id"],
            "candidates": results,
            "count": len(results),
        }

    async def store_fact(
        self,
        *,
        tenant_id: str,
        user_id: str,
        key: str,
        value: str,
        scope: str = "user",
        tags: list[str] | None = None,
        importance_score: float | None = None,
        confidence_score: float | None = None,
        source: str | None = None,
        conversation_id: str | None = None,
        status: str = MEMORY_STATUS_ACTIVE,
        expires_at: datetime | None = None,
        metadata_json: dict[str, Any] | None = None,
    ) -> str:
        """Store a deduplicated, embedding-backed memory fact."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)

        from app.deepspace.integrations.client_proxy import client_proxy_registry

        channel = "storage"
        if client_proxy_registry.is_storage_connected(str(tenant_id), str(user_id)):
            return await client_proxy_registry.db_proxy_call(
                str(tenant_id),
                str(user_id),
                "db.memories.store_fact",
                {
                    "key": key,
                    "value": value,
                    "scope": scope,
                    "tags": tags,
                    "importance_score": importance_score,
                    "confidence_score": confidence_score,
                    "source": source,
                    "conversation_id": conversation_id,
                    "status": status,
                    "metadata_json": metadata_json,
                },
                channel=channel,
            )

        normalized_key = key.strip()
        normalized_value = value.strip()
        normalized_scope = self._normalize_scope(scope)
        normalized_status = (
            status
            if status in {MEMORY_STATUS_ACTIVE, MEMORY_STATUS_PENDING}
            else MEMORY_STATUS_ACTIVE
        )
        if normalized_scope == "session" and expires_at is None:
            expires_at = datetime.now(UTC) + timedelta(days=SESSION_MEMORY_RETENTION_DAYS)
        if not normalized_key:
            raise ValueError("key is required")
        if not normalized_value:
            raise ValueError("value is required")

        content_hash = self._content_hash(
            key=normalized_key, value=normalized_value, scope=normalized_scope
        )
        scope_filter = (
            AgentMemory.scope == "global"
            if normalized_scope == "global"
            else AgentMemory.user_id == user_id
        )

        duplicate_stmt = select(AgentMemory).where(
            AgentMemory.tenant_id == tenant_id,
            scope_filter,
            AgentMemory.content_hash == content_hash,
        )
        existing = self.db.execute(duplicate_stmt).scalars().first()

        if existing:
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=StorageQuotaService.estimate_bytes(
                    normalized_key, normalized_value, metadata_json, tags
                ),
                replacing_bytes=StorageQuotaService.estimate_bytes(
                    existing.key, existing.value, existing.metadata_json, existing.tags
                ),
            )
            importance = self._importance_from_inputs(
                key=normalized_key,
                value=normalized_value,
                tags=tags,
                explicit=importance_score,
            )
            existing.key = normalized_key
            existing.value = normalized_value
            existing.scope = normalized_scope
            existing.status = normalized_status
            existing.source = source or existing.source
            existing.conversation_id = conversation_id or existing.conversation_id
            existing.expires_at = expires_at or existing.expires_at
            existing.confidence_score = max(
                float(existing.confidence_score or 0.0),
                max(
                    0.0,
                    min(
                        1.0,
                        float(confidence_score if confidence_score is not None else 1.0),
                    ),
                ),
            )
            existing.content_hash = content_hash
            existing.importance_score = max(float(existing.importance_score or 0.0), importance)
            previous_metadata = dict(existing.metadata_json or {})
            confidence_history = list(previous_metadata.get("confidence_history") or [])
            confidence_history.append(
                max(
                    0.0,
                    min(
                        1.0,
                        float(confidence_score if confidence_score is not None else 1.0),
                    ),
                )
            )
            existing.metadata_json = {
                **previous_metadata,
                **dict(metadata_json or {}),
                "embedding_reused": True,
                "schema": previous_metadata.get("schema", MEMORY_SCHEMA_VERSION),
                "reinforcement_count": int(previous_metadata.get("reinforcement_count", 0)) + 1,
                "last_confirmed_at": datetime.now(UTC).isoformat(),
                "confidence_history": confidence_history[-12:],
            }
            if tags:
                existing.tags = sorted(set((existing.tags or []) + tags))
            mem_id = existing.id
        else:
            if (
                normalized_status == MEMORY_STATUS_ACTIVE
                and normalized_scope == "user"
                and source
                in {
                    "manual_memory",
                    "deepspace_memory_tool",
                    "user_edit",
                }
            ):
                conflicting_memories = (
                    self.db.execute(
                        select(AgentMemory).where(
                            AgentMemory.tenant_id == tenant_id,
                            AgentMemory.user_id == user_id,
                            AgentMemory.scope == "user",
                            AgentMemory.status == MEMORY_STATUS_ACTIVE,
                            AgentMemory.key == normalized_key,
                        )
                    )
                    .scalars()
                    .all()
                )
                for conflicting in conflicting_memories:
                    conflicting.status = MEMORY_STATUS_ARCHIVED
                    conflicting.metadata_json = {
                        **dict(conflicting.metadata_json or {}),
                        "superseded_at": datetime.now(UTC).isoformat(),
                        "superseded_by_key": normalized_key,
                    }
            importance = self._importance_from_inputs(
                key=normalized_key,
                value=normalized_value,
                tags=tags,
                explicit=importance_score,
            )
            embedding_text = f"{normalized_key}\n{normalized_value}"
            embedding, embedding_metadata = self._embed_text(
                embedding_text, tenant_id=tenant_id, user_id=user_id
            )
            mem_id = str(generate_uuid7_with_fallback())
            structured_metadata = dict(metadata_json or {})
            related_ids = self._related_memory_ids(
                tenant_id=tenant_id,
                user_id=user_id,
                key=normalized_key,
                value=normalized_value,
                tags=tags,
            )
            if related_ids:
                structured_metadata["related_memory_ids"] = related_ids
            structured_metadata.setdefault("schema", MEMORY_SCHEMA_VERSION)
            structured_metadata.setdefault("reinforcement_count", 1)
            structured_metadata.setdefault("last_confirmed_at", datetime.now(UTC).isoformat())
            structured_metadata.setdefault(
                "confidence_history",
                [
                    max(
                        0.0,
                        min(
                            1.0,
                            float(confidence_score if confidence_score is not None else 1.0),
                        ),
                    )
                ],
            )
            memory = AgentMemory(
                id=mem_id,
                tenant_id=tenant_id,
                user_id=user_id,
                key=normalized_key,
                value=normalized_value,
                embedding=embedding,
                embedding_vector=embedding,
                embedding_provider=embedding_metadata.get("provider"),
                embedding_model=embedding_metadata.get("model"),
                embedding_version=MEMORY_EMBEDDING_VERSION,
                content_hash=content_hash,
                importance_score=importance,
                confidence_score=max(
                    0.0,
                    min(
                        1.0,
                        float(confidence_score if confidence_score is not None else 1.0),
                    ),
                ),
                status=normalized_status,
                source=(str(source).strip()[:120] if source else None),
                conversation_id=(str(conversation_id).strip()[:120] if conversation_id else None),
                expires_at=expires_at,
                access_count=0,
                metadata_json={
                    **structured_metadata,
                    "embedding_fallback_used": bool(embedding_metadata.get("fallback_used")),
                    "embedding_failure_code": embedding_metadata.get("failure_code"),
                },
                scope=normalized_scope,
                tags=sorted(set(tags or [])),
            )
            self._ensure_storage_capacity(
                tenant_id=tenant_id,
                user_id=user_id,
                additional_bytes=StorageQuotaService.estimate_bytes(
                    memory.key, memory.value, memory.metadata_json, memory.tags
                ),
            )
            self.db.add(memory)

        self._touch_lifecycle_source(
            tenant_id=tenant_id,
            user_id=user_id,
            source_type="agent_memory",
            source_id=str(mem_id),
            dependency_group_id=str(conversation_id) if conversation_id else None,
            activity_kind="memory_fact_written",
        )
        self.db.commit()
        return mem_id

    async def search_memories(
        self,
        *,
        tenant_id: str,
        user_id: str,
        query: str,
        limit: int = 5,
        conversation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return semantically ranked memories scoped to the current tenant/user."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)

        from app.deepspace.integrations.client_proxy import client_proxy_registry

        channel = "storage"
        if client_proxy_registry.is_storage_connected(str(tenant_id), str(user_id)):
            return await client_proxy_registry.db_proxy_call(
                str(tenant_id),
                str(user_id),
                "db.memories.search_memories",
                {"query": query, "limit": limit, "conversation_id": conversation_id},
                channel=channel,
            )

        normalized_query = query.strip()
        if not normalized_query:
            return []

        query_embedding, _metadata = self._embed_text(
            normalized_query,
            tenant_id=tenant_id,
            user_id=user_id,
            input_type="query",
        )
        candidates_with_distance = self._search_candidates_with_pgvector(
            tenant_id=tenant_id,
            user_id=user_id,
            query_embedding=query_embedding,
            limit=max(min(limit, MAX_MEMORY_RETRIEVAL_ITEMS) * 12, 50),
            conversation_id=conversation_id,
        )
        if candidates_with_distance is None:
            stmt = (
                select(AgentMemory)
                .where(
                    AgentMemory.tenant_id == tenant_id,
                    self._accessible_memory_clause(
                        user_id=user_id, conversation_id=conversation_id
                    ),
                    self._active_memory_clause(),
                )
                .order_by(
                    self._scope_priority_clause(),
                    AgentMemory.updated_at.desc(),
                    AgentMemory.created_at.desc(),
                )
                .limit(max(limit * 12, 50))
            )
            candidates_with_distance = [
                (memory, None) for memory in self.db.execute(stmt).scalars().all()
            ]
        query_tokens = self._tokenize(normalized_query)
        now = datetime.now(UTC)
        scored: list[tuple[float, float, float, float, AgentMemory]] = []
        for memory, distance in candidates_with_distance:
            semantic = (
                max(0.0, 1.0 / (1.0 + float(distance)))
                if distance is not None
                else self._cosine_similarity(
                    query_embedding,
                    (
                        memory.embedding_vector
                        if memory.embedding_vector is not None
                        else memory.embedding
                    ),
                )
            )
            memory_tokens = self._tokenize(f"{memory.key} {memory.value}")
            lexical = len(query_tokens & memory_tokens) / len(query_tokens) if query_tokens else 0.0
            freshness = self._freshness_score(memory, now=now)
            importance = max(0.0, min(1.0, float(memory.importance_score or 0.0)))
            confidence = max(0.0, min(1.0, float(memory.confidence_score or 0.0)))
            scope_bonus = {
                "session": 0.1,
                "user": 0.06,
                "global": 0.03,
            }.get(str(memory.scope or "user"), 0.0)
            score = (
                semantic * 0.52
                + lexical * 0.2
                + importance * 0.1
                + confidence * 0.1
                + freshness * 0.04
                + scope_bonus
            )
            metadata_entities = {
                str(item).lower() for item in (memory.metadata_json or {}).get("entities", [])
            }
            graph_overlap = (
                len(query_tokens & metadata_entities) / len(query_tokens) if query_tokens else 0.0
            )
            score += graph_overlap * 0.04
            if score > 0:
                scored.append((score, semantic, lexical, freshness, memory))

        scored.sort(key=lambda item: item[0], reverse=True)
        deduped: list[tuple[float, float, float, float, AgentMemory]] = []
        seen_dedupe_keys: set[str] = set()
        for scored_item in scored:
            dedupe_key = self._dedupe_key(scored_item[4])
            if dedupe_key in seen_dedupe_keys:
                continue
            seen_dedupe_keys.add(dedupe_key)
            deduped.append(scored_item)
        selected = deduped[: min(MAX_MEMORY_RETRIEVAL_ITEMS, max(1, limit))]
        for _score, _semantic, _lexical, _freshness, memory in selected:
            memory.access_count = int(memory.access_count or 0) + 1
            memory.last_accessed_at = now
        if selected:
            self.db.commit()

        return [
            {
                **self._memory_to_dict(memory),
                "relevance_score": round(score, 6),
                "semantic_score": round(semantic, 6),
                "lexical_score": round(lexical, 6),
                "freshness_score": round(freshness, 6),
                "decay_score": round(self._decay_score(memory, now=now), 6),
            }
            for score, semantic, lexical, freshness, memory in selected
        ]

    def _search_candidates_with_pgvector(
        self,
        *,
        tenant_id: str,
        user_id: str,
        query_embedding: list[float],
        limit: int,
        conversation_id: str | None = None,
    ) -> list[tuple[AgentMemory, float | None]] | None:
        """Use native pgvector ranking when the database supports it."""
        try:
            distance = AgentMemory.embedding_vector.l2_distance(query_embedding)
            rows = self.db.execute(
                select(AgentMemory, distance.label("distance"))
                .where(
                    AgentMemory.tenant_id == tenant_id,
                    self._accessible_memory_clause(
                        user_id=user_id, conversation_id=conversation_id
                    ),
                    self._active_memory_clause(),
                    AgentMemory.embedding_vector.is_not(None),
                )
                .order_by(distance.asc())
                .limit(limit)
            ).all()
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Falling back to in-memory memory vector ranking: %s",
                exc,
                exc_info=True,
            )
            self.db.rollback()
            return None
        return [
            (memory, float(distance) if distance is not None else None) for memory, distance in rows
        ]

    async def retrieve_fact(
        self,
        *,
        tenant_id: str,
        user_id: str,
        key: str | None,
        conversation_id: str | None = None,
    ) -> str | None:
        """Return the latest fact stored under the provided key."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        normalized_key = str(key or "").strip()
        if not normalized_key:
            return None

        stmt = (
            select(AgentMemory)
            .where(
                AgentMemory.tenant_id == tenant_id,
                self._accessible_memory_clause(user_id=user_id, conversation_id=conversation_id),
                self._active_memory_clause(),
                AgentMemory.key == normalized_key,
            )
            .order_by(
                self._scope_priority_clause(),
                AgentMemory.updated_at.desc(),
                AgentMemory.created_at.desc(),
            )
        )
        memory = self.db.execute(stmt).scalars().first()
        if memory:
            memory.access_count = int(memory.access_count or 0) + 1
            memory.last_accessed_at = datetime.now(UTC)
            self.db.commit()
        return memory.value if memory else None

    async def list_all_memories(
        self, *, tenant_id: str, user_id: str, include_archived: bool = False
    ) -> list[dict[str, Any]]:
        """List all persisted memories accessible to the current tenant/user."""
        tenant_id = self._normalize_owner_id(tenant_id)
        user_id = self._normalize_owner_id(user_id)
        filters = [
            AgentMemory.tenant_id == tenant_id,
            self._accessible_memory_clause(user_id=user_id),
        ]
        if not include_archived:
            filters.append(AgentMemory.status != MEMORY_STATUS_ARCHIVED)
        stmt = (
            select(AgentMemory)
            .where(*filters)
            .order_by(
                self._scope_priority_clause(),
                AgentMemory.updated_at.desc(),
                AgentMemory.created_at.desc(),
            )
        )
        memories = self.db.execute(stmt).scalars().all()
        return [self._memory_to_dict(memory) for memory in memories]
