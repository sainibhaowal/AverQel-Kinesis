import { AnimatePresence, motion } from "framer-motion";
import { memo, useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Download,
  FileJson,
  Gauge,
  LayoutGrid,
  LineChart as LineChartIcon,
  Pencil,
  Plus,
  PieChart as PieChartIcon,
  Radar,
  RotateCcw,
  ScanSearch,
  ScatterChart as ScatterChartIcon,
  ShieldCheck,
} from "lucide-react";

import {
  GaugeChartVisual,
  RadarChartVisual,
  StatRowVisual,
} from "@/app/components/ui/data-display/ExtraChartVisuals";

import type {
  StreamChartBlock,
  StreamChartPoint,
  StreamChartSeriesGroup,
} from "../../_lib/stream-protocol";

import {
  CHART_COLORS,
  CHART_SOURCE_METADATA_KEYS,
  withSynchronizedChartSource,
  normalizePoints,
  normalizeSeriesGroups,
  normalizePoint,
  getChartIcon,
  formatNumber,
  truncateLabel,
  toNumber,
  evaluateEquation,
  slugify,
  resolveChartView,
  type ChartBlockProps,
  type HoverPoint,
  type NormalizedPoint,
} from "../chart-block/chart-helpers";
import { ChartRenderer } from "../chart-block/ChartVisuals";

