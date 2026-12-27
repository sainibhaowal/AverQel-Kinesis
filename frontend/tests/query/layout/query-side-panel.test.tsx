import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import QuerySidePanel from "@/app/dashboard/query/_components/panels/QuerySidePanel";
import type { QueryThreadMessage } from "@/app/dashboard/query/_lib/stream-protocol";

function makeAssistantMessage(id: string, traceId: string, filename: string): QueryThreadMessage {
  return {
    id,
    role: "assistant",
    content: "Grounded answer.",
    rawContent: "Grounded answer.",
    createdAt: "2026-12-02T12:00:00Z",
    status: "ready",
    confidence: 0.92,
    citations: [
      {
        document_id: `doc-${id}`,
        chunk_id: `chunk-${id}`,
        filename,
        snippet: `Evidence from ${filename}`,
        similarity_score: 0.89,
        page_number: 3,
      },
    ],
    blocks: [],
    artifacts: [],
    trace: {
      chunks_searched: 12,
      chunks_evaluated: 8,
      chunks_selected: 4,
      chunks_rejected: 4,
      rejection_reasons: ["Below threshold"],
      search_strategy: "hybrid",
      timing_ms: { retrieval: 42 },
      search_strategy_summary: `Hybrid trace for ${traceId}`,
      trace_id: traceId,
    },
    followups: [],
    statusHistory: [],
    output: [],
    files: [],
    structured: null,
    error: null,
    activeVersionId: `${id}-v1`,
    activeVersionIndex: 1,
    versionCount: 1,
    versions: [],
  };
}

describe("QuerySidePanel", () => {
  it("renders Reasoning Trace and Citations tabs, turn switcher, and close control", () => {
    const onClose = vi.fn();
    const onPreviewDocument = vi.fn();

    render(
      <QuerySidePanel
        open
        onClose={onClose}
        onPreviewDocument={onPreviewDocument}
        messages={[
          makeAssistantMessage("msg-1", "trace-1", "report-1.pdf"),
          makeAssistantMessage("msg-2", "trace-2", "report-2.pdf"),
        ]}
      />,
    );

    const sidebar = screen.getByRole("complementary", {
      name: "Query analytics and trace sidebar",
    });
    expect(sidebar.firstElementChild).toHaveClass("rounded-l-2xl");
    expect(sidebar.querySelector(".theme-panel")).toHaveClass("rounded-xl");
    expect(screen.getByText("Analytic Reasoning Trace")).toBeInTheDocument();
    expect(screen.getByText("Hybrid trace for trace-2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "#1" }));
    expect(screen.getByText("Hybrid trace for trace-1")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Citations/i }));
    fireEvent.click(screen.getByRole("button", { name: /report-1\.pdf/i }));
    expect(onPreviewDocument).toHaveBeenCalledWith(
      expect.objectContaining({ id: "doc-msg-1", name: "report-1.pdf", page: 3 }),
    );

    fireEvent.click(screen.getByRole("button", { name: /Close analytics sidebar/i }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("opens the requested message on the Reasoning Trace tab", () => {
    const messages = [
      makeAssistantMessage("msg-1", "trace-1", "report-1.pdf"),
      makeAssistantMessage("msg-2", "trace-2", "report-2.pdf"),
    ];
    const props = {
      open: true,
      onClose: vi.fn(),
      onPreviewDocument: vi.fn(),
      messages,
    };
    const { rerender } = render(<QuerySidePanel {...props} />);

    fireEvent.click(screen.getByRole("button", { name: /Citations/i }));
    expect(screen.getByText("Evidence from report-2.pdf")).toBeInTheDocument();

    rerender(
      <QuerySidePanel
        key="trace-request-1"
        {...props}
        traceRequest={{ messageId: "msg-1", requestId: 1 }}
      />,
    );

    expect(screen.getByText("Hybrid trace for trace-1")).toBeInTheDocument();
  });
});
