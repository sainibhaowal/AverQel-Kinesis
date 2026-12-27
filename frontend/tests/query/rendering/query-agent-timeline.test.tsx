import { fireEvent, render, screen } from "@testing-library/react";

import QueryAgentTimeline from "@/app/dashboard/query/_components/panels/QueryAgentTimeline";
import type { QueryAgentEvent } from "@/app/dashboard/query/_lib/stream-protocol";

const events: QueryAgentEvent[] = [
  {
    id: "turn_1",
    sequence: 1,
    kind: "turn_start",
    status: "completed",
    title: "Query investigation started",
  },
  {
    id: "think_1",
    sequence: 2,
    kind: "thinking",
    status: "completed",
    title: "Thinking · Step 1",
    detail: "PRIVATE_PROVIDER_REASONING_SHOULD_NOT_APPEAR",
  },
  {
    id: "tool_1",
    sequence: 3,
    kind: "tool_call",
    status: "completed",
    title: "Hybrid RAG search",
    toolName: "search_documents",
    toolCallId: "call_1",
    toolInput: '{"query":"refund policy","mode":"hybrid"}',
    toolOutput:
      "Retrieval pipeline: BM25 term search found 9; embedding vector search found 12; combined rankings with reciprocal-rank fusion (RRF); query embedded with sentence-transformers/Qwen/Qwen3-Embedding-0.6B; reranked 8 candidates with Qwen/Qwen3-Reranker-0.6B, kept 5\nFound 4 authorized evidence chunks",
    detail:
      "Found 4 scoped evidence passage(s) · BM25 term search found 9; embedding vector search found 12; combined rankings with reciprocal-rank fusion (RRF); query embedded with sentence-transformers/Qwen/Qwen3-Embedding-0.6B; reranked 8 candidates with Qwen/Qwen3-Reranker-0.6B, kept 5",
    durationMs: 120,
  },
  {
    id: "agent_1",
    sequence: 4,
    kind: "agent_start",
    status: "completed",
    title: "Research subagent 12345678",
    detail: "Checked the finance annex.",
    parentToolCallId: "call_1",
    toolCallId: "call_1",
  },
  {
    id: "child_tool_1",
    sequence: 5,
    kind: "tool_call",
    status: "completed",
    title: "Read document pages",
    toolName: "read_document_pages",
    toolInput: '{"document_id":"doc_1","page_start":2}',
    toolOutput: "Page 2 mentions the refund window.",
    parentToolCallId: "call_1",
  },
];

it("shows the ordered investigation, nested subagents, and expandable tool payloads", () => {
  render(
    <QueryAgentTimeline
      events={events}
      startedAt="2026-01-01T00:00:00Z"
      metrics={{
        modelName: "test-model",
        durationMs: 2400,
        completionTokens: 12,
        ttftMs: 450,
        tokensPerSec: 8.5,
        agenticMode: "native_tools",
      }}
    />,
  );

  expect(screen.getByText("Query investigation")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Query investigation" })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  expect(
    screen.queryByText("PRIVATE_PROVIDER_REASONING_SHOULD_NOT_APPEAR"),
  ).not.toBeInTheDocument();
  expect(
    [...document.querySelectorAll("[data-query-animated-disclosure]")].every((panel) =>
      panel.className.includes("transition-[grid-template-rows,opacity]"),
    ),
  ).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Query investigation" }));

  expect(screen.queryByText("Planning next evidence step")).not.toBeInTheDocument();
  expect(
    screen.queryByText("PRIVATE_PROVIDER_REASONING_SHOULD_NOT_APPEAR"),
  ).not.toBeInTheDocument();
  const startRow = screen.getByRole("button", { name: /Query investigation started/i });
  expect(startRow).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(startRow);
  expect(screen.getByText(/authorized document scope/i)).toBeInTheDocument();
  expect(screen.getByText("Hybrid RAG search")).toBeInTheDocument();
  expect(screen.getByText("Searched for “refund policy”")).toBeInTheDocument();
  expect(screen.getByText("searched")).toBeInTheDocument();
  const toolRow = screen.getByRole("button", { name: /Hybrid RAG search/ });
  expect(toolRow).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByText("Research subagent").closest('[aria-hidden="true"]')).toBeTruthy();
  fireEvent.click(toolRow);
  expect(screen.getByText("Research subagent")).toBeInTheDocument();
  expect(screen.getByText("Read document pages")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Request Input parameters/i })).toHaveAttribute(
    "aria-expanded",
    "false",
  );
  expect(
    screen.getByRole("button", { name: /Result Found 4 scoped evidence passage/i, hidden: true }),
  ).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(screen.getByRole("button", { name: /Request Input parameters/i }));
  expect(screen.getByText(/"query": "refund policy"/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Result Found 4 scoped evidence passage/i }));
  expect(
    screen.getAllByText(/BM25 term search found 9; embedding vector search found 12/),
  ).toHaveLength(2);
  expect(screen.getByText(/2 tool calls/)).toBeInTheDocument();
  expect(screen.getByText(/1 research agent/)).toBeInTheDocument();
  expect(screen.queryByText("test-model")).not.toBeInTheDocument();
  expect(screen.queryByText(/answer tokens/i)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Expand all" }));

  expect(screen.getByText(/"query": "refund policy"/)).toBeInTheDocument();
  expect(screen.getByText(/Found 4 scoped evidence passage/)).toBeInTheDocument();
  expect(screen.getByText(/Page 2 mentions the refund window/)).toBeInTheDocument();
  expect(
    screen.queryByText("PRIVATE_PROVIDER_REASONING_SHOULD_NOT_APPEAR"),
  ).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
  const toolRowAfterCollapseAll = screen.getByRole("button", { name: /Hybrid RAG search/ });
  expect(toolRowAfterCollapseAll).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(toolRowAfterCollapseAll);
  expect(
    screen.getByRole("button", { name: /Result Found 4 scoped evidence passage/i }),
  ).toHaveAttribute("aria-expanded", "true");
  fireEvent.click(toolRowAfterCollapseAll);
  expect(toolRowAfterCollapseAll).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByText("Research subagent").closest('[aria-hidden="true"]')).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Query investigation" }));
  expect(screen.queryByRole("list", { name: "Query investigation steps" })).not.toBeInTheDocument();
});