const ChartBlock = memo(function ChartBlock({ block, onChange, onSaveArtifact }: ChartBlockProps) {
  const chartAreaRef = useRef<HTMLDivElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const hoverLeaveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const activeHoverKey = useRef<string | null>(null);
  const [tooltipPosition, setTooltipPosition] = useState<{ left: number; top: number } | null>(
    null,
  );
  const [isEditing, setIsEditing] = useState(false);
  const [draftState, setDraftState] = useState<{
    blockId: string;
    series: StreamChartPoint[];
    equation: string | null;
  }>({ blockId: block.id, series: block.series, equation: block.equation ?? null });
  const [draftGroups, setDraftGroups] = useState<StreamChartSeriesGroup[]>(
    () => block.series_groups?.map((group) => ({ ...group, points: [...group.points] })) ?? [],
  );
  const [equationInput, setEquationInput] = useState(block.equation ?? "");
  const [equationError, setEquationError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const draftSeries = draftState.blockId === block.id ? draftState.series : block.series;
  const activeGroups =
    draftState.blockId === block.id
      ? draftGroups
      : (block.series_groups?.map((group) => ({ ...group, points: [...group.points] })) ?? []);
  const editingCurrentBlock = isEditing && draftState.blockId === block.id;

  const activeEquation =
    draftState.blockId === block.id ? draftState.equation : (block.equation ?? null);
  const activeBlock = editingCurrentBlock
    ? withSynchronizedChartSource({
        ...block,
        series: draftSeries,
        series_groups: activeGroups.length > 0 ? activeGroups : block.series_groups,
        equation: activeEquation,
      })
    : block;
  const plottablePointCount =
    normalizePoints(activeBlock).length ||
    (activeBlock.series_groups ?? []).reduce((count, group) => count + group.points.length, 0);
  const canRenderVisual = plottablePointCount > 1;
  const [manualView, setManualView] = useState<"chart" | "payload" | null>(null);
  const [activePoint, setActivePoint] = useState<HoverPoint | null>(null);
  const handlePointHover = useCallback((point: HoverPoint | null) => {
    if (hoverLeaveTimer.current !== null) {
      clearTimeout(hoverLeaveTimer.current);
      hoverLeaveTimer.current = null;
    }

    if (point) {
      const pointKey = `${point.label}:${point.value}:${point.x}:${point.y}:${point.z ?? ""}`;
      if (activeHoverKey.current === pointKey) return;
      activeHoverKey.current = pointKey;
      setActivePoint(point);
      return;
    }

    hoverLeaveTimer.current = setTimeout(() => {
      hoverLeaveTimer.current = null;
      activeHoverKey.current = null;
      setActivePoint(null);
      setTooltipPosition(null);
    }, 80);
  }, []);

  useEffect(
    () => () => {
      if (hoverLeaveTimer.current !== null) clearTimeout(hoverLeaveTimer.current);
    },
    [],
  );

  useLayoutEffect(() => {
    const boundary = chartAreaRef.current;
    const tooltip = tooltipRef.current;
    if (!activePoint || !boundary || !tooltip) return;

    const updatePosition = () => {
      const boundaryRect = boundary.getBoundingClientRect();
      const tooltipRect = tooltip.getBoundingClientRect();
      const margin = 8;
      const maxLeft = Math.max(margin, boundaryRect.width - tooltipRect.width - margin);
      const left = Math.max(margin, Math.min(activePoint.x - tooltipRect.width / 2, maxLeft));
      const topLimit = Math.max(margin, boundaryRect.height - tooltipRect.height - margin);
      const above = activePoint.y - tooltipRect.height - 12;
      const below = activePoint.y + 12;
      const preferredTop = above >= margin ? above : below;
      const top = Math.max(margin, Math.min(preferredTop, topLimit));

      setTooltipPosition((current) =>
        current?.left === left && current.top === top ? current : { left, top },
      );
    };

    updatePosition();
    window.addEventListener("resize", updatePosition);
    const resizeObserver =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(updatePosition);
    resizeObserver?.observe(boundary);
    resizeObserver?.observe(tooltip);

    return () => {
      window.removeEventListener("resize", updatePosition);
      resizeObserver?.disconnect();
    };
  }, [activePoint]);
  const icon = getChartIcon(block.chart_type);
  const chartTitle = block.title?.trim() || "Chart Data";
  const hasPayload = typeof block.raw_payload === "string" && block.raw_payload.trim().length > 0;
  const confidenceLabel =
    typeof block.confidence === "number" && block.confidence >= 0.9 ? "High fidelity" : "Heuristic";
  const view = resolveChartView({
    canRenderVisual,
    hasPayload,
    isStreaming: Boolean(block.is_streaming),
    manualView,
  });

  const downloadPayload = () => {
    const payload = JSON.stringify(
      {
        title: chartTitle,
        chart_type: activeBlock.chart_type,
        series: activeBlock.series,
        series_groups: activeBlock.series_groups,
        annotations: activeBlock.annotations,
        legend: activeBlock.legend,
        secondary_y_label: activeBlock.secondary_y_label,
        x_key: activeBlock.x_key,
        y_key: activeBlock.y_key,
        z_key: activeBlock.z_key,
        equation: activeBlock.equation,
      },
      null,
      2,
    );
    const url = URL.createObjectURL(new Blob([payload], { type: "application/json" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${slugify(chartTitle) || "chart"}.json`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const updatePoint = (index: number, key: "label" | "value", value: string) => {
    setDraftState((current) => ({
      blockId: block.id,
      series: (current.blockId === block.id ? current.series : block.series).map(
        (point, pointIndex) =>
          pointIndex === index
            ? {
                ...point,
                [key]: key === "value" ? (value === "" ? 0 : Number(value)) : value,
              }
            : point,
      ),
      equation: current.blockId === block.id ? current.equation : (block.equation ?? null),
    }));
  };

  const resetDraft = () => {
    setDraftState({ blockId: block.id, series: block.series, equation: block.equation ?? null });
    setDraftGroups(
      block.series_groups?.map((group) => ({ ...group, points: [...group.points] })) ?? [],
    );
    setEquationInput(block.equation ?? "");
    setEquationError(null);
    setIsEditing(false);
  };

  const toggleEditing = () => {
    if (!isEditing || draftState.blockId !== block.id) {
      setDraftState({ blockId: block.id, series: block.series, equation: block.equation ?? null });
      setDraftGroups(
        block.series_groups?.map((group) => ({ ...group, points: [...group.points] })) ?? [],
      );
      setEquationInput(block.equation ?? "");
      setEquationError(null);
    }
    setIsEditing((current) => !current);
  };

  const commitEditing = async () => {
    if (editingCurrentBlock) {
      const nextBlock = withSynchronizedChartSource({
        ...block,
        series: draftSeries,
        series_groups: activeGroups.length > 0 ? activeGroups : block.series_groups,
        equation: activeEquation,
        revision: (block.revision ?? 0) + 1,
      });
      setSaveError(null);
      setIsSaving(true);
      try {
        const saved = await onChange?.(nextBlock);
        if (saved === false) {
          setSaveError("Chart changes could not be saved. Try again.");
          return;
        }
      } catch {
        setSaveError("Chart changes could not be saved. Try again.");
        return;
      } finally {
        setIsSaving(false);
      }
    }
    setManualView("chart");
    setIsEditing(false);
  };

  return (
    <section className="theme-panel relative w-full min-w-0 overflow-hidden rounded-[1.8rem] shadow-[0_24px_70px_-44px_rgba(8,47,73,0.16)] dark:shadow-[0_24px_70px_-44px_rgba(8,47,73,0.82)]">
      <div className="border-b border-black/5 px-5 py-4 sm:px-6 dark:border-white/8">
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-3">
              <div className="bg-primary/10 text-primary border-primary/15 flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl border">
                {icon}
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h4 className="visual-chart-title text-foreground m-0 text-[15px] leading-5 font-semibold tracking-[-0.015em]">
                    {chartTitle}
                  </h4>
                  <span className="theme-accent-pill rounded-full px-2.5 py-1 text-[10px] font-semibold tracking-[0.16em] uppercase">
                    {block.chart_type}
                  </span>
                  {block.is_streaming ? (
                    <span className="rounded-full border border-amber-500/20 bg-amber-500/10 px-2.5 py-1 text-[10px] font-semibold tracking-[0.16em] text-amber-700 uppercase dark:text-amber-200">
                      live
                    </span>
                  ) : null}
                </div>
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                onClick={downloadPayload}
                className="visual-block-action inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11px] font-medium"
                aria-label="Download chart data"
                title="Download chart data"
              >
                <Download className="h-3.5 w-3.5" /> Data
              </button>
              {onSaveArtifact ? (
                <button
                  type="button"
                  onClick={() => void onSaveArtifact(withSynchronizedChartSource(activeBlock))}
                  className="visual-block-action inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11px] font-medium"
                  aria-label="Save chart artifact"
                >
                  Save artifact
                </button>
              ) : null}
              {!block.is_streaming ? (
                <button
                  type="button"
                  onClick={editingCurrentBlock ? () => void commitEditing() : toggleEditing}
                  disabled={isSaving}
                  aria-busy={isSaving}
                  className={`visual-block-action inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11px] font-medium ${editingCurrentBlock ? "visual-block-action--active" : ""}`}
                >
                  <Pencil className="h-3.5 w-3.5" />
                  {editingCurrentBlock ? (isSaving ? "Saving…" : "Done") : "Edit data"}
                </button>
              ) : null}
              {hasPayload ? (
                <div className="visual-block-action-group">
                  <button
                    type="button"
                    onClick={() => setManualView("chart")}
                    disabled={!canRenderVisual}
                    className={`visual-block-action-segment rounded-lg px-3 py-1.5 text-[11px] font-medium transition ${
                      view === "chart"
                        ? "visual-block-action--active shadow-sm"
                        : "hover:text-foreground"
                    }`}
                  >
                    Visual
                  </button>
                  <button
                    type="button"
                    onClick={() => setManualView("payload")}
                    className={`visual-block-action-segment rounded-lg px-3 py-1.5 text-[11px] font-medium transition ${
                      view === "payload"
                        ? "visual-block-action--active shadow-sm"
                        : "hover:text-foreground"
                    }`}
                  >
                    Payload
                  </button>
                </div>
              ) : null}
            </div>
          </div>
          <div className="text-foreground/60 flex flex-wrap items-center gap-3 text-xs sm:ml-[3.25rem]">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="text-primary h-3.5 w-3.5" />
              {confidenceLabel}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5" />
              {block.series.length} points
            </span>
            {block.parser_source ? (
              <span className="inline-flex items-center gap-1.5 capitalize">
                <ScanSearch className="h-3.5 w-3.5" />
                {block.parser_source}
              </span>
            ) : null}
          </div>
        </div>
      </div>

      <div className="min-w-0 px-4 py-4 sm:px-6">
        {editingCurrentBlock ? (
          <div className="bg-background/55 mb-5 rounded-[1.3rem] border border-black/5 p-4 dark:border-white/8">
            <div className="mb-3 flex items-center justify-between gap-3">
              <div className="text-foreground/65 text-xs font-semibold tracking-[0.14em] uppercase">
                Editable data
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={resetDraft}
                  className="visual-block-action inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px]"
                >
                  <RotateCcw className="h-3 w-3" /> Reset
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setDraftState((current) => {
                      const series = current.blockId === block.id ? current.series : block.series;
                      return {
                        blockId: block.id,
                        series: [...series, { label: `Point ${series.length + 1}`, value: 0 }],
                        equation:
                          current.blockId === block.id
                            ? current.equation
                            : (block.equation ?? null),
                      };
                    })
                  }
                  className="visual-block-action inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px]"
                >
                  <Plus className="h-3 w-3" /> Add point
                </button>
              </div>
            </div>
            {activeGroups.length > 0 ? (
              <div className="mb-4 space-y-3">
                <div className="text-foreground/55 text-[10px] font-semibold tracking-[0.12em] uppercase">
                  Named series
                </div>
                {activeGroups.map((group, groupIndex) => (
                  <div
                    key={`${block.id}-group-${group.name}-${groupIndex}`}
                    className="border-glass-border bg-background/45 rounded-xl border p-3"
                  >
                    <div className="mb-2 grid gap-2 sm:grid-cols-[minmax(0,1fr)_7rem_auto_auto]">
                      <input
                        aria-label={`Series ${groupIndex + 1} name`}
                        value={group.name}
                        onChange={(event) =>
                          setDraftGroups((current) =>
                            current.map((item, index) =>
                              index === groupIndex ? { ...item, name: event.target.value } : item,
                            ),
                          )
                        }
                        className="border-glass-border bg-background/70 text-foreground min-w-0 rounded-lg border px-2.5 py-2 text-xs outline-none"
                      />
                      <select
                        aria-label={`Series ${groupIndex + 1} axis`}
                        value={group.axis ?? "left"}
                        onChange={(event) =>
                          setDraftGroups((current) =>
                            current.map((item, index) =>
                              index === groupIndex
                                ? { ...item, axis: event.target.value as "left" | "right" }
                                : item,
                            ),
                          )
                        }
                        className="border-glass-border bg-background/70 text-foreground rounded-lg border px-2.5 py-2 text-xs outline-none"
                      >
                        <option value="left">Left axis</option>
                        <option value="right">Right axis</option>
                      </select>
                      <input
                        aria-label={`Series ${groupIndex + 1} color`}
                        type="text"
                        value={group.color ?? CHART_COLORS[groupIndex % CHART_COLORS.length]}
                        placeholder="CSS color"
                        onChange={(event) =>
                          setDraftGroups((current) =>
                            current.map((item, index) =>
                              index === groupIndex ? { ...item, color: event.target.value } : item,
                            ),
                          )
                        }
                        className="border-glass-border bg-background/70 text-foreground h-9 w-28 rounded-lg border px-2.5 py-2 text-xs outline-none"
                      />
                      <label className="text-foreground/65 inline-flex items-center gap-1.5 text-xs">
                        <input
                          type="checkbox"
                          checked={group.visible !== false}
                          onChange={(event) =>
                            setDraftGroups((current) =>
                              current.map((item, index) =>
                                index === groupIndex
                                  ? { ...item, visible: event.target.checked }
                                  : item,
                              ),
                            )
                          }
                        />
                        Visible
                      </label>
                    </div>
                    <div className="grid gap-2 sm:grid-cols-2">
                      {group.points.map((point, pointIndex) => (
                        <div
                          key={`${group.name}-${pointIndex}`}
                          className="grid grid-cols-[minmax(0,1fr)_7rem] gap-2"
                        >
                          <input
                            aria-label={`Series ${groupIndex + 1} point ${pointIndex + 1} label`}
                            value={String(point.label ?? "")}
                            onChange={(event) =>
                              setDraftGroups((current) =>
                                current.map((item, index) =>
                                  index === groupIndex
                                    ? {
                                        ...item,
                                        points: item.points.map((candidate, candidateIndex) =>
                                          candidateIndex === pointIndex
                                            ? { ...candidate, label: event.target.value }
                                            : candidate,
                                        ),
                                      }
                                    : item,
                                ),
                              )
                            }
                            className="border-glass-border bg-background/70 text-foreground min-w-0 rounded-lg border px-2.5 py-2 text-xs outline-none"
                          />
                          <input
                            aria-label={`Series ${groupIndex + 1} point ${pointIndex + 1} value`}
                            inputMode="decimal"
                            type="number"
                            value={String(point.value ?? 0)}
                            onChange={(event) =>
                              setDraftGroups((current) =>
                                current.map((item, index) =>
                                  index === groupIndex
                                    ? {
                                        ...item,
                                        points: item.points.map((candidate, candidateIndex) =>
                                          candidateIndex === pointIndex
                                            ? {
                                                ...candidate,
                                                value:
                                                  event.target.value === ""
                                                    ? 0
                                                    : Number(event.target.value),
                                              }
                                            : candidate,
                                        ),
                                      }
                                    : item,
                                ),
                              )
                            }
                            className="border-glass-border bg-background/70 text-foreground rounded-lg border px-2.5 py-2 text-xs outline-none"
                          />
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : null}
            <div className="mb-3 grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto]">
              <div>
                <label
                  htmlFor={`equation-${block.id}`}
                  className="text-foreground/55 mb-1 block text-[10px] font-semibold tracking-[0.12em] uppercase"
                >
                  Live equation (x → y)
                </label>
                <input
                  id={`equation-${block.id}`}
                  value={equationInput}
                  onChange={(event) => setEquationInput(event.target.value)}
                  placeholder="y = 2*x + 1"
                  className="border-glass-border bg-background/70 text-foreground focus:ring-primary/30 w-full rounded-lg border px-2.5 py-2 text-xs outline-none focus:ring-2"
                />
                {equationError ? (
                  <p className="mt-1 text-[11px] text-rose-500">{equationError}</p>
                ) : (
                  <p className="text-foreground/45 mt-1 text-[10px]">
                    Supports +, −, ×, ÷, powers, parentheses and x.
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => {
                  const expression = equationInput.trim();
                  if (!expression) {
                    setEquationError(null);
                    setDraftState((current) => ({ ...current, blockId: block.id, equation: null }));
                    setManualView("chart");
                    setSaveError(null);
                    return;
                  }
                  const nextSeries = draftSeries.map((point, index) => {
                    const x = toNumber(point.x ?? point.label);
                    return {
                      ...point,
                      value: evaluateEquation(expression, Number.isFinite(x) ? x : index),
                    };
                  });
                  if (nextSeries.some((point) => !Number.isFinite(point.value))) {
                    setEquationError("Use a safe numeric equation such as y = 2*x + 1.");
                    return;
                  }
                  setEquationError(null);
                  setDraftState({ blockId: block.id, series: nextSeries, equation: expression });
                  setManualView("chart");
                  setSaveError(null);
                }}
                className="visual-block-action self-end rounded-lg px-3 py-2 text-[11px]"
              >
                Recalculate
              </button>
            </div>
            {saveError ? (
              <p className="mb-3 text-[11px] text-rose-500" role="alert">
                {saveError}
              </p>
            ) : null}
            <div className="grid gap-2 sm:grid-cols-2">
              {draftSeries.map((point, index) => (
                <div
                  key={`${index}-${String(point.label)}`}
                  className="grid grid-cols-[minmax(0,1fr)_7rem] gap-2"
                >
                  <input
                    aria-label={`Chart point ${index + 1} label`}
                    value={String(point.label ?? "")}
                    onChange={(event) => updatePoint(index, "label", event.target.value)}
                    className="border-glass-border bg-background/70 text-foreground focus:ring-primary/30 min-w-0 rounded-lg border px-2.5 py-2 text-xs outline-none focus:ring-2"
                  />
                  <input
                    aria-label={`Chart point ${index + 1} value`}
                    inputMode="decimal"
                    type="number"
                    value={String(point.value ?? 0)}
                    onChange={(event) => updatePoint(index, "value", event.target.value)}
                    className="border-glass-border bg-background/70 text-foreground focus:ring-primary/30 rounded-lg border px-2.5 py-2 text-xs outline-none focus:ring-2"
                  />
                </div>
              ))}
            </div>
          </div>
        ) : null}
        <div ref={chartAreaRef} className="relative min-w-0" data-chart-tooltip-boundary>
          {view === "payload" && hasPayload ? (
            <div className="bg-background/55 rounded-[1.3rem] border border-black/5 p-4 dark:border-white/8">
              <div className="text-foreground/55 mb-3 flex items-center gap-2 border-b border-black/5 pb-2 text-xs dark:border-white/8">
                <FileJson className="h-4 w-4" />
                <span>{block.is_streaming ? "Streaming payload" : "Raw payload"}</span>
              </div>
              <pre className="text-foreground/76 overflow-auto text-[11px] leading-6 break-words whitespace-pre-wrap">
                {activeBlock.raw_payload}
              </pre>
            </div>
          ) : (
            <ChartRenderer block={activeBlock} onHover={handlePointHover} onChange={onChange} />
          )}

          <AnimatePresence initial={false}>
            {activePoint ? (
              <motion.div
                ref={tooltipRef}
                initial={{ opacity: 0, scale: 0.98, y: 4 }}
                animate={{ opacity: 1, scale: 1, y: 0 }}
                exit={{ opacity: 0, scale: 0.98, y: 2 }}
                transition={{ duration: 0.14, ease: "easeOut" }}
                role="tooltip"
                className="averqel-tooltip-surface pointer-events-none absolute z-50 flex max-w-[calc(100%-1rem)] min-w-[140px] flex-col rounded-xl border p-3"
                style={{
                  left: tooltipPosition?.left ?? 0,
                  top: tooltipPosition?.top ?? 0,
                  visibility: tooltipPosition ? "visible" : "hidden",
                  transition: "left 120ms ease-out, top 120ms ease-out",
                }}
              >
                <p className="text-foreground/60 border-glass-border mb-2 border-b pb-1 text-[10px] font-bold tracking-[0.15em] break-words uppercase">
                  {activePoint.label}
                </p>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-8">
                    <span className="text-foreground/70 flex items-center gap-1.5 font-mono text-[10px]">
                      <span
                        className="h-1.5 w-1.5 rounded-full"
                        style={{ backgroundColor: activePoint.color }}
                      />
                      Value:
                    </span>
                    <span className="text-primary font-mono text-sm font-bold">
                      {formatNumber(activePoint.value)}
                    </span>
                  </div>

                  {activePoint.z !== undefined ? (
                    <div className="border-glass-border mt-1.5 flex items-center justify-between border-t pt-1.5">
                      <span className="text-foreground/60 font-mono text-[9px] tracking-tighter uppercase">
                        Magnitude (Z):
                      </span>
                      <span className="text-foreground/70 font-mono text-xs">{activePoint.z}</span>
                    </div>
                  ) : null}
                </div>
              </motion.div>
            ) : null}
          </AnimatePresence>
        </div>
        {activeBlock.equation ? (
          <div className="border-glass-border bg-background/45 text-foreground/75 mt-5 rounded-xl border px-4 py-3 font-mono text-sm">
            <span className="text-foreground/45 mr-2 text-[10px] font-semibold tracking-[0.14em] uppercase">
              Equation
            </span>
            {activeBlock.equation}
          </div>
        ) : null}
      </div>

      <div className="text-foreground/52 border-t border-black/5 px-5 py-3 text-[11px] sm:px-6 dark:border-white/8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="inline-flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5" />
            {typeof block.confidence === "number"
              ? `Confidence ${Math.round(block.confidence * 100)}%`
              : "Confidence not provided"}
          </span>
          {block.fields && block.fields.length > 0 ? (
            <span className="truncate">Fields: {block.fields.join(", ")}</span>
          ) : null}
        </div>
      </div>
    </section>
  );
});

export default ChartBlock;
