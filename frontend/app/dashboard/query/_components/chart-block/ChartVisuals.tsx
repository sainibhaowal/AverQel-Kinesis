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
  normalizePoints,
  normalizeSeriesGroups,
  normalizePoint,
  formatNumber,
  truncateLabel,
  toNumber,
  describeArc,
  polarToCartesian,
  type HoverPoint,
  type NormalizedPoint,
} from "./chart-helpers";

export const ChartRenderer = memo(function ChartRenderer({
  block,
  onHover,
  onChange,
}: {
  block: StreamChartBlock;
  onHover: (
    point: { label: string; value: number; color: string; x: number; y: number } | null,
  ) => void;
  onChange?: (block: StreamChartBlock) => void | boolean | Promise<void | boolean>;
}) {
  const points = normalizePoints(block);
  const groups = normalizeSeriesGroups(block);
  if (points.length === 0 && groups.length === 0) {
    return (
      <div className="text-foreground/45 flex h-[280px] items-center justify-center rounded-[1.3rem] border border-dashed border-black/10 text-sm dark:border-white/10">
        Empty dataset
      </div>
    );
  }

  if (
    groups.length > 1 &&
    block.chart_type !== "pie" &&
    block.chart_type !== "radar-chart" &&
    block.chart_type !== "gauge-chart" &&
    block.chart_type !== "stat-row"
  ) {
    return (
      <MultiSeriesChart
        block={block}
        groups={groups}
        mode={block.chart_type}
        onHover={onHover}
        onChange={onChange}
      />
    );
  }

  switch (block.chart_type) {
    case "line":
      return <CartesianSvgChart block={block} points={points} mode="line" onHover={onHover} />;
    case "area":
      return <CartesianSvgChart block={block} points={points} mode="area" onHover={onHover} />;
    case "scatter":
      return <CartesianSvgChart block={block} points={points} mode="scatter" onHover={onHover} />;
    case "pie":
      return <PieVisual block={block} points={points} onHover={onHover} />;
    case "radar-chart":
      return <RadarChartVisual points={points} onHover={onHover} />;
    case "gauge-chart":
      return <GaugeChartVisual points={points} onHover={onHover} />;
    case "stat-row":
      return <StatRowVisual points={points} />;
    case "bar":
      return <CartesianSvgChart block={block} points={points} mode="bar" onHover={onHover} />;
    default:
      return <CartesianSvgChart block={block} points={points} mode="line" onHover={onHover} />;
  }
});

export type NormalizedSeries = {
  name: string;
  points: NormalizedPoint[];
  color: string;
  axis: "left" | "right";
  visible?: boolean;
};