it("shows one live retrieval-selection status instead of repeated planner rows", () => {
  render(
    <QueryAgentTimeline
      events={[
        {
          id: "turn_started",
          sequence: 1,
          kind: "turn_start",
          status: "completed",
          title: "Query investigation started",
        },
        {
          id: "planner_running",
          sequence: 2,
          kind: "thinking",
          status: "running",
          title: "Planning next evidence step · Round 2",
          detail: "PRIVATE_PROVIDER_REASONING_SHOULD_NOT_APPEAR",
        },
      ]}
      isStreaming
    />,
  );

  expect(screen.getByRole("status")).toHaveTextContent("Model selecting the next retrieval action");
  expect(screen.queryByText(/Planning next evidence step/)).not.toBeInTheDocument();
  expect(
    screen.queryByText("PRIVATE_PROVIDER_REASONING_SHOULD_NOT_APPEAR"),
  ).not.toBeInTheDocument();

  const liveIcon = screen.getByRole("status").querySelector("[data-query-timeline-icon]");
  const stepIcon = screen
    .getByRole("button", { name: /Query investigation started/i })
    .querySelector("[data-query-timeline-icon]");
  for (const icon of [liveIcon, stepIcon]) {
    expect(icon).toHaveClass(
      "inline-flex",
      "size-3.5",
      "shrink-0",
      "items-center",
      "justify-center",
    );
  }
  expect(liveIcon?.querySelector("svg")).toHaveClass("animate-spin");
  expect(stepIcon?.querySelector("svg")).not.toHaveClass("animate-spin");
});

it("renders retrieved chunks as source passages and keeps chunk IDs in technical details", () => {
  const firstChunkId = "01a2353f-92e5-7fc9-83f8-ae9ef4c321b3";
  const secondChunkId = "01a2353f-92c2-7932-a4f2-f3b50e18f6ab";
  render(
    <QueryAgentTimeline
      events={[
        {
          id: "source_search",
          sequence: 1,
          kind: "tool_call",
          status: "completed",
          title: "Hybrid RAG search",
          toolName: "search_documents",
          toolInput: '{"query":"release decision","mode":"hybrid"}',
          toolOutput: `hybrid search returned 2 authorized evidence chunks.\n\n[${firstChunkId}] Release Decisions.md: The rollout is planned in two stages.\n\n[chunk_id=${secondChunkId} doc_id=01a2353f-92c2-726e-8ac9-0572368317ec page=4] Meeting Notes.md: Security review is the release gate.`,
          detail: "Found 2 authorized evidence passages.",
        },
      ]}
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: "Query investigation" }));
  fireEvent.click(screen.getByRole("button", { name: /Hybrid RAG search/i }));
  fireEvent.click(
    screen.getByRole("button", { name: /Result Found 2 authorized evidence passages/i }),
  );

  expect(screen.getByText("Release Decisions.md")).toBeInTheDocument();
  expect(screen.getByText("Meeting Notes.md")).toBeInTheDocument();
  expect(screen.getByText("Evidence passage 02 · Page 4")).toBeInTheDocument();
  expect(screen.getByText("The rollout is planned in two stages.")).toBeInTheDocument();
  expect(screen.getByText("Release Decisions.md").closest("article")).toHaveClass(
    "rounded-[1.5rem]",
    "w-full",
    "overflow-hidden",
  );
  expect(screen.queryByText(firstChunkId)).not.toBeInTheDocument();
  expect(screen.queryByText(secondChunkId)).not.toBeInTheDocument();

  fireEvent.click(
    screen.getByRole("button", { name: /Technical details Full tool output and source IDs/i }),
  );
  expect(screen.getByText(new RegExp(firstChunkId))).toBeInTheDocument();
  expect(screen.getByText(new RegExp(secondChunkId))).toBeInTheDocument();
});

it("warns explicitly when the provider could not run the tool planner", () => {
  render(
    <QueryAgentTimeline
      events={[
        {
          id: "degraded_1",
          sequence: 1,
          kind: "thinking",
          status: "completed",
          title: "Degraded retrieval mode",
          detail: "The provider does not support native tools.",
        },
      ]}
      metrics={{ agenticMode: "degraded_retrieval" }}
    />,
  );

  expect(screen.getByText("Degraded retrieval mode.")).toBeInTheDocument();
  expect(screen.getByText(/did not accept native tool calls/)).toBeInTheDocument();
});
