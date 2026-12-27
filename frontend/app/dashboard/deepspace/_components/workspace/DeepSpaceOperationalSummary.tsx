"use client";

import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Copy } from "lucide-react";
import { isRealConversationId } from "./DeepSpaceGoalBar";

export type OperationalSummary = {
  sample_size: number;
  failure_rate: number;
  p50_latency_ms: number | null;
  p95_latency_ms: number | null;
  providers: Array<{
    provider: string;
    sample_size: number;
    failure_rate: number;
    p50_latency_ms: number | null;
    p95_latency_ms: number | null;
  }>;
};

type CopyResult = {
  conversationId: string;
  status: "copied" | "unavailable";
};

function formatFailureRate(rate: number): string {
  if (!Number.isFinite(rate)) return "—";
  return new Intl.NumberFormat(undefined, {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(Math.min(1, Math.max(0, rate)));
}

function formatLatency(latency: number | null): string {
  return latency === null || !Number.isFinite(latency) ? "—" : `${Math.round(latency)} ms`;
}

function splitProviderModel(value: string): { provider: string; model: string } {
  const separator = value.indexOf(":");
  if (separator < 0) return { provider: value || "Unknown provider", model: "Unknown model" };
  return {
    provider: value.slice(0, separator) || "Unknown provider",
    model: value.slice(separator + 1) || "Unknown model",
  };
}

export function DeepSpaceOperationalSummaryContent({
  summary,
  conversationId,
}: {
  summary: OperationalSummary;
  conversationId: string | null;
}) {
  const [copyResult, setCopyResult] = useState<CopyResult | null>(null);
  const [activeMetricKey, setActiveMetricKey] = useState<string | null>(null);
  const visibleConversationId = isRealConversationId(conversationId) ? conversationId : null;
  const visibleCopyStatus =
    visibleConversationId && copyResult?.conversationId === visibleConversationId
      ? copyResult.status
      : null;
  const providerMetrics = [...summary.providers].sort(
    (left, right) =>
      right.sample_size - left.sample_size || left.provider.localeCompare(right.provider),
  );

  const copyConversationId = async () => {
    if (!visibleConversationId) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard access is unavailable.");
      await navigator.clipboard.writeText(visibleConversationId);
      setCopyResult({ conversationId: visibleConversationId, status: "copied" });
    } catch {
      setCopyResult({ conversationId: visibleConversationId, status: "unavailable" });
    }
  };

  return (
    <div className="space-y-4 text-xs text-emerald-950 dark:text-emerald-100">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/30 bg-emerald-50/70 px-3 py-2 dark:border-emerald-500/25 dark:bg-[#0b1712]">
        <span className="font-medium">
          {summary.sample_size > 0
            ? `${summary.sample_size} recent requests · ${formatFailureRate(summary.failure_rate)} failures`
            : "No recent usage yet"}
        </span>
        {summary.sample_size > 0 && (
          <span className="whitespace-nowrap">
            p50 {formatLatency(summary.p50_latency_ms)} · p95{" "}
            {formatLatency(summary.p95_latency_ms)}
          </span>
        )}
      </div>

      <p className="text-emerald-900/85 dark:text-emerald-100/85">
        Recent usage from your account, not a live provider check. This includes up to the latest
        1,000 recorded requests. Latency percentiles include successful and failed requests; p50 is
        the median and p95 is the 95th percentile. A dash means a valid percentile pair was
        unavailable.
      </p>

      {summary.sample_size === 0 ? (
        <p className="rounded-lg border border-emerald-700/20 bg-white px-3 py-2 dark:border-emerald-300/20 dark:bg-[#0e2018]">
          No recent usage yet. Provider statistics will appear after a model request is recorded.
        </p>
      ) : providerMetrics.length > 0 ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {providerMetrics.map((metric) => {
            const { provider, model } = splitProviderModel(metric.provider);
            const isExpanded = activeMetricKey === metric.provider;
            return (
              <article
                key={metric.provider}
                aria-label={`${provider} ${model} metrics`}
                className="group/tile relative min-w-0"
              >
                <button
                  type="button"
                  aria-expanded={isExpanded}
                  onClick={() =>
                    setActiveMetricKey((current) =>
                      current === metric.provider ? null : metric.provider,
                    )
                  }
                  className="flex h-14 w-full min-w-0 items-center justify-between gap-2 rounded-xl border border-emerald-700/20 bg-white px-3 py-2 text-left transition hover:border-emerald-500/50 hover:bg-emerald-50/70 dark:border-emerald-300/20 dark:bg-[#0e2018] dark:hover:border-emerald-400/40 dark:hover:bg-[#132a20]"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold" title={provider}>
                      {provider}
                    </span>
                    <span
                      className="mt-0.5 block truncate text-[11px] text-emerald-900/75 dark:text-emerald-100/75"
                      title={model}
                    >
                      {model}
                    </span>
                  </span>
                  <span className="shrink-0 rounded-lg bg-emerald-500/10 px-2 py-1 text-[10px] font-semibold text-emerald-800 dark:text-emerald-200">
                    {metric.sample_size} · {formatFailureRate(metric.failure_rate)}
                  </span>
                </button>

                <div
                  className={`absolute top-0 right-0 left-0 z-50 min-w-0 rounded-xl border border-emerald-500/40 bg-white/98 p-3 shadow-2xl backdrop-blur-md transition duration-150 dark:border-emerald-400/35 dark:bg-[#0e2018]/98 ${
                    isExpanded
                      ? "pointer-events-auto scale-100 opacity-100"
                      : "pointer-events-none scale-95 opacity-0 group-hover/tile:pointer-events-auto group-hover/tile:scale-100 group-hover/tile:opacity-100"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate font-semibold" title={provider}>
                        {provider}
                      </p>
                      <p className="mt-0.5 break-all text-emerald-900/75 dark:text-emerald-100/75">
                        {model}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setActiveMetricKey(null)}
                      aria-label={`Close ${provider} ${model} details`}
                      className="shrink-0 rounded-md px-1.5 py-0.5 text-[10px] font-medium text-emerald-800 hover:bg-emerald-500/15 dark:text-emerald-200"
                    >
                      Close
                    </button>
                  </div>
                  <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2">
                    <div>
                      <dt className="text-emerald-900 dark:text-emerald-100">Requests</dt>
                      <dd className="mt-0.5 font-medium">{metric.sample_size}</dd>
                    </div>
                    <div>
                      <dt className="text-emerald-900 dark:text-emerald-100">Failures</dt>
                      <dd className="mt-0.5 font-medium">
                        {formatFailureRate(metric.failure_rate)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-emerald-900 dark:text-emerald-100">P50 latency</dt>
                      <dd className="mt-0.5 font-medium">{formatLatency(metric.p50_latency_ms)}</dd>
                    </div>
                    <div>
                      <dt className="text-emerald-900 dark:text-emerald-100">P95 latency</dt>
                      <dd className="mt-0.5 font-medium">{formatLatency(metric.p95_latency_ms)}</dd>
                    </div>
                  </dl>
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        <p className="rounded-lg border border-emerald-700/15 bg-white/45 px-3 py-2 dark:border-emerald-300/15 dark:bg-black/10">
          Provider/model details are unavailable for these recent requests.
        </p>
      )}

      <div className="border-t border-emerald-700/15 pt-3 dark:border-emerald-300/15">
        <p className="font-semibold">Current conversation</p>
        {visibleConversationId ? (
          <div className="mt-2 flex min-w-0 flex-wrap items-center gap-2">
            <span className="shrink-0 text-emerald-900 dark:text-emerald-100">Conversation ID</span>
            <code className="min-w-0 flex-1 rounded-md bg-white/55 px-2 py-1 font-mono text-[11px] break-all select-all dark:bg-black/15">
              {visibleConversationId}
            </code>
            <button
              type="button"
              onClick={() => void copyConversationId()}
              aria-label="Copy conversation ID"
              className="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-md border border-emerald-700/20 bg-white/55 px-2.5 font-medium transition-colors hover:bg-white/90 focus-visible:ring-2 focus-visible:ring-emerald-500/60 focus-visible:outline-none dark:border-emerald-300/20 dark:bg-black/15 dark:hover:bg-black/25"
            >
              {visibleCopyStatus === "copied" ? (
                <Check aria-hidden="true" className="h-3.5 w-3.5" />
              ) : (
                <Copy aria-hidden="true" className="h-3.5 w-3.5" />
              )}
              {visibleCopyStatus === "copied" ? "Copied" : "Copy"}
            </button>
            <span
              role="status"
              aria-live="polite"
              className={
                visibleCopyStatus === "unavailable"
                  ? "w-full text-amber-800 dark:text-amber-200"
                  : "sr-only"
              }
            >
              {visibleCopyStatus === "copied"
                ? "Conversation ID copied."
                : visibleCopyStatus === "unavailable"
                  ? "Clipboard unavailable. Select the ID to copy it manually."
                  : ""}
            </span>
          </div>
        ) : (
          <p className="mt-2 text-emerald-900/75 dark:text-emerald-100/75">
            No conversation is selected.
          </p>
        )}
      </div>
    </div>
  );
}

export default function DeepSpaceOperationalSummary({
  summary,
  conversationId,
  className,
}: {
  summary: OperationalSummary;
  conversationId: string | null;
  className?: string;
}) {
  const [copyResult, setCopyResult] = useState<CopyResult | null>(null);
  const [activeMetricKey, setActiveMetricKey] = useState<string | null>(null);
  const detailsRef = useRef<HTMLDetailsElement | null>(null);
  const visibleConversationId = isRealConversationId(conversationId) ? conversationId : null;

  useEffect(() => {
    const closeIfOutside = (event: PointerEvent) => {
      const node = detailsRef.current;
      if (!node || !node.open) return;
      if (event.target instanceof Node && !node.contains(event.target)) {
        node.open = false;
      }
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      const node = detailsRef.current;
      if (event.key === "Escape" && node?.open) {
        node.open = false;
      }
    };
    window.addEventListener("pointerdown", closeIfOutside);
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      window.removeEventListener("pointerdown", closeIfOutside);
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, []);
  const visibleCopyStatus =
    visibleConversationId && copyResult?.conversationId === visibleConversationId
      ? copyResult.status
      : null;
  const providerMetrics = [...summary.providers].sort(
    (left, right) =>
      right.sample_size - left.sample_size || left.provider.localeCompare(right.provider),
  );

  const copyConversationId = async () => {
    if (!visibleConversationId) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard access is unavailable.");
      await navigator.clipboard.writeText(visibleConversationId);
      setCopyResult({ conversationId: visibleConversationId, status: "copied" });
    } catch {
      setCopyResult({ conversationId: visibleConversationId, status: "unavailable" });
    }
  };

  return (
    <details
      ref={detailsRef}
      className={`group relative z-30 mx-auto w-full max-w-4xl rounded-xl border border-emerald-500/40 bg-emerald-50/95 text-xs text-emerald-950 shadow-sm dark:border-emerald-500/30 dark:bg-[#0b1712] dark:text-emerald-100 ${className ?? "mb-3"}`}
    >
      <summary className="flex cursor-pointer list-none items-center gap-3 rounded-xl px-3 py-2 transition-colors outline-none hover:bg-emerald-100/60 focus-visible:ring-2 focus-visible:ring-emerald-500/60 dark:hover:bg-[#11241c] [&::-webkit-details-marker]:hidden">
        <span className="min-w-0 flex-1">
          {summary.sample_size > 0 ? (
            <span className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
              <span>
                Provider health · {summary.sample_size} recent requests ·{" "}
                {formatFailureRate(summary.failure_rate)} failures
              </span>
              <span className="whitespace-nowrap">
                p50 {formatLatency(summary.p50_latency_ms)} · p95{" "}
                {formatLatency(summary.p95_latency_ms)}
              </span>
            </span>
          ) : (
            <span>Provider health · No recent usage yet</span>
          )}
        </span>
        <span className="flex shrink-0 items-center gap-1.5 font-medium">
          Details
          <ChevronDown
            aria-hidden="true"
            className="h-4 w-4 transition-transform group-open:rotate-180"
          />
        </span>
      </summary>

      <div
        className={`absolute top-full right-0 left-0 z-50 mt-1.5 space-y-4 rounded-xl border border-emerald-500/40 bg-emerald-50/98 px-3 py-3 shadow-2xl backdrop-blur-md dark:border-emerald-500/30 dark:bg-[#0b1712]/98 ${
          providerMetrics.length > 18 ? "max-h-[75vh] overflow-y-auto" : "overflow-visible"
        }`}
      >
        <p className="text-emerald-900/85 dark:text-emerald-100/85">
          Recent usage from your account, not a live provider check. This includes up to the latest
          1,000 recorded requests. Latency percentiles include successful and failed requests; p50
          is the median and p95 is the 95th percentile. A dash means a valid percentile pair was
          unavailable.
        </p>

        {summary.sample_size === 0 ? (
          <p className="rounded-lg border border-emerald-700/20 bg-white px-3 py-2 dark:border-emerald-300/20 dark:bg-[#0e2018]">
            No recent usage yet. Provider statistics will appear after a model request is recorded.
          </p>
        ) : providerMetrics.length > 0 ? (
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {providerMetrics.map((metric) => {
              const { provider, model } = splitProviderModel(metric.provider);
              const isExpanded = activeMetricKey === metric.provider;
              return (
                <article
                  key={metric.provider}
                  aria-label={`${provider} ${model} metrics`}
                  className="group/tile relative min-w-0"
                >
                  <button
                    type="button"
                    aria-expanded={isExpanded}
                    onClick={() =>
                      setActiveMetricKey((current) =>
                        current === metric.provider ? null : metric.provider,
                      )
                    }
                    className="flex h-14 w-full min-w-0 items-center justify-between gap-2 rounded-xl border border-emerald-700/20 bg-white px-3 py-2 text-left transition hover:border-emerald-500/50 hover:bg-emerald-50/70 dark:border-emerald-300/20 dark:bg-[#0e2018] dark:hover:border-emerald-400/40 dark:hover:bg-[#132a20]"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold" title={provider}>
                        {provider}
                      </span>
                      <span
                        className="mt-0.5 block truncate text-[11px] text-emerald-900/75 dark:text-emerald-100/75"
                        title={model}
                      >
                        {model}
                      </span>
                    </span>
                    <span className="shrink-0 rounded-lg bg-emerald-500/10 px-2 py-1 text-[10px] font-semibold text-emerald-800 dark:text-emerald-200">
                      {metric.sample_size} · {formatFailureRate(metric.failure_rate)}
                    </span>
                  </button>

                  <div
                    className={`absolute top-0 right-0 left-0 z-50 min-w-0 rounded-xl border border-emerald-500/40 bg-white/98 p-3 shadow-2xl backdrop-blur-md transition duration-150 dark:border-emerald-400/35 dark:bg-[#0e2018]/98 ${
                      isExpanded
                        ? "pointer-events-auto scale-100 opacity-100"
                        : "pointer-events-none scale-95 opacity-0 group-hover/tile:pointer-events-auto group-hover/tile:scale-100 group-hover/tile:opacity-100"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate font-semibold" title={provider}>
                          {provider}
                        </p>
                        <p className="mt-0.5 break-all text-emerald-900/75 dark:text-emerald-100/75">
                          {model}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setActiveMetricKey(null)}
                        aria-label={`Close ${provider} ${model} details`}
                        className="shrink-0 rounded-md px-1.5 py-0.5 text-[10px] font-medium text-emerald-800 hover:bg-emerald-500/15 dark:text-emerald-200"
                      >
                        Close
                      </button>
                    </div>
                    <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2">
                      <div>
                        <dt className="text-emerald-900 dark:text-emerald-100">Requests</dt>
                        <dd className="mt-0.5 font-medium">{metric.sample_size}</dd>
                      </div>
                      <div>
                        <dt className="text-emerald-900 dark:text-emerald-100">Failures</dt>
                        <dd className="mt-0.5 font-medium">
                          {formatFailureRate(metric.failure_rate)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-emerald-900 dark:text-emerald-100">P50 latency</dt>
                        <dd className="mt-0.5 font-medium">
                          {formatLatency(metric.p50_latency_ms)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-emerald-900 dark:text-emerald-100">P95 latency</dt>
                        <dd className="mt-0.5 font-medium">
                          {formatLatency(metric.p95_latency_ms)}
                        </dd>
                      </div>
                    </dl>
                  </div>
                </article>
              );
            })}
          </div>
        ) : (
          <p className="rounded-lg border border-emerald-700/15 bg-white/45 px-3 py-2 dark:border-emerald-300/15 dark:bg-black/10">
            Provider/model details are unavailable for these recent requests.
          </p>
        )}

        <div className="border-t border-emerald-700/15 pt-3 dark:border-emerald-300/15">
          <p className="font-semibold">Current conversation</p>
          {visibleConversationId ? (
            <div className="mt-2 flex min-w-0 flex-wrap items-center gap-2">
              <span className="shrink-0 text-emerald-900 dark:text-emerald-100">
                Conversation ID
              </span>
              <code className="min-w-0 flex-1 rounded-md bg-white/55 px-2 py-1 font-mono text-[11px] break-all select-all dark:bg-black/15">
                {visibleConversationId}
              </code>
              <button
                type="button"
                onClick={() => void copyConversationId()}
                aria-label="Copy conversation ID"
                className="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-md border border-emerald-700/20 bg-white/55 px-2.5 font-medium transition-colors hover:bg-white/90 focus-visible:ring-2 focus-visible:ring-emerald-500/60 focus-visible:outline-none dark:border-emerald-300/20 dark:bg-black/15 dark:hover:bg-black/25"
              >
                {visibleCopyStatus === "copied" ? (
                  <Check aria-hidden="true" className="h-3.5 w-3.5" />
                ) : (
                  <Copy aria-hidden="true" className="h-3.5 w-3.5" />
                )}
                {visibleCopyStatus === "copied" ? "Copied" : "Copy"}
              </button>
              <span
                role="status"
                aria-live="polite"
                className={
                  visibleCopyStatus === "unavailable"
                    ? "w-full text-amber-800 dark:text-amber-200"
                    : "sr-only"
                }
              >
                {visibleCopyStatus === "copied"
                  ? "Conversation ID copied."
                  : visibleCopyStatus === "unavailable"
                    ? "Clipboard unavailable. Select the ID to copy it manually."
                    : ""}
              </span>
            </div>
          ) : (
            <p className="mt-2 text-emerald-900/75 dark:text-emerald-100/75">
              No conversation is selected.
            </p>
          )}
        </div>
      </div>
    </details>
  );
}
