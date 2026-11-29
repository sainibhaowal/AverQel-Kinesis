"""Offline-first models.dev catalog lookup, pricing, and reasoning metadata."""

from __future__ import annotations

import gzip
import json
import logging
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_SNAPSHOT_PATH = _DATA_DIR / "models_dev_snapshot.json.gz"
_CACHE_TTL_SECONDS = 24 * 3600

_PROVIDER_ALIASES: dict[str, tuple[str, ...]] = {
    "openai": ("openai",),
    "anthropic": ("anthropic",),
    "google": ("google", "google-vertex"),
    "deepseek": ("deepseek",),
    "nvidia": ("nvidia",),
    "nvidianim": ("nvidia",),
    "groq": ("groq",),
    "groqopenaicompatible": ("groq",),
    "openrouter": ("openrouter",),
    "together": ("togetherai", "together"),
    "fireworks": ("fireworks-ai", "fireworks"),
    "mistral": ("mistral",),
    "perplexity": ("perplexity",),
    "opencodezen": ("opencode",),
    "xai": ("xai",),
    "moonshot": ("moonshotai", "moonshot"),
}


def _norm_key(value: str) -> str:
    return "".join(ch for ch in value.lower() if ch.isalnum())


def _strip_provider_prefix(model_id: str) -> str:
    text = model_id.strip()
    if "/" in text:
        return text.split("/", 1)[1]
    return text


def _safe_float(value: Any) -> float:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return 0.0


def _safe_int(value: Any) -> int | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        return int(value)
    return None


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


@dataclass(frozen=True, slots=True)
class ContextPriceTier:
    context_gt: int
    input_per_million: float
    output_per_million: float | None
    cache_read_per_million: float
    cache_write_per_million: float


@dataclass(frozen=True, slots=True)
class ModelPricing:
    input_per_million: float = 0.0
    output_per_million: float = 0.0
    cache_read_per_million: float = 0.0
    cache_write_per_million: float = 0.0
    context_tiers: tuple[ContextPriceTier, ...] = ()


@dataclass(frozen=True, slots=True)
class CatalogModelEntry:
    provider_id: str
    model_id: str
    name: str
    context_window: int | None
    input_limit: int | None
    max_output_tokens: int | None
    reasoning_supported: bool
    reasoning_toggle: bool
    reasoning_effort: tuple[str, ...]
    reasoning_budget_min: int | None
    reasoning_budget_max: int | None
    supports_images: bool
    supports_tools: bool
    pricing: ModelPricing
    cache_implicit: bool


def _extract_cache_write_price(cache_block: Mapping[str, Any]) -> float:
    write_val = cache_block.get("write")
    if isinstance(write_val, int | float):
        return float(write_val)
    if isinstance(write_val, Mapping):
        for key in ("5m", "default", "1h"):
            if isinstance(write_val.get(key), int | float):
                return float(write_val[key])
    explicit = cache_block.get("explicit")
    if isinstance(explicit, Mapping):
        return _extract_cache_write_price(explicit)
    return 0.0


def _parse_pricing(cost_raw: Any) -> ModelPricing:
    if not isinstance(cost_raw, Mapping):
        return ModelPricing()
    text_cost = cost_raw.get("text")
    if not isinstance(text_cost, Mapping):
        return ModelPricing()
    inp = _as_mapping(text_cost.get("input"))
    out = _as_mapping(text_cost.get("output"))
    cache_inp = _as_mapping(inp.get("cache"))

    base_input = _safe_float(inp.get("price"))
    base_output = _safe_float(out.get("price"))
    base_cache_read = _safe_float(cache_inp.get("read"))
    base_cache_write = _extract_cache_write_price(cache_inp)

    tiers: list[ContextPriceTier] = []
    out_overrides = _as_list(out.get("overrides"))
    for override in _as_list(inp.get("overrides")):
        if not isinstance(override, Mapping):
            continue
        when = override.get("when")
        if not isinstance(when, Mapping):
            continue
        ctx_gt = _safe_int(when.get("context_gt") or when.get("contextGt"))
        if ctx_gt is None:
            continue
        o_cache = _as_mapping(override.get("cache"))
        matched_out_price: float | None = None
        for out_ov in out_overrides:
            if isinstance(out_ov, Mapping) and out_ov.get("when") == when:
                matched_out_price = _safe_float(out_ov.get("price"))
                break
        tiers.append(
            ContextPriceTier(
                context_gt=ctx_gt,
                input_per_million=_safe_float(override.get("price")) or base_input,
                output_per_million=matched_out_price,
                cache_read_per_million=_safe_float(o_cache.get("read")) or base_cache_read,
                cache_write_per_million=_extract_cache_write_price(o_cache) or base_cache_write,
            )
        )
    tiers.sort(key=lambda t: t.context_gt, reverse=True)
    return ModelPricing(
        input_per_million=base_input,
        output_per_million=base_output,
        cache_read_per_million=base_cache_read,
        cache_write_per_million=base_cache_write,
        context_tiers=tuple(tiers),
    )


