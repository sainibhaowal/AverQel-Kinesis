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

import type { NormalizedSeries } from "./ChartVisuals";

export interface ChartBlockProps {
  block: StreamChartBlock;
  onChange?: (block: StreamChartBlock) => void | boolean | Promise<void | boolean>;
  onSaveArtifact?: (block: StreamChartBlock) => void | Promise<void>;
}

export type HoverPoint = {
  label: string;
  value: number;
  color: string;
  x: number;
  y: number;
  z?: number;
};

export const CHART_COLORS = [
  "hsl(243, 75%, 59%)",
  "hsl(270, 95%, 60%)",
  "hsl(210, 100%, 50%)",
  "hsl(180, 100%, 40%)",
  "hsl(330, 100%, 60%)",
  "hsl(20, 100%, 50%)",
];

export const CHART_SOURCE_METADATA_KEYS = new Set([
  "assets",
  "block_id",
  "confidence",
  "fields",
  "history",
  "is_streaming",
  "parser_source",
  "raw_payload",
  "revision",
  "schema_version",
  "source_markdown",
  "source_mermaid",
  "type",
  "undo",
  "visual_model",
]);

export function withSynchronizedChartSource(block: StreamChartBlock): StreamChartBlock {
  const source = JSON.stringify(
    Object.fromEntries(
      Object.entries(block).filter(([key]) => !CHART_SOURCE_METADATA_KEYS.has(key)),
    ),
  );
  return { ...block, raw_payload: source, source_markdown: source };
}

// Re-defining the main component with Tooltip state

export function normalizePoints(block: StreamChartBlock): NormalizedPoint[] {
  const xKey = block.x_key ?? "label";
  const yKey = block.y_key ?? "value";
  const zKey = block.z_key ?? "z";

  return block.series.flatMap((point) => {
    const labelCandidate = point[xKey] ?? point.label;
    const valueCandidate = point[yKey] ?? point.value;
    const zCandidate = point[zKey] ?? point.z;
    const value = toNumber(valueCandidate);
    if (typeof labelCandidate !== "string" && typeof labelCandidate !== "number") {
      return [];
    }
    if (!Number.isFinite(value)) {
      return [];
    }
    return [
      {
        label: String(labelCandidate),
        value,
        z: Number.isFinite(toNumber(zCandidate)) ? toNumber(zCandidate) : undefined,
      },
    ];
  });
}

export function normalizeSeriesGroups(block: StreamChartBlock): NormalizedSeries[] {
  const groups = block.series_groups ?? [];
  if (groups.length === 0) return [];
  return groups
    .map((group, index) => ({
      name: group.name,
      points: group.points.flatMap((point) => normalizePoint(point, block)),
      color: group.color ?? CHART_COLORS[index % CHART_COLORS.length]!,
      axis: group.axis ?? "left",
      visible: group.visible !== false,
    }))
    .filter((group) => group.points.length > 0);
}

export function normalizePoint(
  point: StreamChartPoint,
  block: StreamChartBlock,
): NormalizedPoint[] {
  const labelCandidate = point[block.x_key ?? "label"] ?? point.label;
  const valueCandidate = point[block.y_key ?? "value"] ?? point.value;
  const zCandidate = point[block.z_key ?? "z"] ?? point.z;
  const value = toNumber(valueCandidate);
  if (
    (typeof labelCandidate !== "string" && typeof labelCandidate !== "number") ||
    !Number.isFinite(value)
  )
    return [];
  return [
    {
      label: String(labelCandidate),
      value,
      z: Number.isFinite(toNumber(zCandidate)) ? toNumber(zCandidate) : undefined,
    },
  ];
}

export function getChartIcon(chartType: StreamChartBlock["chart_type"]) {
  switch (chartType) {
    case "line":
      return <LineChartIcon className="h-5 w-5" />;
    case "pie":
      return <PieChartIcon className="h-5 w-5" />;
    case "scatter":
      return <ScatterChartIcon className="h-5 w-5" />;
    case "area":
      return <Activity className="h-5 w-5" />;
    case "radar-chart":
      return <Radar className="h-5 w-5" />;
    case "gauge-chart":
      return <Gauge className="h-5 w-5" />;
    case "stat-row":
      return <LayoutGrid className="h-5 w-5" />;
    case "bar":
    default:
      return <BarChart3 className="h-5 w-5" />;
  }
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat(undefined, {
    maximumFractionDigits: Math.abs(value) >= 100 ? 0 : 2,
  }).format(value);
}

