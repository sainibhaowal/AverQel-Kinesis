import { fetchWithAuth } from "@/lib/api";

export interface TurnSnapshotSummary {
  message_id: string;
  role: string;
  turn?: number | null;
  file_count: number;
  created_at?: number | null;
}

export interface TurnSnapshotListResponse {
  snapshots: TurnSnapshotSummary[];
  has_undo_revert: boolean;
}

export interface RevertPreviewFile {
  path: string;
  status: "modified" | "added" | "deleted";
  additions: number;
  deletions: number;
  diff: string;
}

export interface RevertPreviewResponse {
  message_id: string;
  created_at?: number | null;
  has_undo_revert: boolean;
  files: RevertPreviewFile[];
}

export interface ApplyRevertResponse {
  message_id: string;
  restored_files: string[];
  removed_files: string[];
  has_undo_revert: boolean;
  rewound_messages: number;
}

export interface UndoRevertResponse {
  restored_files: string[];
  removed_files: string[];
  has_undo_revert: boolean;
}

export async function listTurnSnapshots(conversationId: string): Promise<TurnSnapshotListResponse> {
  const res = (await fetchWithAuth(
    `/deepspace/chats/${encodeURIComponent(conversationId)}/snapshots`,
  )) as Response;
  if (!res.ok) {
    throw new Error(`Failed to list snapshots (HTTP ${res.status}).`);
  }
  return (await res.json()) as TurnSnapshotListResponse;
}

export async function previewMessageRevert(
  conversationId: string,
  messageId: string,
): Promise<RevertPreviewResponse> {
  const res = (await fetchWithAuth(
    `/deepspace/chats/${encodeURIComponent(conversationId)}/revert/preview?message_id=${encodeURIComponent(messageId)}`,
  )) as Response;
  if (!res.ok) {
    const detail = await res.json().catch(() => null);
    throw new Error(
      (detail && typeof detail.detail === "string" && detail.detail) ||
        `No snapshot available for this message (HTTP ${res.status}).`,
    );
  }
  return (await res.json()) as RevertPreviewResponse;
}

export async function applyMessageRevert(
  conversationId: string,
  options: {
    messageId: string;
    selectedPaths: string[];
    rewindMessages: boolean;
  },
): Promise<ApplyRevertResponse> {
  const res = (await fetchWithAuth(
    `/deepspace/chats/${encodeURIComponent(conversationId)}/revert`,
    {
      method: "POST",
      body: JSON.stringify({
        message_id: options.messageId,
        selected_paths: options.selectedPaths,
        rewind_messages: options.rewindMessages,
      }),
    },
  )) as Response;
  if (!res.ok) {
    throw new Error(`Revert failed (HTTP ${res.status}).`);
  }
  return (await res.json()) as ApplyRevertResponse;
}

export async function undoLastRevert(conversationId: string): Promise<UndoRevertResponse> {
  const res = (await fetchWithAuth(
    `/deepspace/chats/${encodeURIComponent(conversationId)}/revert/undo`,
    { method: "POST" },
  )) as Response;
  if (!res.ok) {
    throw new Error(`Undo revert failed (HTTP ${res.status}).`);
  }
  return (await res.json()) as UndoRevertResponse;
}
