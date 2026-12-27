"use client";

import { memo, useState } from "react";
import { Gauge, LayoutGrid, Radar } from "lucide-react";

import {
  type ExtraChartHoverPoint,
  GaugeChartVisual,
  RadarChartVisual,
  StatRowVisual,
} from "@/app/components/ui/data-display/ExtraChartVisuals";
import ChartBlock from "../../../query/_components/blocks/ChartBlock";
import type { StreamChartBlock as QueryStreamChartBlock } from "../../../query/_lib/stream-protocol";
import type { StreamChartBlock } from "../../_lib/streaming/deepspace-stream";

interface DeepSpaceChartBlockProps {
  block: StreamChartBlock;
  onChange?: (block: StreamChartBlock) => void | boolean | Promise<void | boolean>;
  onSaveArtifact?: (block: StreamChartBlock) => void | Promise<void>;
}

const DeepSpaceChartBlock = memo(function DeepSpaceChartBlock({
  block,
  onChange,
  onSaveArtifact,
}: DeepSpaceChartBlockProps) {
  const [hovered, setHovered] = useState<ExtraChartHoverPoint | null>(null);

  if (
    block.chart_type === "radar-chart" ||
    block.chart_type === "gauge-chart" ||
    block.chart_type === "stat-row"
  ) {
    const points = (block.series ?? []).map((item) => ({
      label: String(item.label ?? ""),
      value: Number(item.value ?? 0),
      unit: typeof item.unit === "string" ? item.unit : undefined,
      delta: typeof item.delta === "string" ? item.delta : undefined,
    }));

    const Icon =
      block.chart_type === "radar-chart"
        ? Radar
        : block.chart_type === "gauge-chart"
          ? Gauge
          : LayoutGrid;

    return (
      <div className="border-glass-border bg-surface-1/70 relative my-3 rounded-[1.5rem] border p-5 shadow-sm">
        <div className="mb-3 flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="bg-primary/10 text-primary flex h-9 w-9 shrink-0 items-center justify-center rounded-xl">
              <Icon className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="text-foreground truncate text-sm font-semibold">
                {block.title || "Chart Data"}
              </div>
              <div className="text-muted-foreground text-[11px] tracking-wider uppercase">
                {block.chart_type}
              </div>
            </div>
          </div>
          {hovered && (
            <div className="bg-background/90 border-glass-border rounded-lg border px-2.5 py-1 text-xs shadow-sm">
              <span className="text-muted-foreground">{hovered.label}: </span>
              <span className="text-foreground font-semibold">{hovered.value}</span>
            </div>
          )}
        </div>

        {block.chart_type === "radar-chart" && (
          <RadarChartVisual points={points} onHover={setHovered} />
        )}
        {block.chart_type === "gauge-chart" && (
          <GaugeChartVisual points={points} onHover={setHovered} />
        )}
        {block.chart_type === "stat-row" && <StatRowVisual points={points} />}
      </div>
    );
  }

  return (
    <ChartBlock
      block={block as unknown as QueryStreamChartBlock}
      onChange={
        onChange ? (next) => onChange({ ...block, ...next } as StreamChartBlock) : undefined
      }
      onSaveArtifact={
        onSaveArtifact
          ? (next) => onSaveArtifact({ ...block, ...next } as StreamChartBlock)
          : undefined
      }
    />
  );
});

export default DeepSpaceChartBlock;
