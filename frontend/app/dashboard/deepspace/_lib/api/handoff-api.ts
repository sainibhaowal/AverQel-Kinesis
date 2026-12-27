import { fetchWithAuth } from "@/lib/api";

export type HandoffMode = "worktree" | "workspace" | "directory";

export interface HandoffRequest {
  mode: HandoffMode;
  branchName?: string;
  baseRef?: string;
  targetWorkspaceId?: string;
  targetPath?: string;
  targetName?: string;
  summary?: string;
  createNewSession?: boolean;
}

export interface HandoffResponse {
  conversation_id: string;
  forked: boolean;
  workspace_id: string;
  workspace_name: string;
  workspace_path: string;
  branch?: string | null;
  handoff_summary: string;
}

export async function handoffConversation(
  conversationId: string,
  options: HandoffRequest,
): Promise<HandoffResponse> {
  const res = (await fetchWithAuth(
    `/deepspace/chats/${encodeURIComponent(conversationId)}/handoff`,
    {
      method: "POST",
      body: JSON.stringify({
        mode: options.mode,
        branch_name: options.branchName,
        base_ref: options.baseRef,
        target_workspace_id: options.targetWorkspaceId,
        target_path: options.targetPath,
        target_name: options.targetName,
        summary: options.summary,
        create_new_session: options.createNewSession ?? false,
      }),
    },
  )) as Response;

  if (!res.ok) {
    const detail = await res.json().catch(() => null);
    throw new Error(
      (detail && typeof detail.detail === "string" && detail.detail) ||
        `Workspace handoff failed (HTTP ${res.status}).`,
    );
  }
  return (await res.json()) as HandoffResponse;
}