export function MultiSeriesChart({
  block,
  groups,
  mode,
  onHover,
  onChange,
}: {
  block: StreamChartBlock;
  groups: NormalizedSeries[];
  mode: StreamChartBlock["chart_type"];
  onHover: (point: HoverPoint | null) => void;
  onChange?: (block: StreamChartBlock) => void | boolean | Promise<void | boolean>;
}) {
  const [hidden, setHidden] = useState<Set<string>>(
    () => new Set(groups.filter((group) => group.visible === false).map((group) => group.name)),
  );
  const chartId = useId().replace(/:/g, "");
  const svgRef = useRef<SVGSVGElement>(null);
  const width = 680;
  const height = 320;
  const padding = { top: 34, right: 58, bottom: 54, left: 58 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const visibleGroups = groups.filter((group) => !hidden.has(group.name));
  const labels = Array.from(
    new Set(groups.flatMap((group) => group.points.map((point) => point.label))),
  );
  const leftValues = visibleGroups
    .filter((group) => group.axis === "left")
    .flatMap((group) => group.points.map((point) => point.value));
  const rightValues = visibleGroups
    .filter((group) => group.axis === "right")
    .flatMap((group) => group.points.map((point) => point.value));
  const leftMax = Math.max(...leftValues, mode === "bar" ? 0 : 1);
  const leftMin = Math.min(...leftValues, 0);
  const leftSpan = Math.max(leftMax - leftMin, 0.1);
  const rightMax = Math.max(...rightValues, mode === "bar" ? 0 : 1);
  const rightMin = Math.min(...rightValues, 0);
  const rightSpan = Math.max(rightMax - rightMin, 0.1);
  const xFor = (index: number) =>
    padding.left + (labels.length <= 1 ? plotWidth / 2 : (index / (labels.length - 1)) * plotWidth);
  const barXFor = (index: number) =>
    padding.left + ((index + 0.5) / Math.max(labels.length, 1)) * plotWidth;
  const categoryXFor = mode === "bar" ? barXFor : xFor;
  const barWidth = Math.min(
    ((plotWidth / Math.max(labels.length, 1)) * 0.72) / Math.max(visibleGroups.length, 1),
    40,
  );
  const yFor = (value: number, axis: "left" | "right") => {
    const min = axis === "right" ? rightMin : leftMin;
    const span = axis === "right" ? rightSpan : leftSpan;
    return padding.top + plotHeight - ((value - min) / span) * plotHeight;
  };
  const ticks = Array.from({ length: 4 }, (_, index) => {
    const value = leftMin + ((3 - index) / 3) * leftSpan;
    return { value, y: padding.top + (index / 3) * plotHeight };
  });
  const pointFor = (group: NormalizedSeries, point: NormalizedPoint) => {
    const index = labels.indexOf(point.label);
    const groupOffset =
      mode === "bar"
        ? (visibleGroups.indexOf(group) - (visibleGroups.length - 1) / 2) * barWidth
        : 0;
    return {
      ...point,
      x: categoryXFor(Math.max(index, 0)) + groupOffset,
      y: yFor(point.value, group.axis),
    };
  };
  const hover = (group: NormalizedSeries, point: ReturnType<typeof pointFor>) => {
    const svg = svgRef.current;
    const parent = svg?.closest("[data-chart-tooltip-boundary]");
    const matrix = svg?.getScreenCTM();
    if (!svg || !parent || !matrix) return;
    const svgPoint = svg.createSVGPoint();
    svgPoint.x = point.x;
    svgPoint.y = point.y;
    const screen = svgPoint.matrixTransform(matrix);
    const rect = parent.getBoundingClientRect();
    onHover({
      label: `${group.name} · ${point.label}`,
      value: point.value,
      color: group.color,
      x: screen.x - rect.left,
      y: screen.y - rect.top,
      z: point.z,
    });
  };

  return (
    <div className="min-w-0 space-y-4">
      <div className="bg-background/55 relative min-w-0 overflow-x-auto rounded-[1.3rem] border border-black/5 p-4 dark:border-white/8">
        <div className="h-[360px] w-full">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${width} ${height}`}
            className="h-full w-full"
            role="img"
            aria-label={block.title ?? "Chart"}
          >
            <defs>
              <filter id={`${chartId}-glow`} x="-20%" y="-20%" width="140%" height="140%">
                <feGaussianBlur stdDeviation="3.5" result="blur" />
                <feComposite in="SourceGraphic" in2="blur" operator="over" />
              </filter>
            </defs>
            {ticks.map((tick, index) => (
              <g key={`${block.id}-multi-tick-${index}`}>
                <line
                  x1={padding.left}
                  x2={width - padding.right}
                  y1={tick.y}
                  y2={tick.y}
                  stroke="currentColor"
                  strokeOpacity="0.08"
                  strokeDasharray={index === 3 ? "0" : "4 4"}
                />
                <text
                  x={padding.left - 10}
                  y={tick.y + 4}
                  textAnchor="end"
                  className="fill-current text-[10px]"
                  opacity="0.5"
                >
                  {formatNumber(tick.value)}
                </text>
                {rightValues.length > 0 ? (
                  <text
                    x={width - padding.right + 10}
                    y={tick.y + 4}
                    className="fill-current text-[10px]"
                    opacity="0.5"
                  >
                    {formatNumber(rightMin + ((3 - index) / 3) * rightSpan)}
                  </text>
                ) : null}
              </g>
            ))}
            <line
              x1={padding.left}
              x2={padding.left}
              y1={padding.top}
              y2={padding.top + plotHeight}
              stroke="currentColor"
              strokeOpacity="0.2"
            />
            {rightValues.length > 0 ? (
              <line
                x1={width - padding.right}
                x2={width - padding.right}
                y1={padding.top}
                y2={padding.top + plotHeight}
                stroke="currentColor"
                strokeOpacity="0.2"
              />
            ) : null}
            <line
              x1={padding.left}
              x2={width - padding.right}
              y1={padding.top + plotHeight}
              y2={padding.top + plotHeight}
              stroke="currentColor"
              strokeOpacity="0.2"
            />
            {visibleGroups.map((group) => {
              const coords = group.points.map((point) => pointFor(group, point));
              const polyline = coords.map((point) => `${point.x},${point.y}`).join(" ");
              if (mode === "bar") {
                const groupIndex = visibleGroups.indexOf(group);
                return coords.map((point) => {
                  const labelIndex = labels.indexOf(point.label);
                  const x =
                    categoryXFor(labelIndex) +
                    (groupIndex - (visibleGroups.length - 1) / 2) * barWidth;
                  const baseline = yFor(0, group.axis);
                  return (
                    <rect
                      key={`${group.name}-${point.label}`}
                      x={x - barWidth / 2}
                      y={Math.min(point.y, baseline)}
                      width={barWidth}
                      height={Math.abs(baseline - point.y)}
                      rx="4"
                      fill={group.color}
                      fillOpacity="0.78"
                      onMouseEnter={() => hover(group, point)}
                      onMouseLeave={() => onHover(null)}
                      className="cursor-pointer hover:opacity-80"
                    />
                  );
                });
              }
              return (
                <g key={group.name}>
                  {mode === "area" ? (
                    <path
                      d={[
                        `M ${coords[0]?.x ?? padding.left} ${padding.top + plotHeight}`,
                        ...coords.map((point) => `L ${point.x} ${point.y}`),
                        `L ${coords.at(-1)?.x ?? padding.left} ${padding.top + plotHeight}`,
                        "Z",
                      ].join(" ")}
                      fill={group.color}
                      fillOpacity="0.12"
                    />
                  ) : null}
                  <polyline
                    points={polyline}
                    fill="none"
                    stroke={group.color}
                    strokeWidth="3"
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  />
                  {coords.map((point) => (
                    <circle
                      key={`${group.name}-point-${point.label}`}
                      cx={point.x}
                      cy={point.y}
                      r={
                        mode === "scatter" ? 6 + Math.min(Math.abs(point.z ?? point.value), 14) : 5
                      }
                      fill={group.color}
                      stroke="white"
                      strokeWidth="2"
                      filter={mode === "scatter" ? `url(#${chartId}-glow)` : undefined}
                      onMouseEnter={() => hover(group, point)}
                      onMouseLeave={() => onHover(null)}
                      className="cursor-pointer"
                    />
                  ))}
                </g>
              );
            })}
            {labels.map((label, index) => (
              <text
                key={`${block.id}-multi-label-${label}`}
                x={categoryXFor(index)}
                y={padding.top + plotHeight + 22}
                textAnchor="middle"
                className="fill-current text-[10px]"
                opacity="0.6"
              >
                {truncateLabel(label)}
              </text>
            ))}
            {block.annotations?.map((annotation) => {
              const index = labels.indexOf(String(annotation.x));
              if (index < 0) return null;
              const x = categoryXFor(index);
              return (
                <g key={`${block.id}-annotation-${annotation.label}-${annotation.x}`}>
                  <line
                    x1={x}
                    x2={x}
                    y1={padding.top}
                    y2={padding.top + plotHeight}
                    stroke={annotation.color ?? "currentColor"}
                    strokeDasharray="3 3"
                    opacity="0.5"
                  />
                  <text
                    x={x + 5}
                    y={padding.top + 12}
                    className="fill-current text-[10px]"
                    opacity="0.75"
                  >
                    {annotation.label}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      </div>
      {block.legend !== false ? (
        <div className="flex flex-wrap gap-2">
          {groups.map((group) => (
            <button
              key={group.name}
              type="button"
              onClick={() => {
                const next = new Set(hidden);
                if (next.has(group.name)) next.delete(group.name);
                else next.add(group.name);
                setHidden(next);
                void onChange?.({
                  ...block,
                  series_groups: (block.series_groups ?? []).map((item) =>
                    item.name === group.name ? { ...item, visible: !next.has(group.name) } : item,
                  ),
                  revision: (block.revision ?? 0) + 1,
                });
              }}
              className={`visual-block-action inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs ${hidden.has(group.name) ? "opacity-40" : ""}`}
            >
              <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: group.color }} />
              {group.name}
              {group.axis === "right" ? " · right axis" : ""}
            </button>
          ))}
        </div>
      ) : null}
      {block.secondary_y_label && rightValues.length > 0 ? (
        <p className="text-foreground/50 text-xs">Secondary axis: {block.secondary_y_label}</p>
      ) : null}
    </div>
  );
}