def _parse_entry(provider_id: str, model_id: str, raw: Mapping[str, Any]) -> CatalogModelEntry:
    limit = _as_mapping(raw.get("limit"))
    caps = _as_mapping(raw.get("capabilities"))
    tools_cap = _as_mapping(caps.get("tools"))
    reasoning_cap = _as_mapping(caps.get("reasoning"))
    cache_cap = _as_mapping(caps.get("cache"))
    modalities = _as_mapping(raw.get("modalities"))
    input_mods = _as_list(modalities.get("input"))

    effort_raw = reasoning_cap.get("effort")
    efforts = (
        tuple(
            str(item).strip().lower()
            for item in effort_raw
            if isinstance(item, str) and item.strip() and item.strip().lower() != "default"
        )
        if isinstance(effort_raw, list)
        else ()
    )
    budget_raw = _as_mapping(reasoning_cap.get("budget"))
    supports_images = any(
        isinstance(m, str) and (m == "image" or m.startswith("image/")) for m in input_mods
    )
    return CatalogModelEntry(
        provider_id=provider_id,
        model_id=model_id,
        name=str(raw.get("name") or model_id),
        context_window=_safe_int(limit.get("context")),
        input_limit=_safe_int(limit.get("input")),
        max_output_tokens=_safe_int(limit.get("output")),
        reasoning_supported=bool(reasoning_cap.get("supported")),
        reasoning_toggle=bool(reasoning_cap.get("toggle")),
        reasoning_effort=efforts,
        reasoning_budget_min=_safe_int(budget_raw.get("min")),
        reasoning_budget_max=_safe_int(budget_raw.get("max")),
        supports_images=supports_images,
        supports_tools=bool(tools_cap.get("supported", True)),
        pricing=_parse_pricing(raw.get("cost")),
        cache_implicit=bool(cache_cap.get("implicit")),
    )


class _ModelsCatalogIndex:
    """In-memory index over the bundled models.dev snapshot + optional cached refresh."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded = False
        self._by_provider_model: dict[tuple[str, str], CatalogModelEntry] = {}
        self._by_norm_provider_model: dict[tuple[str, str], CatalogModelEntry] = {}
        self._by_model: dict[str, CatalogModelEntry] = {}
        self._by_norm_model: dict[str, CatalogModelEntry] = {}
        self._loaded_at: float = 0.0

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded_at > 0.0:
                return
            raw_data = self._read_best_json()
            if isinstance(raw_data, Mapping):
                self._build_index(raw_data)
            self._loaded = True
            self._loaded_at = time.monotonic()

    @staticmethod
    def _read_best_json() -> dict[str, Any] | None:
        # Prefer refreshed cache in AverQel home if fresh, else bundled snapshot.
        try:
            from app.core.averqel_home import averqel_cache_path

            cache_file = averqel_cache_path() / "models-dev.json"
            if (
                cache_file.is_file()
                and (time.time() - cache_file.stat().st_mtime) < _CACHE_TTL_SECONDS
            ):
                data = json.loads(cache_file.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data:
                    return data
        except Exception:
            pass

        part_paths = (
            [_SNAPSHOT_PATH]
            if _SNAPSHOT_PATH.is_file()
            else sorted(_DATA_DIR.glob("models_dev_snapshot_*.json.gz"))
        )
        if not part_paths:
            return None
        try:
            merged: dict[str, Any] = {}
            for path in part_paths:
                with gzip.open(path, "rt", encoding="utf-8") as handle:
                    data = json.load(handle)
                    if isinstance(data, dict):
                        merged.update(data)
            return merged or None
        except Exception as exc:
            logger.warning("Failed to load bundled models.dev snapshot: %s", exc)
            return None

    def _build_index(self, payload: Mapping[str, Any]) -> None:
        by_pm: dict[tuple[str, str], CatalogModelEntry] = {}
        by_npm: dict[tuple[str, str], CatalogModelEntry] = {}
        by_m: dict[str, CatalogModelEntry] = {}
        by_nm: dict[str, CatalogModelEntry] = {}

        for provider_id, provider_data in payload.items():
            if not isinstance(provider_data, Mapping):
                continue
            models = provider_data.get("models")
            if not isinstance(models, Mapping):
                continue
            p_low = str(provider_id).strip().lower()
            for model_id, model_raw in models.items():
                if not isinstance(model_raw, Mapping):
                    continue
                m_low = str(model_id).strip().lower()
                entry = _parse_entry(p_low, str(model_id), model_raw)
                by_pm[(p_low, m_low)] = entry
                stripped = _strip_provider_prefix(m_low)
                by_npm[(p_low, _norm_key(m_low))] = entry
                by_npm.setdefault((p_low, _norm_key(stripped)), entry)

                # Prefer canonical direct providers over aggregator entries for global fallback.
                is_canonical = p_low in {
                    "openai",
                    "anthropic",
                    "google",
                    "deepseek",
                    "nvidia",
                    "mistral",
                    "groq",
                    "xai",
                }
                if m_low not in by_m or is_canonical:
                    by_m[m_low] = entry
                if stripped not in by_m or is_canonical:
                    by_m[stripped] = entry
                norm_m = _norm_key(m_low)
                norm_s = _norm_key(stripped)
                if norm_m not in by_nm or is_canonical:
                    by_nm[norm_m] = entry
                if norm_s not in by_nm or is_canonical:
                    by_nm[norm_s] = entry

        self._by_provider_model = by_pm
        self._by_norm_provider_model = by_npm
        self._by_model = by_m
        self._by_norm_model = by_nm

    def lookup(
        self,
        model_name: str,
        *,
        provider_type: str | None = None,
    ) -> CatalogModelEntry | None:
        self._ensure_loaded()
        raw_model = str(model_name or "").strip().lower()
        if not raw_model:
            return None
        stripped = _strip_provider_prefix(raw_model)
        norm_raw = _norm_key(raw_model)
        norm_stripped = _norm_key(stripped)

        provider_candidates: list[str] = []
        if provider_type:
            p_norm = _norm_key(provider_type)
            provider_candidates.extend(
                _PROVIDER_ALIASES.get(p_norm, (provider_type.strip().lower(),))
            )
        if "/" in raw_model:
            prefix = raw_model.split("/", 1)[0].strip()
            if prefix and prefix not in provider_candidates:
                provider_candidates.append(prefix)

        for p_id in provider_candidates:
            for candidate in (raw_model, stripped):
                hit = self._by_provider_model.get((p_id, candidate))
                if hit is not None:
                    return hit
            for norm_cand in (norm_raw, norm_stripped):
                hit = self._by_norm_provider_model.get((p_id, norm_cand))
                if hit is not None:
                    return hit

        for candidate in (raw_model, stripped):
            hit = self._by_model.get(candidate)
            if hit is not None:
                return hit
        for norm_cand in (norm_raw, norm_stripped):
            hit = self._by_norm_model.get(norm_cand)
            if hit is not None:
                return hit
        return None


_CATALOG = _ModelsCatalogIndex()


def lookup_catalog_model(
    model_name: str,
    *,
    provider_type: str | None = None,
) -> CatalogModelEntry | None:
    """Look up a model's context limits, pricing, and reasoning metadata."""
    return _CATALOG.lookup(model_name, provider_type=provider_type)


