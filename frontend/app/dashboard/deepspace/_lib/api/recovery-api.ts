import { fetchWithAuth } from "@/lib/api";

export interface ExecutionClaimCheckpoint {
  conversation_id: string;
  status: string;
  prompt: string;
  turn_number: number;
  round_index: number;
  last_tool?: string | null;
  tools_completed?: string[];
  partial_answer?: string;
  reason?: string | null;
  updated_at?: number;
}

export interface ConversationRecoveryState {
  resumable: boolean;
  claim: ExecutionClaimCheckpoint | null;
}

export async function getRecoveryState(conversationId: string): Promise<ConversationRecoveryState> {
  const res = (await fetchWithAuth(
    `/deepspace/chats/${encodeURIComponent(conversationId)}/recovery`,
  )) as Response;
  if (!res.ok) {
    return { resumable: false, claim: null };
  }
  return (await res.json()) as ConversationRecoveryState;
}

export async function dismissRecoveryState(
  conversationId: string,
): Promise<ConversationRecoveryState> {
  const res = (await fetchWithAuth(
    `/deepspace/chats/${encodeURIComponent(conversationId)}/recovery/dismiss`,
    { method: "POST" },
  )) as Response;
  if (!res.ok) {
    return { resumable: false, claim: null };
  }
  return (await res.json()) as ConversationRecoveryState;
}