export function truncateLabel(label: string): string {
  return label.length > 14 ? `${label.slice(0, 13)}…` : label;
}

export function toNumber(value: unknown): number {
  if (typeof value === "number") {
    return value;
  }
  if (typeof value === "string") {
    const parsed = Number(value.replace(/,/g, ""));
    return Number.isFinite(parsed) ? parsed : Number.NaN;
  }
  return Number.NaN;
}

/** Evaluate the deliberately small chart equation language without eval(). */
export function evaluateEquation(source: string, x: number): number {
  const expression = source
    .replace(/^\s*y\s*=\s*/i, "")
    .replace(/×/g, "*")
    .replace(/÷/g, "/");
  const tokens = expression.match(/(?:\d*\.\d+|\d+\.?\d*|x|[()+\-*/^])/gi);
  if (!tokens || tokens.join("") !== expression.replace(/\s+/g, "")) return Number.NaN;
  let cursor = 0;
  const peek = () => tokens[cursor];
  const consume = () => tokens[cursor++];
  const parsePrimary = (): number => {
    const token = consume();
    if (!token) return Number.NaN;
    if (token.toLowerCase() === "x") return x;
    if (token === "(") {
      const value = parseAdditive();
      if (consume() !== ")") return Number.NaN;
      return value;
    }
    const parsed = Number(token);
    return Number.isFinite(parsed) ? parsed : Number.NaN;
  };
  const parsePower = (): number => {
    const left = parsePrimary();
    if (peek() === "^") {
      consume();
      return Math.pow(left, parsePower());
    }
    return left;
  };
  const parseMultiplicative = (): number => {
    let value = parsePower();
    while (peek() === "*" || peek() === "/") {
      const operator = consume();
      const right = parsePower();
      value = operator === "*" ? value * right : value / right;
    }
    return value;
  };
  const parseAdditive = (): number => {
    let value = parseMultiplicative();
    while (peek() === "+" || peek() === "-") {
      const operator = consume();
      const right = parseMultiplicative();
      value = operator === "+" ? value + right : value - right;
    }
    return value;
  };
  const result = parseAdditive();
  return cursor === tokens.length && Number.isFinite(result) ? result : Number.NaN;
}

export function slugify(value: string): string {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 80);
}

export function describeArc(
  cx: number,
  cy: number,
  outerRadius: number,
  innerRadius: number,
  startAngle: number,
  endAngle: number,
): string {
  const largeArcFlag = endAngle - startAngle > Math.PI ? 1 : 0;
  const outerStart = polarToCartesian(cx, cy, outerRadius, endAngle);
  const outerEnd = polarToCartesian(cx, cy, outerRadius, startAngle);
  const innerStart = polarToCartesian(cx, cy, innerRadius, startAngle);
  const innerEnd = polarToCartesian(cx, cy, innerRadius, endAngle);

  return [
    `M ${outerStart.x} ${outerStart.y}`,
    `A ${outerRadius} ${outerRadius} 0 ${largeArcFlag} 0 ${outerEnd.x} ${outerEnd.y}`,
    `L ${innerStart.x} ${innerStart.y}`,
    `A ${innerRadius} ${innerRadius} 0 ${largeArcFlag} 1 ${innerEnd.x} ${innerEnd.y}`,
    "Z",
  ].join(" ");
}

export function polarToCartesian(cx: number, cy: number, radius: number, angle: number) {
  return {
    x: cx + radius * Math.cos(angle),
    y: cy + radius * Math.sin(angle),
  };
}

export interface NormalizedPoint {
  label: string;
  value: number;
  z?: number;
}

export function resolveChartView({
  canRenderVisual,
  hasPayload,
  isStreaming,
  manualView,
}: {
  canRenderVisual: boolean;
  hasPayload: boolean;
  isStreaming: boolean;
  manualView: "chart" | "payload" | null;
}): "chart" | "payload" {
  if (isStreaming && !canRenderVisual && hasPayload) {
    return "payload";
  }
  if (manualView === "payload" && hasPayload) {
    return "payload";
  }
  if (manualView === "chart" && canRenderVisual) {
    return "chart";
  }
  if (canRenderVisual) {
    return "chart";
  }
  if (hasPayload) {
    return "payload";
  }
  return "chart";
}