def calculate_usage_cost_usd(
    entry: CatalogModelEntry | None,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    reasoning_tokens: int = 0,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
    reported_cost_usd: float | None = None,
) -> float:
    """Compute USD cost matching OpenCode's SessionUsage.calculateCost semantics."""
    if reported_cost_usd is not None and reported_cost_usd >= 0:
        return float(reported_cost_usd)
    if entry is None:
        return 0.0

    inp = max(0, int(input_tokens))
    out = max(0, int(output_tokens))
    reas = max(0, int(reasoning_tokens))
    c_read = max(0, int(cache_read_tokens))
    c_write = max(0, int(cache_write_tokens))
    # Many OpenAI-compatible endpoints report total prompt tokens in `input_tokens`
    # inclusive of `cached_input_tokens`; avoid double-billing cached reads.
    non_cached_input = max(0, inp - c_read) if c_read > 0 and inp >= c_read else inp

    context_total = non_cached_input + c_read + c_write
    pricing = entry.pricing
    input_price = pricing.input_per_million
    output_price = pricing.output_per_million
    cache_read_price = pricing.cache_read_per_million
    cache_write_price = pricing.cache_write_per_million

    for tier in pricing.context_tiers:
        if context_total > tier.context_gt:
            input_price = tier.input_per_million
            if tier.output_per_million is not None:
                output_price = tier.output_per_million
            cache_read_price = tier.cache_read_per_million
            cache_write_price = tier.cache_write_per_million
            break

    usd = (
        non_cached_input * input_price
        + (out + reas) * output_price
        + c_read * cache_read_price
        + c_write * cache_write_price
    ) / 1_000_000.0
    return round(max(0.0, usd), 8)


def refresh_catalog_from_url(timeout_seconds: float = 10.0) -> bool:
    """Refresh ~/.averqel-harness/cache/models-dev.json from models.dev on demand."""
    import urllib.request

    try:
        from app.core.averqel_home import averqel_cache_path

        req = urllib.request.Request(
            "https://models.dev/api.json",
            headers={"User-Agent": "AverQel-DeepSpace/1.0"},
        )
        # The request target is a fixed HTTPS endpoint, never user supplied.
        with urllib.request.urlopen(
            req, timeout=timeout_seconds
        ) as resp:  # noqa: S310  # nosec B310
            body = resp.read().decode("utf-8")
        parsed = json.loads(body)
        if not isinstance(parsed, dict) or not parsed:
            return False
        cache_dir = averqel_cache_path()
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "models-dev.json").write_text(body, encoding="utf-8")
        with _CATALOG._lock:
            _CATALOG._build_index(parsed)
            _CATALOG._loaded = True
            _CATALOG._loaded_at = time.monotonic()
        return True
    except Exception as exc:
        logger.debug("models.dev background refresh skipped: %s", exc)
        return False


__all__ = [
    "CatalogModelEntry",
    "ContextPriceTier",
    "ModelPricing",
    "calculate_usage_cost_usd",
    "lookup_catalog_model",
    "refresh_catalog_from_url",
]
