from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deepspace.models.memory.request_metric import DeepSpaceRequestMetric
from app.system.services.storage_quota import StorageQuotaService


class DeepSpaceRequestMetricsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def record(self, row: DeepSpaceRequestMetric) -> None:
        StorageQuotaService(self.db).ensure_capacity(
            tenant_id=row.tenant_id,
            user_id=row.user_id,
            additional_bytes=StorageQuotaService.estimate_bytes(
                row.provider_type,
                row.model_name,
                row.error_code,
                row.metadata_json,
            ),
        )
        self.db.add(row)
        self.db.flush()

    def summary(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, limit: int = 1000
    ) -> dict[str, object]:
        rows: Sequence[DeepSpaceRequestMetric] = (
            self.db.execute(
                select(DeepSpaceRequestMetric)
                .where(
                    DeepSpaceRequestMetric.tenant_id == tenant_id,
                    DeepSpaceRequestMetric.user_id == user_id,
                )
                .order_by(
                    DeepSpaceRequestMetric.created_at.desc(),
                    DeepSpaceRequestMetric.id.desc(),
                )
                .limit(limit)
            )
            .scalars()
            .all()
        )
        failed = [row for row in rows if row.outcome == "failed"]
        provider_rows: dict[str, list[DeepSpaceRequestMetric]] = {}
        for row in rows:
            provider_rows.setdefault(f"{row.provider_type}:{row.model_name}", []).append(row)
        return {
            "sample_size": len(rows),
            "failure_rate": (len(failed) / len(rows)) if rows else 0.0,
            "p50_latency_ms": _percentile([row.total_latency_ms for row in rows], 0.50),
            "p95_latency_ms": _percentile([row.total_latency_ms for row in rows], 0.95),
            "providers": [
                {
                    "provider": key,
                    "sample_size": len(values),
                    "failure_rate": sum(item.outcome == "failed" for item in values) / len(values),
                    "p50_latency_ms": _percentile([item.total_latency_ms for item in values], 0.50),
                    "p95_latency_ms": _percentile([item.total_latency_ms for item in values], 0.95),
                }
                for key, values in provider_rows.items()
            ],
        }


def _percentile(values: list[int], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower_index = int(position)
    upper_index = min(lower_index + 1, len(ordered) - 1)
    fraction = position - lower_index
    return ordered[lower_index] + (ordered[upper_index] - ordered[lower_index]) * fraction
