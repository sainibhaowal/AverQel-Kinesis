import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import BtwSidePanel from "@/app/components/ui/navigation/BtwSidePanel";

const fetchWithAuthMock = vi.fn();

vi.mock("@/lib/api", () => ({
  fetchWithAuth: (...args: unknown[]) => fetchWithAuthMock(...args),
}));

describe("BtwSidePanel", () => {
  it("submits an ephemeral side question with highlighted context and clears cleanly", async () => {
    fetchWithAuthMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ answer: "It runs in read-only mode.", model: "gpt-5-mini" }),
    });

    const onClose = vi.fn();
    const onClearSelectedText = vi.fn();

    render(
      <BtwSidePanel
        isOpen={true}
        onClose={onClose}
        conversationId="conv-123"
        endpoint="/deepspace/chats/conv-123/btw"
        surfaceLabel="DeepSpace"
        selectedText="sandbox_mode = read-only"
        onClearSelectedText={onClearSelectedText}
      />,
    );

    expect(screen.getByText("sandbox_mode = read-only")).toBeInTheDocument();

    const input = screen.getByPlaceholderText("Ask a quick /btw question...");
    fireEvent.change(input, { target: { value: "What does this setting do?" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByText("It runs in read-only mode.")).toBeInTheDocument();
    });
    expect(fetchWithAuthMock).toHaveBeenCalledWith(
      "/deepspace/chats/conv-123/btw",
      expect.objectContaining({ method: "POST" }),
    );

    fireEvent.click(screen.getByLabelText("Clear side-question thread"));
    expect(screen.queryByText("It runs in read-only mode.")).not.toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Close BTW side panel"));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
