import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DeepSpaceHandoffModal from "@/app/dashboard/deepspace/_components/cards/DeepSpaceHandoffModal";

const handoffMock = vi.fn();

vi.mock("@/app/dashboard/deepspace/_lib/api/handoff-api", () => ({
  handoffConversation: (...args: unknown[]) => handoffMock(...args),
}));

describe("DeepSpaceHandoffModal", () => {
  beforeEach(() => {
    handoffMock.mockReset();
  });

  it("supports handing off to a new Git worktree branch with summary", async () => {
    handoffMock.mockResolvedValue({
      conversation_id: "conv-1",
      forked: false,
      workspace_id: "ws-wt",
      workspace_name: "fix-auth-bug",
      workspace_path: "/repo/.worktrees/fix-auth-bug",
      branch: "fix/auth-bug",
      handoff_summary: "Fix token refresh",
    });

    const onCompleted = vi.fn();
    const onClose = vi.fn();

    render(
      <DeepSpaceHandoffModal
        conversationId="conv-1"
        workspaces={[
          {
            id: "ws-1",
            slug: "main-repo",
            name: "Main Repo",
            path: "/repo",
            status: "ok",
            is_default: true,
          },
          {
            id: "ws-2",
            slug: "docs-repo",
            name: "Docs Repo",
            path: "/docs",
            status: "ok",
            is_default: false,
          },
        ]}
        activeWorkspaceId="ws-1"
        defaultSummary="Fix token refresh"
        onClose={onClose}
        onCompleted={onCompleted}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText(/fix\/auth-bug/i), {
      target: { value: "fix/auth-bug" },
    });
    fireEvent.change(screen.getByPlaceholderText(/e\.g\. main/i), {
      target: { value: "main" },
    });

    fireEvent.click(screen.getByRole("button", { name: /Hand Off & Switch/i }));

    await waitFor(() => {
      expect(handoffMock).toHaveBeenCalledWith("conv-1", {
        mode: "worktree",
        branchName: "fix/auth-bug",
        baseRef: "main",
        targetWorkspaceId: undefined,
        targetPath: undefined,
        targetName: undefined,
        summary: "Fix token refresh",
        createNewSession: false,
      });
      expect(onCompleted).toHaveBeenCalled();
      expect(onClose).toHaveBeenCalled();
    });
  });

  it("supports handing off to another directory path and forking into a new session", async () => {
    handoffMock.mockResolvedValue({
      conversation_id: "conv-2",
      forked: true,
      workspace_id: "ws-new",
      workspace_name: "Frontend App",
      workspace_path: "/projects/frontend-app",
      handoff_summary: "Move UI work",
    });

    render(
      <DeepSpaceHandoffModal
        conversationId="conv-1"
        workspaces={[
          {
            id: "ws-1",
            slug: "main-repo",
            name: "Main Repo",
            path: "/repo",
            status: "ok",
            is_default: true,
          },
        ]}
        activeWorkspaceId="ws-1"
        defaultSummary="Move UI work"
        onClose={vi.fn()}
        onCompleted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /New Directory/i }));
    fireEvent.change(screen.getByPlaceholderText(/\/path\/to\/project-folder/i), {
      target: { value: "/projects/frontend-app" },
    });
    fireEvent.change(screen.getByPlaceholderText(/My Project/i), {
      target: { value: "Frontend App" },
    });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: /Hand Off & Switch/i }));

    await waitFor(() => {
      expect(handoffMock).toHaveBeenCalledWith("conv-1", {
        mode: "directory",
        branchName: undefined,
        baseRef: undefined,
        targetWorkspaceId: undefined,
        targetPath: "/projects/frontend-app",
        targetName: "Frontend App",
        summary: "Move UI work",
        createNewSession: true,
      });
    });
  });
});
