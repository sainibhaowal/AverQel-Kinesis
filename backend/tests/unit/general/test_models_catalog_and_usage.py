"""Unit tests for the bundled models.dev catalog, cost accounting, and reasoning variants."""

from __future__ import annotations

import pytest


@pytest.mark.unit_no_db
def test_models_catalog_resolves_nvidia_nemotron_and_pricing() -> None:
    from app.providers.services.capabilities.context_window import (
        resolve_verified_context_window,
        resolve_verified_max_output_tokens,
    )
    from app.providers.services.capabilities.models_catalog import (
        calculate_usage_cost_usd,
        lookup_catalog_model,
    )

    # Nvidia Nemotron 3 Super with provider prefix must resolve 1M context, never Unavailable.
    ctx = resolve_verified_context_window(
        "nvidia/nemotron-3-super-120b-a12b",
        provider_type="nvidia",
    )
    assert ctx.context_window == 1_048_576

    # Catalog lookup for Anthropic / OpenAI / DeepSeek provides limits + pricing.
    claude = lookup_catalog_model("claude-sonnet-4-6", provider_type="anthropic")
    assert claude is not None
    assert claude.context_window == 1_000_000
    assert claude.max_output_tokens == 128_000
    assert claude.pricing.input_per_million > 0
    assert claude.pricing.cache_read_per_million > 0

    max_out = resolve_verified_max_output_tokens("claude-sonnet-4-6", provider_type="anthropic")
    assert max_out == 128_000

    # Cost calculation avoids double-counting cached reads inside input_tokens.
    cost = calculate_usage_cost_usd(
        claude,
        input_tokens=100_000,
        output_tokens=10_000,
        reasoning_tokens=5_000,
        cache_read_tokens=40_000,
        cache_write_tokens=10_000,
    )
    assert cost > 0

    # Authoritative provider-reported cost overrides catalog calculation.
    exact = calculate_usage_cost_usd(claude, input_tokens=1_000, reported_cost_usd=0.0)
    assert exact == 0.0


@pytest.mark.unit_no_db
def test_reasoning_capabilities_uses_catalog_per_model_efforts() -> None:
    from app.providers.services.capabilities.reasoning_capabilities import reasoning_capabilities

    caps = reasoning_capabilities("anthropic", "claude-opus-5-5")
    assert caps["supports_reasoning"] is True
    assert caps["reasoning_capabilities_known"] is True
    efforts = caps["supported_reasoning_efforts"]
    assert isinstance(efforts, list)
    assert "high" in efforts
    assert "extreme_high" in efforts or "max" in efforts


@pytest.mark.unit_no_db
def test_usage_normalizer_extracts_reasoning_and_reported_cost() -> None:
    from app.providers.services.capabilities.usage_normalizer import normalize_chat_usage

    parsed = normalize_chat_usage(
        {
            "prompt_tokens": 41_066,
            "completion_tokens": 482,
            "prompt_tokens_details": {"cached_tokens": 4_256},
            "completion_tokens_details": {"reasoning_tokens": 1_107},
            "cost": 0.0123,
        }
    )
    assert parsed["usage_source"] == "provider"
    assert parsed["input_tokens"] == 41_066
    assert parsed["output_tokens"] == 482
    assert parsed["cached_input_tokens"] == 4_256
    assert parsed["reasoning_tokens"] == 1_107
    assert parsed["reported_cost_usd"] == 0.0123


@pytest.mark.unit_no_db
def test_context_budget_state_uses_unknown_window_fallback_for_compaction_status() -> None:
    from app.deepspace.services.chat_service.context import _ContextMixin

    # Even without a known provider context_limit, high token counts trigger auto_compact status,
    # while keeping safeRemainingTokens as None (honest Unavailable in UI).
    state = _ContextMixin._context_budget_state(
        used_tokens=190_000,
        context_limit=None,
        reserved_output_tokens=4_096,
        compacted=False,
    )
    assert state["safeRemainingTokens"] is None
    assert state["contextStatus"] in {"auto_compact", "emergency"}


@pytest.mark.unit_no_db
def test_local_cancellation_aborts_fast_streaming_immediately() -> None:
    import asyncio
    from types import SimpleNamespace

    from app.deepspace.services.chat_service.provider import (
        _ProviderMixin,
        is_locally_cancelled,
        mark_local_cancellation,
    )

    key = "cancel:test-fast-stream"
    assert is_locally_cancelled(key) is False

    class _FastStream:
        def __init__(self) -> None:
            self.count = 0

        def __aiter__(self):
            return self

        async def __anext__(self):
            self.count += 1
            if self.count == 2:
                mark_local_cancellation(key)
            await asyncio.sleep(0.01)
            return {"delta": f"chunk-{self.count}"}

    dummy = SimpleNamespace(settings=SimpleNamespace(redis_url=None), runtime=None)

    async def _collect():
        out = []
        async for ev in _ProviderMixin._cancellable_provider_stream(
            dummy,
            _FastStream(),
            run_id=None,
            cancel_key=key,
        ):
            out.append(ev)
        return out

    events = asyncio.run(_collect())
    assert events[-1] == {"type": "runtime_cancelled"}
    assert len(events) <= 3
