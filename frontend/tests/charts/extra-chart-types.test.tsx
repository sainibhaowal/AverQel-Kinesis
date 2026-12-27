import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import DeepSpaceChartBlock from "@/app/dashboard/deepspace/_components/visuals/DeepSpaceChartBlock";
import ChartBlock from "@/app/dashboard/query/_components/blocks/ChartBlock";

describe("Extra chart types (Query & DeepSpace separated)", () => {
  it("renders radar-chart, gauge-chart, and stat-row in Query ChartBlock", () => {
    const { rerender } = render(
      <ChartBlock
        block={{
          id: "q-radar",
          type: "chart",
          title: "Query Radar",
          chart_type: "radar-chart",
          series: [
            { label: "Speed", value: 90 },
            { label: "Recall", value: 85 },
            { label: "Precision", value: 92 },
          ],
        }}
      />,
    );
    expect(screen.getByRole("img", { name: "Radar chart" })).toBeTruthy();

    rerender(
      <ChartBlock
        block={{
          id: "q-gauge",
          type: "chart",
          title: "Query Gauge",
          chart_type: "gauge-chart",
          series: [{ label: "Groundedness", value: 94 }],
        }}
      />,
    );
    expect(screen.getByRole("img", { name: "Gauge chart: Groundedness" })).toBeTruthy();

    rerender(
      <ChartBlock
        block={{
          id: "q-stat",
          type: "chart",
          title: "Query Stats",
          chart_type: "stat-row",
          series: [
            { label: "Documents", value: 42 },
            { label: "Chunks", value: 1280 },
          ],
        }}
      />,
    );
    expect(screen.getByText("Documents")).toBeTruthy();
    expect(screen.getByText("Chunks")).toBeTruthy();
  });

  it("renders radar-chart, gauge-chart, and stat-row in DeepSpace DeepSpaceChartBlock", () => {
    const { rerender } = render(
      <DeepSpaceChartBlock
        block={{
          id: "ds-radar",
          type: "chart",
          title: "DeepSpace Radar",
          chart_type: "radar-chart",
          series: [
            { label: "Latency", value: 80 },
            { label: "Throughput", value: 95 },
            { label: "Reliability", value: 99 },
          ],
        }}
      />,
    );
    expect(screen.getByRole("img", { name: "Radar chart" })).toBeTruthy();

    rerender(
      <DeepSpaceChartBlock
        block={{
          id: "ds-gauge",
          type: "chart",
          title: "DeepSpace Gauge",
          chart_type: "gauge-chart",
          series: [{ label: "Completion", value: 88 }],
        }}
      />,
    );
    expect(screen.getByRole("img", { name: "Gauge chart: Completion" })).toBeTruthy();

    rerender(
      <DeepSpaceChartBlock
        block={{
          id: "ds-stat",
          type: "chart",
          title: "DeepSpace Stats",
          chart_type: "stat-row",
          series: [
            { label: "Passed", value: 27 },
            { label: "Failed", value: 0 },
          ],
        }}
      />,
    );
    expect(screen.getByText("Passed")).toBeTruthy();
    expect(screen.getByText("Failed")).toBeTruthy();
  });
});
