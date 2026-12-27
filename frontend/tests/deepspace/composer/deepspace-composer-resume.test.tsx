import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import DeepSpaceComposer from "@/app/dashboard/deepspace/_components/composer/DeepSpaceComposer";

vi.mock("@/app/dashboard/deepspace/_lib/api/voice-api", () => ({
  transcribeDeepSpaceAudio: vi.fn(),
}));

describe("DeepSpaceComposer crash-recovery Resume button", () => {
  it("transforms Send into Resume when resumableCheckpoint is set and input is empty", () => {
    const onResume = vi.fn();
    const onDismiss = vi.fn();
    const onSubmit = vi.fn();

    const { rerender } = render(
      <DeepSpaceComposer
        conversationId="conv-123"
        query=""
        isStreaming={false}
        onQueryChange={vi.fn()}
        onSubmit={onSubmit}
        onStop={vi.fn()}
        resumableCheckpoint={{
          turnNumber: 2,
          roundIndex: 4,
          lastTool: "bash",
          reason: "App restarted mid-turn",
        }}
        onResumeCheckpoint={onResume}
        onDismissCheckpoint={onDismiss}
      />,
    );

    expect(screen.getByTestId("checkpoint-recovery-banner")).toBeTruthy();
    expect(screen.getByText(/turn 2, step 4 · bash/i)).toBeTruthy();

    const resumeBtn = screen.getByRole("button", { name: "Resume from checkpoint" });
    fireEvent.click(resumeBtn);
    expect(onResume).toHaveBeenCalledTimes(1);
    expect(onSubmit).not.toHaveBeenCalled();

    // When the user types a new message, the button switches back to normal Send message
    rerender(
      <DeepSpaceComposer
        conversationId="conv-123"
        query="Actually run pytest instead"
        isStreaming={false}
        onQueryChange={vi.fn()}
        onSubmit={onSubmit}
        onStop={vi.fn()}
        resumableCheckpoint={{
          turnNumber: 2,
          roundIndex: 4,
          lastTool: "bash",
        }}
        onResumeCheckpoint={onResume}
        onDismissCheckpoint={onDismiss}
      />,
    );

    expect(screen.queryByRole("button", { name: "Resume from checkpoint" })).toBeNull();
    expect(screen.getByRole("button", { name: "Send message" })).toBeTruthy();
  });
});
