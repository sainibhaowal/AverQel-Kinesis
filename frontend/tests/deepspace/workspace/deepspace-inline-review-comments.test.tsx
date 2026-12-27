import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import DeepSpaceComposer from "@/app/dashboard/deepspace/_components/composer/DeepSpaceComposer";
import InlineDiffCommentTable from "@/app/dashboard/deepspace/_components/visuals/InlineDiffCommentTable";
import { formatReviewCommentsPrompt } from "@/app/dashboard/deepspace/_lib/modules/review-comments";

vi.mock("@/app/dashboard/deepspace/_lib/api/voice-api", () => ({
  transcribeDeepSpaceAudio: vi.fn(),
}));

describe("Inline Diff Line Review Comments & Quote-to-Composer", () => {
  it("selects a line range in InlineDiffCommentTable and attaches a structured comment", () => {
    const onAdd = vi.fn();
    render(
      <InlineDiffCommentTable
        filePath="src/auth.ts"
        keyPrefix="test"
        diffLines={[
          { type: "unchanged", text: "const token = getToken();" },
          { type: "added", text: "if (!token) return null;" },
          { type: "unchanged", text: "return verify(token);" },
        ]}
        renderLine={(t) => t}
        onAddReviewComment={onAdd}
      />,
    );

    // Click line 1, then Shift+Click line 2
    fireEvent.click(screen.getByRole("button", { name: "Comment on line 1" }));
    fireEvent.click(screen.getByRole("button", { name: "Comment on line 2" }), { shiftKey: true });

    expect(screen.getByTestId("inline-review-comment-box")).toBeTruthy();
    expect(screen.getByText(/src\/auth\.ts:L1-L2/i)).toBeTruthy();

    fireEvent.change(screen.getByPlaceholderText(/Write a review comment/i), {
      target: { value: "Throw 401 instead of returning null" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Attach to Composer" }));

    expect(onAdd).toHaveBeenCalledWith({
      path: "src/auth.ts",
      startLine: 1,
      endLine: 2,
      snippet: "const token = getToken();\nif (!token) return null;",
      comment: "Throw 401 instead of returning null",
      side: "context",
    });
  });

  it("renders review comment chips in DeepSpaceComposer and formats the combined prompt", () => {
    const onSubmit = vi.fn();
    const onRemove = vi.fn();
    const comments = [
      {
        id: "c1",
        path: "src/auth.ts",
        startLine: 1,
        endLine: 2,
        snippet: "if (!token) return null;",
        comment: "Throw 401 instead",
      },
    ];

    render(
      <DeepSpaceComposer
        conversationId="conv-1"
        query=""
        isStreaming={false}
        onQueryChange={vi.fn()}
        onSubmit={onSubmit}
        onStop={vi.fn()}
        reviewComments={comments}
        onRemoveReviewComment={onRemove}
        onClearReviewComments={vi.fn()}
      />,
    );

    expect(screen.getByTestId("composer-review-comments")).toBeTruthy();
    expect(screen.getByText(/src\/auth\.ts:L1-L2/i)).toBeTruthy();

    // Send button is enabled even when query text is empty because a review comment is attached
    const sendBtn = screen.getByRole("button", { name: "Send message" });
    expect((sendBtn as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(sendBtn);
    expect(onSubmit).toHaveBeenCalled();

    const formatted = formatReviewCommentsPrompt(comments, "Also update unit tests.");
    expect(formatted).toContain("src/auth.ts:L1-L2");
    expect(formatted).toContain("Throw 401 instead");
    expect(formatted).toContain("if (!token) return null;");
    expect(formatted).toContain("Also update unit tests.");
  });
});
