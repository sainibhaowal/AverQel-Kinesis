from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.deepspace.repositories.request_metrics import (
    DeepSpaceRequestMetricsRepository,
    _percentile,
)

pytestmark = pytest.mark.unit_no_db


class _Scalars:
    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self.rows = rows

    def all(self) -> list[SimpleNamespace]:
        return self.rows


class _Result:
    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self.rows = rows

    def scalars(self) -> _Scalars:
        return _Scalars(self.rows)


class _Session:
    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self.rows = rows

    def execute(self, _statement: object) -> _Result:
        return _Result(self.rows)


def _row(provider: str, model: str, outcome: str, latency: int) -> SimpleNamespace:
    return SimpleNamespace(
        tenant_id=uuid4(),
        user_id=uuid4(),
        provider_type=provider,
        model_name=model,
        outcome=outcome,
        total_latency_ms=latency,
        created_at=datetime.now(UTC),
    )


def test_percentile_interpolates_between_samples_and_handles_boundaries() -> None:
    assert _percentile([], 0.5) is None
    assert _percentile([42], 0.95) == 42
    assert _percentile([0, 100], 0.5) == 50
    assert _percentile([0, 100], 0.95) == 95


def test_summary_uses_one_request_sample_for_overall_and_provider_latency() -> None:
    rows = [
        _row("openai", "model-a", "ready", 100),
        _row("openai", "model-a", "failed", 1000),
        _row("openai", "model-a", "ready", 300),
        _row("google", "model-b", "failed", 10),
        _row("google", "model-b", "ready", 20),
    ]

    summary = DeepSpaceRequestMetricsRepository(_Session(rows)).summary(
        tenant_id=uuid4(), user_id=uuid4()
    )

    assert summary["sample_size"] == 5
    assert summary["failure_rate"] == 0.4
    assert summary["p50_latency_ms"] == 100
    assert summary["p95_latency_ms"] == pytest.approx(860)
    providers = {item["provider"]: item for item in summary["providers"]}
    openai = providers["openai:model-a"]
    assert openai["sample_size"] == 3
    assert openai["failure_rate"] == pytest.approx(1 / 3)
    assert openai["p50_latency_ms"] == 300
    assert openai["p95_latency_ms"] == pytest.approx(930)
    google = providers["google:model-b"]
    assert google["sample_size"] == 2
    assert google["failure_rate"] == 0.5
    assert google["p50_latency_ms"] == 15
    assert google["p95_latency_ms"] == pytest.approx(19.5)
