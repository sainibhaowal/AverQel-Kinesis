from __future__ import annotations

import pytest

from app.deepspace.api.workspace.library import DatasetChartSchema
from app.query.schemas.stream_events import StreamChartPayload
from app.query.schemas.structured_response import StructuredChartResponse
from app.query.services.synthesis.answer_service import _salvage_loose_chart_payload

pytestmark = pytest.mark.unit_no_db


@pytest.mark.parametrize("chart_type", ["radar-chart", "gauge-chart", "stat-row"])
def test_query_chart_schemas_accept_extra_chart_types(chart_type: str) -> None:
    structured = StructuredChartResponse(
        title="KPI Overview",
        chart_type=chart_type,  # type: ignore[arg-type]
        series=[{"label": "Coverage", "value": 92.5}],
    )
    assert structured.chart_type == chart_type

    stream_payload = StreamChartPayload(
        id="chart-1",
        title="KPI Overview",
        chart_type=chart_type,  # type: ignore[arg-type]
        series=[{"label": "Coverage", "value": 92.5}],
    )
    assert stream_payload.chart_type == chart_type


def test_query_salvage_loose_chart_normalizes_extra_chart_types_and_single_kpi() -> None:
    gauge = _salvage_loose_chart_payload(
        {
            "title": "Latency SLA",
            "chart_type": "gauge",
            "series": [{"label": "SLA Met", "value": 98.4}],
        },
        confidence_score=0.9,
    )
    assert gauge is not None
    assert gauge.chart_type == "gauge-chart"
    assert len(gauge.series) == 1

    stat_row = _salvage_loose_chart_payload(
        {
            "title": "Dataset Metrics",
            "chart_type": "stat-row",
            "series": [
                {"label": "Rows", "value": 1200},
                {"label": "Nulls", "value": 4},
            ],
        },
        confidence_score=0.9,
    )
    assert stat_row is not None
    assert stat_row.chart_type == "stat-row"
    assert len(stat_row.series) == 2

    radar = _salvage_loose_chart_payload(
        {
            "title": "Model Comparison",
            "chart_type": "radar",
            "series": [
                {"label": "Speed", "value": 88},
                {"label": "Accuracy", "value": 94},
                {"label": "Cost", "value": 76},
            ],
        },
        confidence_score=0.9,
    )
    assert radar is not None
    assert radar.chart_type == "radar-chart"
    assert len(radar.series) == 3


@pytest.mark.parametrize("chart_type", ["radar-chart", "gauge-chart", "stat-row"])
def test_deepspace_dataset_chart_schema_accepts_extra_chart_types(chart_type: str) -> None:
    schema = DatasetChartSchema(
        metric="avg",
        column="score",
        group_by="category",
        chart_type=chart_type,  # type: ignore[arg-type]
    )
    assert schema.chart_type == chart_type