// BarVisual was horizontal HTML bars.
// We now use CartesianSvgChart for vertical 'Premium' SVG bars.

export function CartesianSvgChart({
  block,
  points,
  mode,
  onHover,
}: {
  block: StreamChartBlock;
  points: NormalizedPoint[];
  mode: "line" | "area" | "scatter" | "bar";
  onHover: (p: HoverPoint | null) => void;
}) {
  const chartId = useId().replace(/:/g, "");
  const containerRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const width = 680;
  const height = 300;
  const padding = { top: 30, right: 30, bottom: 50, left: 55 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const xAxisLabel = block.x_label?.trim() || "Timeline / Category";
  const yAxisLabel = block.y_label?.trim() || "Metric";

  const maxValue = Math.max(...points.map((p) => p.value), mode === "bar" ? 0 : 1);
  const minValue = Math.min(...points.map((p) => p.value), 0);
  const valueSpan = Math.max(maxValue - minValue, 0.1); // Prevent division by zero
  const maxZ = Math.max(...points.map((p) => p.z ?? 0), 0.1);

  const coords = points.map((point, index) => {
    const x =
      mode === "bar"
        ? padding.left + ((index + 0.5) / Math.max(points.length, 1)) * plotWidth
        : padding.left +
          (points.length === 1 ? plotWidth / 2 : (index / (points.length - 1)) * plotWidth);
    const y = padding.top + plotHeight - ((point.value - minValue) / valueSpan) * plotHeight;
    const radius =
      mode === "scatter"
        ? 6 + (((point.z ?? point.value) / Math.max(maxZ, maxValue)) * 14 || 0)
        : 6;
    return { ...point, x, y, radius };
  });

  const polyline = coords.map((p) => `${p.x},${p.y}`).join(" ");
  const areaPath = [
    `M ${coords[0]?.x ?? padding.left} ${padding.top + plotHeight}`,
    ...coords.map((p) => `L ${p.x} ${p.y}`),
    `L ${coords[coords.length - 1]?.x ?? padding.left} ${padding.top + plotHeight}`,
    "Z",
  ].join(" ");

  const yTicks = Array.from({ length: 4 }, (_, index) => {
    const value = minValue + ((3 - index) / 3) * valueSpan;
    const y = padding.top + (index / 3) * plotHeight;
    return { value, y };
  });

  // Precise mapping from SVG coordinate to ChartBlock container coordinate
  const handlePointHover = (point: (typeof coords)[0], index: number) => {
    if (svgRef.current && containerRef.current) {
      const svg = svgRef.current;
      const chartContainer = containerRef.current.closest("[data-chart-tooltip-boundary]");
      if (!chartContainer) return;

      const containerRect = chartContainer.getBoundingClientRect();
      const pointInSvg = svg.createSVGPoint();
      pointInSvg.x = point.x;
      pointInSvg.y = point.y;

      const screenPoint = pointInSvg.matrixTransform(svg.getScreenCTM()!);

      onHover({
        label: point.label,
        value: point.value,
        color: CHART_COLORS[index % CHART_COLORS.length],
        x: screenPoint.x - containerRect.left,
        y: screenPoint.y - containerRect.top,
        z: point.z,
      });
    }
  };

  return (
    <div className="min-w-0 space-y-5">
      <div
        ref={containerRef}
        className="bg-background/55 relative min-w-0 overflow-x-auto rounded-[1.3rem] border border-black/5 p-4 dark:border-white/8"
      >
        <div className="h-[340px] w-full">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${width} ${height}`}
            className="h-full w-full"
            role="img"
            aria-label={block.title ?? "Chart"}
          >
            <defs>
              <linearGradient id={`${chartId}-area`} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor={CHART_COLORS[1]} stopOpacity="0.45" />
                <stop offset="100%" stopColor={CHART_COLORS[2]} stopOpacity="0.05" />
              </linearGradient>
              <linearGradient id={`${chartId}-bar`} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor={CHART_COLORS[0]} stopOpacity="0.8" />
                <stop offset="100%" stopColor={CHART_COLORS[0]} stopOpacity="0.1" />
              </linearGradient>
              <filter id={`${chartId}-glow`} x="-20%" y="-20%" width="140%" height="140%">
                <feGaussianBlur stdDeviation="3.5" result="blur" />
                <feComposite in="SourceGraphic" in2="blur" operator="over" />
              </filter>
            </defs>

            {/* Y-Axis Grid Lines */}
            {yTicks.map((tick, index) => (
              <g key={`${block.id}-ytick-${index}`}>
                <line
                  x1={padding.left}
                  x2={width - padding.right}
                  y1={tick.y}
                  y2={tick.y}
                  stroke="currentColor"
                  strokeOpacity="0.08"
                  strokeDasharray={index === 3 ? "0" : "4 4"}
                />
                <text
                  x={padding.left - 12}
                  y={tick.y + 4}
                  textAnchor="end"
                  className="fill-current text-[10px] font-medium"
                  opacity="0.48"
                >
                  {formatNumber(tick.value)}
                </text>
              </g>
            ))}

            {/* Actual Axis Lines */}
            <line
              x1={padding.left}
              x2={padding.left}
              y1={padding.top}
              y2={padding.top + plotHeight}
              stroke="currentColor"
              strokeOpacity="0.2"
              strokeWidth="1.5"
            />
            <line
              x1={padding.left}
              x2={width - padding.right}
              y1={padding.top + plotHeight}
              y2={padding.top + plotHeight}
              stroke="currentColor"
              strokeOpacity="0.2"
              strokeWidth="1.5"
            />

            {/* Axis Titles */}
            <text
              data-axis-label="y"
              x={15}
              y={padding.top + plotHeight / 2}
              transform={`rotate(-90 15 ${padding.top + plotHeight / 2})`}
              className="fill-primary/60 text-[9px] font-bold tracking-widest uppercase"
              textAnchor="middle"
            >
              {yAxisLabel}
            </text>
            <text
              data-axis-label="x"
              x={padding.left + plotWidth / 2}
              y={height - 5}
              className="fill-primary/60 text-[9px] font-bold tracking-widest uppercase"
              textAnchor="middle"
            >
              {xAxisLabel}
            </text>

            {mode === "area" && (
              <motion.path
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ duration: 0.8 }}
                d={areaPath}
                fill={`url(#${chartId}-area)`}
              />
            )}

            {mode === "bar" && (
              <g>
                {coords.map((point, index) => {
                  const categoryWidth = plotWidth / Math.max(points.length, 1);
                  const barWidth = Math.min(categoryWidth * 0.68, 48);
                  const baseline =
                    padding.top + plotHeight - ((0 - minValue) / valueSpan) * plotHeight;
                  const barY = Math.min(point.y, baseline);
                  const barHeight = Math.abs(baseline - point.y);
                  return (
                    <rect
                      key={`bar-${index}`}
                      x={point.x - barWidth / 2}
                      y={barY}
                      width={barWidth}
                      height={barHeight}
                      fill={`url(#${chartId}-bar)`}
                      rx={4}
                      onMouseEnter={() => handlePointHover(point, index)}
                      onMouseLeave={() => onHover(null)}
                      className="cursor-pointer transition-opacity hover:opacity-80"
                    />
                  );
                })}
              </g>
            )}

            {mode !== "scatter" && mode !== "bar" && (
              <motion.polyline
                initial={{ pathLength: 0, opacity: 0 }}
                animate={{ pathLength: 1, opacity: 1 }}
                transition={{ duration: 1.2, ease: "easeOut" }}
                fill="none"
                points={polyline}
                stroke={CHART_COLORS[0]}
                strokeWidth="3.5"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            )}

            {mode !== "bar" &&
              coords.map((point, index) => (
                <motion.g
                  key={`${block.id}-point-${index}`}
                  initial={{ scale: 0 }}
                  animate={{ scale: 1 }}
                  transition={{ delay: index * 0.04, duration: 0.3 }}
                  onMouseEnter={() => handlePointHover(point, index)}
                  onMouseLeave={() => onHover(null)}
                  className="cursor-pointer"
                >
                  {/* Larger invisible hit-box for easier hovering */}
                  <circle cx={point.x} cy={point.y} r={20} fill="transparent" />
                  <circle
                    cx={point.x}
                    cy={point.y}
                    r={mode === "scatter" ? point.radius : 6}
                    fill={CHART_COLORS[index % CHART_COLORS.length]}
                    className="transition-all"
                    stroke="white"
                    strokeOpacity="0.9"
                    strokeWidth="2.5"
                    filter={mode === "scatter" ? `url(#${chartId}-glow)` : undefined}
                  />
                </motion.g>
              ))}

            {coords.map((point, index) => (
              <text
                key={`${block.id}-label-${index}`}
                x={point.x}
                y={padding.top + plotHeight + 18}
                textAnchor="middle"
                className="fill-current text-[10px] font-medium"
                opacity="0.6"
              >
                {truncateLabel(point.label)}
              </text>
            ))}
          </svg>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {points.map((point, index) => (
          <div
            key={`${block.id}-legend-${index}`}
            className="bg-background/55 group hover:border-primary/30 rounded-2xl border border-black/5 p-4 transition-all hover:shadow-lg dark:border-white/8 dark:hover:bg-white/5"
          >
            <div className="text-foreground/50 mb-1 text-[9px] font-bold tracking-[0.1em] uppercase">
              {point.label}
            </div>
            <div className="flex items-center gap-2.5">
              <span
                className="h-2.5 w-2.5 rounded-full ring-2 ring-white/10"
                style={{ backgroundColor: CHART_COLORS[index % CHART_COLORS.length] }}
              />
              <span className="text-foreground text-base font-extrabold tracking-tight">
                {formatNumber(point.value)}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function PieVisual({
  block,
  points,
  onHover,
}: {
  block: StreamChartBlock;
  points: NormalizedPoint[];
  onHover: (p: HoverPoint | null) => void;
}) {
  const chartId = useId().replace(/:/g, "");
  const svgRef = useRef<SVGSVGElement>(null);
  const total = points.reduce((sum, p) => sum + Math.max(p.value, 0), 0);
  const slices = points.reduce<
    Array<
      NormalizedPoint & {
        color: string;
        path: string;
        midAngle: number;
        share: number;
      }
    >
  >((acc, p, index) => {
    const startAngle =
      index === 0
        ? -Math.PI / 2
        : acc[index - 1]!.midAngle + (acc[index - 1]!.share / 100) * Math.PI;
    const portion = total <= 0 ? 1 / points.length : Math.max(p.value, 0) / total;
    const endAngle = startAngle + portion * Math.PI * 2;
    acc.push({
      ...p,
      color: CHART_COLORS[index % CHART_COLORS.length],
      path: describeArc(120, 120, 78, 40, startAngle, endAngle),
      midAngle: startAngle + (endAngle - startAngle) / 2,
      share: portion * 100,
    });
    return acc;
  }, []);

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,300px)_1fr] lg:items-center">
      <div className="bg-background/55 relative flex justify-center rounded-[1.3rem] border border-black/5 p-5 dark:border-white/8">
        <svg
          ref={svgRef}
          viewBox="0 0 240 240"
          className="h-[260px] w-full max-w-[280px]"
          role="img"
          aria-label={block.title ?? "Chart"}
        >
          {slices.map((slice, index) => (
            <motion.path
              key={`${block.id}-${slice.label}`}
              initial={{ opacity: 0, scale: 0.8 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: index * 0.1, duration: 0.5 }}
              d={slice.path}
              fill={slice.color}
              stroke="white"
              strokeOpacity="0.8"
              strokeWidth="2.5"
              className="cursor-pointer transition-transform hover:scale-[1.02]"
              filter={`url(#${chartId}-glow)`}
              onMouseEnter={() => {
                if (svgRef.current) {
                  const svg = svgRef.current;
                  const chartContainer = svg.closest("[data-chart-tooltip-boundary]");
                  if (!chartContainer) return;
                  const containerRect = chartContainer.getBoundingClientRect();

                  const r = 85;
                  const centerX = 120;
                  const centerY = 120;
                  const x = centerX + r * Math.cos(slice.midAngle);
                  const y = centerY + r * Math.sin(slice.midAngle);

                  const p = svg.createSVGPoint();
                  p.x = x;
                  p.y = y;
                  const screenP = p.matrixTransform(svg.getScreenCTM()!);

                  onHover({
                    label: slice.label,
                    value: slice.value,
                    color: slice.color,
                    x: screenP.x - containerRect.left,
                    y: screenP.y - containerRect.top,
                  });
                }
              }}
              onMouseLeave={() => onHover(null)}
            />
          ))}
        </svg>
      </div>

      <div className="grid gap-3.5">
        {slices.map((slice) => (
          <div
            key={`${block.id}-slice-${slice.label}`}
            className="bg-background/55 group hover:bg-primary/5 flex items-center justify-between rounded-2xl border border-black/5 px-5 py-4 transition-all dark:border-white/8 dark:hover:bg-white/5"
          >
            <div className="flex items-center gap-4">
              <span
                className="h-4 w-4 rounded-full ring-2 ring-white/10"
                style={{ backgroundColor: slice.color }}
              />
              <div>
                <div className="text-foreground text-[14px] font-bold tracking-tight">
                  {slice.label}
                </div>
                <div className="text-primary text-[9px] font-black tracking-[0.15em] uppercase">
                  {slice.share.toFixed(1)}% weight share
                </div>
              </div>
            </div>
            <div className="text-foreground text-xl font-black tracking-tighter tabular-nums drop-shadow-sm">
              {formatNumber(slice.value)}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
