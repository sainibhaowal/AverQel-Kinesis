import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import RichMessageRenderer from "@/app/dashboard/query/_components/messages/RichMessageRenderer";
import TableFullscreenWrapper from "@/app/dashboard/query/_components/blocks/TableFullscreenWrapper";
import UserMessage from "@/app/dashboard/query/_components/messages/UserMessage";
import PastedTextChip from "@/app/dashboard/query/_components/composer/PastedTextChip";
import type { QueryThreadMessage } from "@/app/dashboard/query/_lib/stream-protocol";

function makeAssistantMessage(overrides: Partial<QueryThreadMessage> = {}): QueryThreadMessage {
  return {
    id: "assistant-1",
    role: "assistant",
    content: "Answer text",
    rawContent: "Answer text",
    createdAt: "2026-12-03T10:00:00Z",
    status: "ready",
    citations: [],
    blocks: [],
    artifacts: [],
    trace: null,
    followups: [],
    statusHistory: [],
    output: [],
    files: [],
    activeVersionIndex: 0,
    versionCount: 1,
    versions: [],
    ...overrides,
  };
}

function makeUserMessage(content: string): QueryThreadMessage {
  return {
    id: "user-1",
    role: "user",
    content,
    rawContent: content,
    createdAt: "2026-12-03T10:00:00Z",
    status: "ready",
    citations: [],
    blocks: [],
    artifacts: [],
    trace: null,
    followups: [],
    statusHistory: [],
    output: [],
    files: [],
    activeVersionIndex: 0,
    versionCount: 1,
    versions: [
      {
        id: "user-1-v1",
        versionIndex: 0,
        sourceType: "user",
        createdAt: "2026-12-03T10:00:00Z",
        content,
        rawContent: content,
        citations: [],
        blocks: [],
        artifacts: [],
        trace: null,
        followups: [],
        statusHistory: [],
        output: [],
        files: [],
        status: "ready",
      },
    ],
    activeVersionId: "user-1-v1",
  };
}

describe("Query UI enhancements", () => {
  it("renders SearchDegradedNote only when searchDegraded is true", () => {
    const { rerender } = render(
      <RichMessageRenderer
        message={makeAssistantMessage({ searchDegraded: false })}
        isStreaming={false}
        onPreviewDocument={vi.fn()}
        onFollowupSelect={vi.fn()}
      />,
    );
    expect(screen.queryByText(/Search ran in partial or fallback mode/i)).not.toBeInTheDocument();

    rerender(
      <RichMessageRenderer
        message={makeAssistantMessage({ searchDegraded: true })}
        isStreaming={false}
        onPreviewDocument={vi.fn()}
        onFollowupSelect={vi.fn()}
      />,
    );
    expect(screen.getByText(/Search ran in partial or fallback mode/i)).toBeInTheDocument();
  });

  it("opens and closes TableFullscreenWrapper dialog", () => {
    render(
      <TableFullscreenWrapper>
        <table>
          <tbody>
            <tr>
              <td>Revenue</td>
              <td>100</td>
            </tr>
          </tbody>
        </table>
      </TableFullscreenWrapper>,
    );

    fireEvent.click(screen.getByRole("button", { name: /expand table fullscreen/i }));
    expect(screen.getByRole("dialog", { name: /expanded table view/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /close fullscreen table/i }));
    expect(screen.queryByRole("dialog", { name: /expanded table view/i })).not.toBeInTheDocument();
  });

  it("collapses long UserMessage and toggles Show more / Show less", () => {
    const longContent = Array.from({ length: 12 }, (_, idx) => `Line ${idx + 1}`).join("\n");
    render(
      <UserMessage
        message={makeUserMessage(longContent)}
        canEdit={false}
        onStartEdit={vi.fn()}
        onCancelEdit={vi.fn()}
        onDraftChange={vi.fn()}
        onSaveEdit={vi.fn()}
        onActivateVersion={vi.fn()}
      />,
    );

    const toggle = screen.getByRole("button", { name: /show more/i });
    fireEvent.click(toggle);
    expect(screen.getByRole("button", { name: /show less/i })).toBeInTheDocument();
  });

  it("renders PastedTextChip and handles expand/remove actions", () => {
    const onExpand = vi.fn();
    const onRemove = vi.fn();
    render(
      <PastedTextChip
        block={{ id: "p1", text: "Hello\nWorld", lineCount: 2 }}
        onExpandToInput={onExpand}
        onRemove={onRemove}
      />,
    );

    expect(screen.getByText(/Pasted text \(2 lines/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /expand pasted text/i }));
    expect(onExpand).toHaveBeenCalledWith("p1");
    fireEvent.click(screen.getByRole("button", { name: /remove pasted text/i }));
    expect(onRemove).toHaveBeenCalledWith("p1");
  });
});
