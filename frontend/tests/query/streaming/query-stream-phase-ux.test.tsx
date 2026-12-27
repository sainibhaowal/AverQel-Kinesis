import { fireEvent, render, screen } from "@testing-library/react";

import AssistantMessage from "@/app/dashboard/query/_components/messages/AssistantMessage";
import StatusHistoryPanel from "@/app/dashboard/query/_components/panels/StatusHistoryPanel";
import type { QueryThreadMessage } from "@/app/dashboard/query/_lib/stream-protocol";

const baseMessage: QueryThreadMessage = {
  id: "assistant-phase-1",
  role: "assistant",
  content: "",
  rawContent: "",
  createdAt: new Date().toISOString(),
  status: "streaming",
  citations: [],
  blocks: [],
  artifacts: [],
  trace: null,
  followups: [],
  statusHistory: [],
  output: [],
  files: [],
  structured: null,
  error: null,
  activeVersionId: "assistant-phase-1-v1",
  activeVersionIndex: 1,
  versionCount: 1,
  versions: [
    {
      id: "assistant-phase-1-v1",
      versionIndex: 1,
      sourceType: "initial",
      createdAt: new Date().toISOString(),
      content: "",
      rawContent: "",
      citations: [],
      blocks: [],
      artifacts: [],
      trace: null,
      followups: [],
      statusHistory: [],
      output: [],
      files: [],
      structured: null,
      error: null,
      status: "streaming",
    },
  ],
};

describe("stream phase UX", () => {
  it("shows explicit grounding state before answer text", () => {
    render(
      <AssistantMessage
        message={{ ...baseMessage, streamPhase: "grounding" }}
        isStreaming={true}
        onRetry={() => {}}
        onPreviewDocument={() => {}}
        onFollowupSelect={() => {}}
      />,
    );

    expect(screen.getByText(/grounding answer/i)).toBeInTheDocument();
  });

  it("keeps the retrieval activity timeline visible while streaming", () => {
    render(
      <AssistantMessage
        message={{
          ...baseMessage,
          statusHistory: [
            {
              code: "query_rag_tool_1",
              label: "Searching documents",
              state: "running",
              detail: "Query RAG tool is running within the current document scope",
              activityKind: "tool",
              toolName: "search_documents",
              toolRequest: '{"query":"refund policy","mode":"semantic"}',
            },
          ],
        }}
        isStreaming={true}
        onRetry={() => {}}
        onPreviewDocument={() => {}}
        onFollowupSelect={() => {}}
      />,
    );

    expect(screen.getByText("Query activity…")).toBeInTheDocument();
    const searchStepButton = screen.getByRole("button", {
      name: /Semantic document search/i,
    });
    expect(searchStepButton).toBeInTheDocument();
    fireEvent.click(searchStepButton);
    expect(screen.getByText("Request")).toBeInTheDocument();
    expect(screen.getAllByText(/refund policy/)).toHaveLength(2);
  });

  it("renders a public evidence plan and deterministic RAG tool cards in order", () => {
    render(
      <StatusHistoryPanel
        isStreaming
        entries={[
          {
            code: "query_rag_plan_1",
            label: "Evidence plan · Round 1",
            state: "completed",
            detail: "Next: BM25 keyword search → Reading evidence chunks.",
            activityKind: "commentary",
            timestamp: "2026-04-06T12:00:01Z",
          },
          {
            code: "query_rag_tool_1",
            label: "BM25 keyword search",
            state: "completed",
            detail: "Found 3 scoped evidence chunk(s)",
            activityKind: "tool",
            toolName: "search_bm25_keyword",
            toolRequest: '{"query":"INV-2026"}',
            toolResult: "Found 3 scoped evidence chunk(s)",
            timestamp: "2026-04-06T12:00:02Z",
          },
          {
            code: "query_rag_tool_2",
            label: "Analyzing tabular dataset",
            state: "completed",
            detail: "Analyzed sales.csv: matched 12 row(s).",
            activityKind: "tool",
            toolName: "analyze_dataset",
            toolRequest:
              '{"document_id":"12345678-1234-1234-1234-1234567890ab","operation":"aggregate"}',
            toolResult: "Analyzed sales.csv: matched 12 row(s).",
            timestamp: "2026-04-06T12:00:03Z",
          },
        ]}
      />,
    );

    expect(screen.getByText("Evidence plan · Round 1")).toBeInTheDocument();
    expect(
      screen.getByText("Next: BM25 keyword search → Reading evidence chunks."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Search exact terms/i })).toBeInTheDocument();
    expect(screen.getAllByText(/INV-2026/)).toHaveLength(2);
    expect(screen.getByRole("button", { name: /Analyze table data/i })).toBeInTheDocument();
    expect(screen.getByText(/1\s+plan\s+·\s+2 tools/i)).toBeInTheDocument();
  });

  it("renders delegated Query researcher activity as a distinct agent step", () => {
    render(
      <StatusHistoryPanel
        isStreaming
        entries={[
          {
            code: "query_agent_child-1",
            label: "Research subagent: rollout decision",
            state: "running",
            activityKind: "agent",
            agentId: "child-1",
            parentToolCallId: "call-parent",
            toolName: "delegate_research",
            toolCallId: "query_agent_child-1",
            toolRequest: '{"question":"Find rollout decision"}',
          },
        ]}
      />,
    );

    expect(screen.getByText(/1 agent$/i)).toBeInTheDocument();
    const agentStepButton = screen.getByRole("button", {
      name: /Research subagent: rollout decision/i,
    });
    expect(agentStepButton).toBeInTheDocument();
    fireEvent.click(agentStepButton);
    expect(screen.getByText("Request")).toBeInTheDocument();
    expect(screen.getByText(/Find rollout decision/)).toBeInTheDocument();
  });

  it("does not render legacy free-form provider commentary", () => {
    render(
      <StatusHistoryPanel
        entries={[
          {
            code: "query_rag_plan_1",
            label: "Internal thinking · Step 1",
            state: "completed",
            detail: "PRIVATE REASONING MUST NOT RENDER",
            activityKind: "commentary",
          },
          {
            code: "query_rag_tool_1",
            label: "BM25 keyword search",
            state: "completed",
            activityKind: "tool",
            toolName: "search_bm25_keyword",
            toolResult: "Found 2 authorized evidence chunks",
          },
        ]}
      />,
    );

    expect(screen.queryByText("PRIVATE REASONING MUST NOT RENDER")).not.toBeInTheDocument();
    expect(screen.getByText("BM25 keyword search", { selector: "p" })).toBeInTheDocument();
  });
});
