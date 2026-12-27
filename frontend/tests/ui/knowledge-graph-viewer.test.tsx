import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import KnowledgeGraphViewer, {
  type KnowledgeGraphEdge,
  type KnowledgeGraphNode,
} from "@/app/components/ui/data-display/KnowledgeGraphViewer";

const SAMPLE_NODES: KnowledgeGraphNode[] = [
  {
    id: "mem:1",
    label: "TypeScript Strict Mode",
    category: "Personal Memory",
    color: "#3b82f6",
    summary: "Always enable strict mode in tsconfig.",
    tags: ["typescript", "tooling"],
    metadata: { Scope: "Personal", Importance: "90%" },
  },
  {
    id: "mem:2",
    label: "Kinesis Desktop Build",
    category: "Global Memory",
    color: "#a855f7",
    summary: "Electron + local Python runtime.",
    tags: ["electron"],
  },
  {
    id: "tag:typescript",
    label: "#typescript",
    category: "Tag",
    color: "#10b981",
  },
];

const SAMPLE_EDGES: KnowledgeGraphEdge[] = [
  {
    id: "e1",
    source: "mem:1",
    target: "tag:typescript",
    label: "tagged",
    category: "Tag Link",
    color: "#10b981",
  },
];

describe("KnowledgeGraphViewer", () => {
  it("renders title, node/edge counts, legends, and all control panel buttons", () => {
    render(
      <KnowledgeGraphViewer
        title="DeepSpace Memory Graph"
        subtitle="Test graph"
        nodes={SAMPLE_NODES}
        edges={SAMPLE_EDGES}
        actions={[{ label: "Edit Memory", variant: "primary", onClick: vi.fn() }]}
      />,
    );

    expect(screen.getByTestId("knowledge-graph-viewer")).toBeTruthy();
    expect(screen.getByText("DeepSpace Memory Graph")).toBeTruthy();
    expect(screen.getByText("3 nodes · 1 edges")).toBeTruthy();
    expect(screen.getByTestId("graph-legends")).toBeTruthy();

    // Zoom controls
    expect(screen.getByText("100%")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(screen.getByText("120%")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reset graph view" }));
    expect(screen.getByText("100%")).toBeTruthy();

    // Mode toggles
    fireEvent.click(screen.getByRole("button", { name: "Toggle Orbit or Pan mode" }));
    expect(screen.getByText("Pan")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Toggle 3D or 2D mode" }));
    expect(screen.getByText("2D")).toBeTruthy();
  });

  it("filters nodes via search input and interactive legend toggles", () => {
    render(
      <KnowledgeGraphViewer
        title="Documents Hub Knowledge Graph"
        nodes={SAMPLE_NODES}
        edges={SAMPLE_EDGES}
      />,
    );

    // Toggle "Tag" legend off -> 2 nodes, 0 edges
    fireEvent.click(screen.getByRole("button", { name: /Tag \(1\)/i }));
    expect(screen.getByText("2 nodes · 0 edges")).toBeTruthy();

    // Filter by search
    const searchInput = screen.getByLabelText("Filter graph nodes");
    fireEvent.change(searchInput, { target: { value: "TypeScript" } });
    expect(screen.getByText("1 nodes · 0 edges")).toBeTruthy();
  });
});
