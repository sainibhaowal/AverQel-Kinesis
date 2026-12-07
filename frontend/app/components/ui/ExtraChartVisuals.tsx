"use client";

import { useMemo } from "react";

export interface ExtraChartPoint {
  label: string;
  value: number;
  unit?: string;
  delta?: string;
}

export interface ExtraChartHoverPoint {
  label: string;
  value: number;
  color: string;
  x: number;
  y: number;
}

const DEFAULT_COLORS = [
  "hsl(243, 75%, 59%)",
  "hsl(270, 95%, 60%)",
  "hsl(210, 100%, 50%)",
  "hsl(180, 100%, 40%)",
  "hsl(330, 100%, 60%)",
  "hsl(20, 100%, 50%)",
];

function formatCompact(value: number): string {
  return new Intl.NumberFormat(undefined, {
    maximumFractionDigits: Math.abs(value) >= 100 ? 0 : 2,
  }).format(value);
}

export function RadarChartVisual({
  points,
  onHover,
}: {
  points: ExtraChartPoint[];
  onHover?: (point: ExtraChartHoverPoint | null) => void;
}) {
  const safePoints = useMemo(() => points.slice(0, 12), [points]);
  const width = 420;
  const height = 300;
  const cx = width / 2;
  const cy = height / 2 + 4;
  const radius = 98;
  const count = safePoints.length;

  const maxVal = useMemo(() => {
    const m = Math.max(...safePoints.map((p) => Math.abs(p.value)), 1);
    return m <= 0 ? 1 : m;
  }, [safePoints]);

  if (count < 2) {
    return (
      <div className="text-foreground/50 flex h-[260px] items-center justify-center text-sm">
        Radar chart requires at least 2 axes.
      </div>
    );
  }

  const angleFor = (idx: number) => (Math.PI * 2 * idx) / count - Math.PI / 2;

  const polygonPoints = safePoints
    .map((point, idx) => {
      const ratio = Math.max(0.05, Math.min(1, Math.abs(point.value) / maxVal));
      const angle = angleFor(idx);
      const x = cx + Math.cos(angle) * radius * ratio;
      const y = cy + Math.sin(angle) * radius * ratio;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  const rings = [0.25, 0.5, 0.75, 1];

  return (
    <div className="flex w-full items-center justify-center">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-[280px] w-full max-w-[440px] select-none"
        role="img"
        aria-label="Radar chart"
      >
        {rings.map((ring) => {
          const r = radius * ring;
          const ringPts = safePoints
            .map((_, idx) => {
              const a = angleFor(idx);
              return `${(cx + Math.cos(a) * r).toFixed(1)},${(cy + Math.sin(a) * r).toFixed(1)}`;
            })
            .join(" ");
          return (
            <polygon
              key={ring}
              points={ringPts}
              fill="none"
              stroke="currentColor"
              strokeOpacity={0.14}
              strokeWidth={1}
            />
          );
        })}

        {safePoints.map((point, idx) => {
          const a = angleFor(idx);
          const xEnd = cx + Math.cos(a) * radius;
          const yEnd = cy + Math.sin(a) * radius;
          const labelX = cx + Math.cos(a) * (radius + 22);
          const labelY = cy + Math.sin(a) * (radius + 18);
          const textAnchor =
            Math.abs(Math.cos(a)) < 0.2 ? "middle" : Math.cos(a) > 0 ? "start" : "end";
          return (
            <g key={`${point.label}-${idx}`}>
              <line
                x1={cx}
                y1={cy}
                x2={xEnd}
                y2={yEnd}
                stroke="currentColor"
                strokeOpacity={0.16}
                strokeWidth={1}
              />
              <text
                x={labelX}
                y={labelY}
                textAnchor={textAnchor}
                dominantBaseline="middle"
                className="fill-foreground/75 text-[10px] font-medium"
              >
                {point.label.length > 14 ? `${point.label.slice(0, 13)}…` : point.label}
              </text>
            </g>
          );
        })}

        <polygon
          points={polygonPoints}
          fill={DEFAULT_COLORS[0]}
          fillOpacity={0.22}
          stroke={DEFAULT_COLORS[0]}
          strokeWidth={2.2}
          strokeLinejoin="round"
        />

        {safePoints.map((point, idx) => {
          const ratio = Math.max(0.05, Math.min(1, Math.abs(point.value) / maxVal));
          const a = angleFor(idx);
          const px = cx + Math.cos(a) * radius * ratio;
          const py = cy + Math.sin(a) * radius * ratio;
          return (
            <circle
              key={`dot-${point.label}-${idx}`}
              cx={px}
              cy={py}
              r={4.5}
              fill={DEFAULT_COLORS[0]}
              stroke="white"
              strokeWidth={1.5}
              className="cursor-pointer transition-transform hover:scale-125"
              onMouseEnter={() =>
                onHover?.({
                  label: point.label,
                  value: point.value,
                  color: DEFAULT_COLORS[0],
                  x: px,
                  y: py,
                })
              }
              onMouseLeave={() => onHover?.(null)}
            />
          );
        })}
      </svg>
    </div>
  );
}

export function GaugeChartVisual({
  points,
  onHover,
}: {
  points: ExtraChartPoint[];
  onHover?: (point: ExtraChartHoverPoint | null) => void;
}) {
  const primary = points[0];
  if (!primary) {
    return (
      <div className="text-foreground/50 flex h-[240px] items-center justify-center text-sm">
        No gauge value available.
      </div>
    );
  }

  const maxTarget = points[1]?.value && points[1].value > primary.value ? points[1].value : 100;
  const clampedRatio = Math.max(0, Math.min(1, primary.value / (maxTarget || 100)));
  const r = 92;
  const cx = 160;
  const cy = 135;
  const startX = cx - r;
  const startY = cy;
  const endX = cx + r;
  const endY = cy;
  const arcLength = Math.PI * r;
  const dashOffset = arcLength * (1 - clampedRatio);
  const color =
    clampedRatio >= 0.75
      ? "hsl(152, 69%, 45%)"
      : clampedRatio >= 0.45
        ? DEFAULT_COLORS[0]
        : "hsl(32, 95%, 52%)";

  return (
    <div className="flex flex-col items-center justify-center py-2">
      <svg
        viewBox="0 0 320 175"
        className="h-[200px] w-full max-w-[340px] select-none"
        role="img"
        aria-label={`Gauge chart: ${primary.label}`}
      >
        <path
          d={`M ${startX} ${startY} A ${r} ${r} 0 0 1 ${endX} ${endY}`}
          fill="none"
          stroke="currentColor"
          strokeOpacity={0.14}
          strokeWidth={18}
          strokeLinecap="round"
        />
        <path
          d={`M ${startX} ${startY} A ${r} ${r} 0 0 1 ${endX} ${endY}`}
          fill="none"
          stroke={color}
          strokeWidth={18}
          strokeLinecap="round"
          strokeDasharray={arcLength}
          strokeDashoffset={dashOffset}
          className="cursor-pointer transition-all duration-500"
          onMouseEnter={() =>
            onHover?.({
              label: primary.label,
              value: primary.value,
              color,
              x: cx,
              y: cy - r / 2,
            })
          }
          onMouseLeave={() => onHover?.(null)}
        />
        <text
          x={cx}
          y={cy - 18}
          textAnchor="middle"
          className="fill-foreground text-3xl font-bold tracking-tight"
        >
          {formatCompact(primary.value)}
          {primary.unit ? ` ${primary.unit}` : maxTarget === 100 && primary.value <= 100 ? "%" : ""}
        </text>
        <text
          x={cx}
          y={cy + 8}
          textAnchor="middle"
          className="fill-foreground/65 text-xs font-medium"
        >
          {primary.label}
        </text>
        <text x={startX} y={cy + 24} textAnchor="middle" className="fill-foreground/45 text-[10px]">
          0
        </text>
        <text x={endX} y={cy + 24} textAnchor="middle" className="fill-foreground/45 text-[10px]">
          {formatCompact(maxTarget)}
        </text>
      </svg>

      {points.length > 1 && (
        <div className="mt-2 flex flex-wrap justify-center gap-2">
          {points.slice(1, 5).map((item, idx) => (
            <div
              key={`${item.label}-${idx}`}
              className="rounded-lg border border-black/10 bg-black/[0.03] px-3 py-1.5 text-xs dark:border-white/10 dark:bg-white/[0.04]"
            >
              <span className="text-foreground/60">{item.label}: </span>
              <span className="text-foreground font-semibold">{formatCompact(item.value)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function StatRowVisual({ points }: { points: ExtraChartPoint[] }) {
  if (points.length === 0) {
    return (
      <div className="text-foreground/50 flex h-[140px] items-center justify-center text-sm">
        No metrics available.
      </div>
    );
  }

  return (
    <div
      className="grid gap-3 py-2"
      style={{
        gridTemplateColumns: `repeat(${Math.min(Math.max(points.length, 1), 4)}, minmax(0, 1fr))`,
      }}
    >
      {points.slice(0, 8).map((item, idx) => (
        <div
          key={`${item.label}-${idx}`}
          className="rounded-xl border border-black/10 bg-black/[0.025] p-3.5 dark:border-white/10 dark:bg-white/[0.035]"
        >
          <div className="text-foreground/60 truncate text-xs font-medium">{item.label}</div>
          <div className="text-foreground mt-1.5 text-2xl font-bold tracking-tight">
            {formatCompact(item.value)}
            {item.unit ? (
              <span className="text-foreground/60 ml-1 text-sm font-medium">{item.unit}</span>
            ) : null}
          </div>
          {item.delta ? (
            <div className="text-primary mt-1 text-[11px] font-semibold">{item.delta}</div>
          ) : null}
        </div>
      ))}
    </div>
  );
}
