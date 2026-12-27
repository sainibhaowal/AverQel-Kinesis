import { fireEvent, render, screen, within } from "@testing-library/react";

import StatusHistoryPanel from "@/app/dashboard/query/_components/panels/StatusHistoryPanel";
import type { QueryStatusEntry } from "@/app/dashboard/query/_lib/stream-protocol";

const completedEntries: QueryStatusEntry[] = [
  {
    code: "context",
    label: "Loading Conversation Context",
    state: "completed",
    detail: "Loaded 10 prior messages",
    timestamp: "2026-03-29T09:00:00.000Z",
    durationMs: 120,
  },
  {
    code: "retrieval",
    label: "Retrieving Evidence",
    state: "running",
    detail: "Hybrid search in progress",
    timestamp: "2026-03-29T09:00:01.000Z",
  },
  {
    code: "retrieval",
    label: "Retrieving Evidence",
    state: "completed",
    detail: "Retrieved 5 chunks from 1 document",
    timestamp: "2026-03-29T09:00:02.000Z",
    durationMs: 840,
  },
  {
    code: "grounding",
    label: "Grounding Answer",
    state: "completed",
    detail: "Prepared 3 citations",
    timestamp: "2026-03-29T09:00:03.000Z",
    durationMs: 90,
  },
];

describe("StatusHistoryPanel", () => {
  it("collapses completed timelines by default and shows a compact summary", () => {
    render(<StatusHistoryPanel entries={completedEntries} isStreaming={false} />);

    expect(screen.getByRole("region", { name: "Query activity" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /worked for/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Query activity" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByText("01").closest('[aria-hidden="true"]')).toBeTruthy();
    expect(screen.getAllByText("Retrieving Evidence")[0]).toBeInTheDocument();
  });

  it("expands on demand and shows user-facing activity without pipeline plumbing", () => {
    render(<StatusHistoryPanel entries={completedEntries} isStreaming={false} />);

    fireEvent.click(screen.getByRole("button", { name: "Query activity" }));

    expect(screen.getByRole("button", { name: "Query activity" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(screen.getByText("01")).toBeInTheDocument();
    expect(screen.getAllByText("Retrieving Evidence")).toHaveLength(1);
  });

  it("stays expanded while streaming so the live phase remains visible", () => {
    render(
      <StatusHistoryPanel
        entries={[
          ...completedEntries,
          {
            code: "synthesis",
            label: "Synthesizing Answer",
            state: "running",
            detail: "Generating final answer",
            timestamp: "2026-03-29T09:00:04.000Z",
          },
        ]}
        isStreaming={true}
      />,
    );

    expect(screen.getByRole("button", { name: /query activity/i })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const stepsList = screen.getByRole("list", { name: "Query activity steps" });
    expect(within(stepsList).getByText("Synthesizing Answer")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /working for/i })).toBeInTheDocument();

    const synthesisStep = within(stepsList).getByRole("button", {
      name: /Synthesizing Answer/i,
    });
    expect(synthesisStep).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(synthesisStep);
    expect(
      screen.getByText("Generating final answer").closest('[aria-hidden="true"]'),
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
    fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
    fireEvent.click(synthesisStep);
    expect(screen.getByText("Generating final answer")).toBeInTheDocument();
    fireEvent.click(synthesisStep);
    expect(
      screen.getByText("Generating final answer").closest('[aria-hidden="true"]'),
    ).toBeTruthy();
  });

  it("keeps completed synthesis plumbing out of the settled activity timeline", () => {
    render(
      <StatusHistoryPanel
        entries={[
          ...completedEntries,
          {
            code: "synthesis",
            label: "Synthesizing Answer",
            state: "completed",
            detail: "Generated 420 characters of answer content",
            timestamp: "2026-03-29T09:00:04.000Z",
          },
        ]}
        isStreaming={false}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Query activity" }));

    expect(screen.queryByText("Synthesizing Answer")).not.toBeInTheDocument();
  });

  it("uses readable tool names and independent animated request and result disclosures", () => {
    render(
      <StatusHistoryPanel
        entries={[
          {
            code: "tool_1",
            label: "Hybrid RRF evidence search",
            state: "completed",
            activityKind: "tool",
            toolName: "search_documents",
            toolRequest: '{"query":"release decision","depth":"deep","mode":"hybrid"}',
            toolResult: "Found 3 authorized evidence passages.",
            detail: "Found 3 authorized evidence passages.",
            timestamp: "2026-03-29T09:00:05.000Z",
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Query activity" }));
    const toolRow = screen.getByRole("button", { name: /Hybrid RRF evidence search/i });
    expect(toolRow).toHaveTextContent("searched");
    expect(toolRow).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("search_documents")).not.toBeInTheDocument();

    fireEvent.click(toolRow);
    const request = screen.getByRole("button", { name: /Request Input parameters/i });
    const result = screen.getByRole("button", {
      name: /Result Found 3 authorized evidence passages/i,
    });
    expect(request).toHaveAttribute("aria-expanded", "false");
    expect(result).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(request);
    expect(request).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/"query": "release decision"/)).toBeInTheDocument();
    expect(result).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(result);
    expect(result).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("No additional result details were recorded.")).toBeInTheDocument();
    expect(screen.getByText("Found 3 authorized evidence passages.")).toBeInTheDocument();
  });
});
