import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const worktreeApi = vi.hoisted(() => ({
  createWorktree: vi.fn(),
  listWorktrees: vi.fn(),
}));

vi.mock("@/app/dashboard/deepspace/_lib/workspace/workspace-api", () => worktreeApi);
vi.mock("@/app/dashboard/deepspace/_components/cards/SelectWorkspaceDirectoryModal", () => ({
  default: () => null,
}));

import DeepSpaceWorkspaceMenu from "@/app/dashboard/deepspace/_components/composer/DeepSpaceWorkspaceMenu";
import type { Workspace } from "@/app/dashboard/deepspace/_lib/workspace/workspace-api";

function renderMenu(onCreateWorkspace = vi.fn()) {
  return render(
    <DeepSpaceWorkspaceMenu
      workspaces={[]}
      workspace={{ id: "plain-folder", name: "My folder" } as Workspace}
      onWorkspaceChange={vi.fn()}
      onCreateWorkspace={onCreateWorkspace}
    />,
  );
}

describe("workspace menu isolated worktree action", () => {
  beforeEach(() => {
    worktreeApi.createWorktree.mockReset();
    worktreeApi.listWorktrees.mockReset();
  });

  it("explains why worktree creation is unavailable for a plain folder", async () => {
    worktreeApi.listWorktrees.mockResolvedValue({
      worktrees: [],
      is_git_repo: false,
      message: "This workspace is not inside a Git repository.",
    });
    renderMenu();

    fireEvent.click(screen.getByRole("button", { name: "Workspace" }));

    expect(await screen.findByText("This workspace is not inside a Git repository.")).toBeVisible();
    expect(screen.getByRole("menuitem", { name: "New isolated git worktree" })).toBeDisabled();
    expect(worktreeApi.listWorktrees).toHaveBeenCalledWith("plain-folder");
    expect(worktreeApi.createWorktree).not.toHaveBeenCalled();
  });

  it("creates a worktree only after Git repository availability is confirmed", async () => {
    const onCreateWorkspace = vi.fn();
    worktreeApi.listWorktrees.mockResolvedValue({ worktrees: [], is_git_repo: true });
    worktreeApi.createWorktree.mockResolvedValue({
      name: "topic",
      branch: "deepspace/topic",
      directory: "/tmp/worktrees/topic",
      base_repo: "/tmp/project",
      head: "abc123",
      created_at: "2026-01-01T00:00:00Z",
    });
    renderMenu(onCreateWorkspace);
    fireEvent.click(screen.getByRole("button", { name: "Workspace" }));

    const createButton = await screen.findByRole("menuitem", {
      name: "New isolated git worktree",
    });
    await waitFor(() => expect(createButton).toBeEnabled());
    fireEvent.click(createButton);

    await waitFor(() =>
      expect(worktreeApi.createWorktree).toHaveBeenCalledWith({
        workspaceId: "plain-folder",
      }),
    );
    expect(onCreateWorkspace).toHaveBeenCalledWith("topic", "/tmp/worktrees/topic");
  });
});
