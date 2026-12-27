import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DeepSpaceRevertModal from "@/app/dashboard/deepspace/_components/cards/DeepSpaceRevertModal";

const previewMock = vi.fn();
const applyMock = vi.fn();
const undoMock = vi.fn();

vi.mock("@/app/dashboard/deepspace/_lib/api/revert-api", () => ({
  previewMessageRevert: (...args: unknown[]) => previewMock(...args),
  applyMessageRevert: (...args: unknown[]) => applyMock(...args),
  undoLastRevert: (...args: unknown[]) => undoMock(...args),
}));

describe("DeepSpaceRevertModal", () => {
  beforeEach(() => {
    previewMock.mockReset();
    applyMock.mockReset();
    undoMock.mockReset();
  });

  it("lets the user inspect diffs, select specific files to revert, and rewind messages", async () => {
    previewMock.mockResolvedValue({
      message_id: "msg-1",
      has_undo_revert: true,
      files: [
        {
          path: "src/app.ts",
          status: "modified",
          additions: 2,
          deletions: 1,
          diff: "--- current/src/app.ts\n+++ reverted/src/app.ts\n-bad\n+good",
        },
        {
          path: "src/keep.ts",
          status: "added",
          additions: 0,
          deletions: 3,
          diff: "--- current/src/keep.ts\n+++ reverted/src/keep.ts (removed)",
        },
      ],
    });
    applyMock.mockResolvedValue({
      message_id: "msg-1",
      restored_files: ["src/app.ts"],
      removed_files: [],
      has_undo_revert: true,
      rewound_messages: 2,
    });

    const onReverted = vi.fn();
    const onClose = vi.fn();

    render(
      <DeepSpaceRevertModal
        conversationId="conv-1"
        messageId="msg-1"
        onClose={onClose}
        onReverted={onReverted}
        onUndone={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("src/app.ts")).toBeTruthy();
      expect(screen.getByText("src/keep.ts")).toBeTruthy();
    });

    // Expand diff for src/app.ts
    fireEvent.click(screen.getByRole("button", { name: "Preview diff for src/app.ts" }));
    expect(screen.getByText(/\+good/)).toBeTruthy();

    // Uncheck src/keep.ts so only src/app.ts is reverted
    fireEvent.click(screen.getByRole("button", { name: "Toggle src/keep.ts" }));
    expect(screen.getByText("1 of 2 changed files selected to revert")).toBeTruthy();

    // Enable message rewind
    fireEvent.click(screen.getByRole("checkbox"));

    // Apply revert
    fireEvent.click(screen.getByRole("button", { name: /Revert \(1 file\)/i }));

    await waitFor(() => {
      expect(applyMock).toHaveBeenCalledWith("conv-1", {
        messageId: "msg-1",
        selectedPaths: ["src/app.ts"],
        rewindMessages: true,
      });
      expect(onReverted).toHaveBeenCalled();
      expect(onClose).toHaveBeenCalled();
    });
  });

  it("supports Undo Last Revert from the modal", async () => {
    previewMock.mockResolvedValue({
      message_id: "msg-1",
      has_undo_revert: true,
      files: [],
    });
    undoMock.mockResolvedValue({
      restored_files: ["src/app.ts"],
      removed_files: [],
      has_undo_revert: false,
    });
    const onUndone = vi.fn();

    render(
      <DeepSpaceRevertModal
        conversationId="conv-1"
        messageId="msg-1"
        onClose={vi.fn()}
        onReverted={vi.fn()}
        onUndone={onUndone}
      />,
    );

    const undoBtn = await screen.findByRole("button", { name: /Undo Last Revert/i });
    fireEvent.click(undoBtn);

    await waitFor(() => {
      expect(undoMock).toHaveBeenCalledWith("conv-1");
      expect(onUndone).toHaveBeenCalled();
    });
  });
});
