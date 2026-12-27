"use client";
import type { QueuedTurn, QueueState } from "./chat-client-shared";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect } from "react";
import { createPortal } from "react-dom";
import toast from "react-hot-toast";
import { usePathname } from "next/navigation";
import { useAuth } from "@/app/context/AuthContext";
import { hasAdminRole } from "@/lib/auth/roles";

import {} from "lucide-react";
import ChatSidebar from "@/app/components/dashboard/ChatSidebar";
import DeepSpaceJobsPanel from "../panels/DeepSpaceJobsPanel";
import DeepSpaceAgentTeamPanel from "../panels/DeepSpaceAgentTeamPanel";
import DeepSpaceWorkflowEditor from "../workspace/DeepSpaceWorkflowEditor";
import { WorkflowsTab, TrajectoryTab, DeliverablesTab } from "../panels/DeepSpaceSidePanel";
import { fetchWithAuth } from "@/lib/api";
import { connectMarketplaceEntry, getMCPServer } from "@/lib/domain/mcp-api";
import {
  chooseModel,
  letDeepSpaceChoose,
  readConversationModel,
} from "../../_lib/streaming/model-selection";
import { useRealtimeEvents } from "@/lib/domain/realtime";
import { saveMCPActiveContext } from "@/lib/domain/mcp-context";
import {} from "@/lib/domain/providers-api";
import type { ProviderConfig, ModelReasoningCapabilities } from "@/lib/domain/providers-api";

import { useDeepSpaceStream } from "../../_hooks/useDeepSpaceStream";
import { useDeepSpaceThreadAutoFollow } from "../../_hooks/useDeepSpaceThreadAutoFollow";
import {} from "../../_lib/deepspace-thread";
import {} from "../../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../../_lib/api/queue-api";
import type { ReasoningEffort } from "../../_lib/streaming/reasoning-options";
import type {} from "../../_lib/streaming/deepspace-stream";
import type {
  GalleryAssetRef,
  GalleryAssetRetention,
} from "../../../query/_components/blocks/GalleryBlock";
import {} from "../../_lib/streaming/live-token-metrics";

import DeepSpaceComposer, { type DeepSpaceRuntimePhase } from "../composer/DeepSpaceComposer";
import type { DeepSpaceAgentNotePreview } from "../workspace/DeepSpaceEditor";
import DeepSpaceThread from "../DeepSpaceThread";
import DeepSpaceApprovalCard from "../cards/DeepSpaceApprovalCard";
import DeepSpaceQuestionCard, {
  type MCPConnectionPromptOption,
} from "../cards/DeepSpaceQuestionCard";
import DeepSpaceAgentTree from "../workspace/DeepSpaceAgentTree";
import DeepSpaceSidePanel, { type DeepSpaceSidePanelTab } from "../panels/DeepSpaceSidePanel";
import {} from "../../_lib/workspace/workspace-panel-api";
import { normalizeWorkspaceFilePath } from "../../_lib/workspace/workspace-wrap-files";
import {} from "../../_lib/api/agent-mode-api";
import type { AgentMode } from "../../_lib/api/agent-mode-api";
import {} from "../../_lib/workspace/workspace-api";
import type { Workspace } from "../../_lib/workspace/workspace-api";
import DeepSpaceScrollTracker from "../workspace/DeepSpaceScrollTracker";
import {} from "../workspace/DeepSpaceOperationalSummary";
import DeepSpaceGoalBar from "../workspace/DeepSpaceGoalBar";
import { forkConversation } from "../../_lib/api/conversation-api";
import DeepSpaceRevertModal from "../cards/DeepSpaceRevertModal";
import DeepSpaceHandoffModal from "../cards/DeepSpaceHandoffModal";
import {
  formatReviewCommentsPrompt,
  type LineReviewComment,
} from "../../_lib/modules/review-comments";
import {} from "../../_lib/api/recovery-api";

// Deep links name a conversation with this query parameter. The DeepSpace
// page reads the same name when it opens a conversation from a link.

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function useChatQueueActions(deps: Record<string, any>) {
  const {
    activeConversationId,
    activeConversationIdRef,
    activeRequestId,
    activeRequestIdRef,
    cancelStream,
    editingQueuedTurn,
    editingQueuedTurnRef,
    getReadyConversationId,
    loadQueueState,
    loadQueuedTurns,
    query,
    queueAction,
    queueEditDraftRef,
    queueEditSaveInProgressRef,
    queueReconnectRef,
    queueState,
    queuedTurns,
    reconnectToQueuedRun,
    requestReasoningEffort,
    requestServerCancellation,
    resumedRunRef,
    setEditingQueuedTurn,
    setQuery,
    setQueueAction,
    setQueueState,
    setQueuedTurns,
    state,
    stream,
    thinkingEnabled,
  } = deps;
  const enqueueTurn = useCallback(
    async (
      nextQuery: string,
      steer = false,
      attachmentFileIds: string[] = [],
      regenerateMessageId?: string,
      clientRequestId?: string,
    ): Promise<boolean> => {
      const prompt = nextQuery.trim();
      const conversationId = getReadyConversationId();
      if ((!prompt && !attachmentFileIds.length && !regenerateMessageId) || !conversationId) {
        return false;
      }
      const requestId = clientRequestId ?? crypto.randomUUID();
      try {
        const response = await fetchWithSingle503Retry(`/deepspace/chats/${conversationId}/queue`, {
          method: "POST",
          body: JSON.stringify({
            message: prompt,
            client_request_id: requestId,
            regenerate_message_id: regenerateMessageId,
            thinking_enabled: thinkingEnabled,
            reasoning_effort: requestReasoningEffort,
            steer,
            attachment_file_ids: attachmentFileIds,
          }),
        });
        if (!response.ok) {
          throw new Error(
            `${await apiResponseError(response, "DeepSpace could not queue this message.")} Your draft is still available.`,
          );
        }
        const turn = (await response.json()) as {
          client_request_id: string;
          regenerate_message_id?: string | null;
          prompt: string;
          priority: number;
          sequence: number;
          status:
            | "queued"
            | "running"
            | "cancelling"
            | "awaiting_user"
            | "awaiting_approval"
            | "failed";
        };
        const isStillSelected = getReadyConversationId() === conversationId;
        if (isStillSelected && activeConversationIdRef.current === conversationId) {
          setQueuedTurns((current: QueuedTurn[]) =>
            [
              ...current.filter(
                (item: QueuedTurn) => item.clientRequestId !== turn.client_request_id,
              ),
              {
                clientRequestId: turn.client_request_id,
                regenerateMessageId: turn.regenerate_message_id ?? null,
                prompt: turn.prompt,
                priority: turn.priority,
                sequence: turn.sequence,
                status: turn.status,
              },
            ].sort(
              (left: QueuedTurn, right: QueuedTurn) =>
                Number(left.status === "failed") - Number(right.status === "failed") ||
                right.priority - left.priority ||
                left.sequence - right.sequence,
            ),
          );
        }
        if (isStillSelected && !regenerateMessageId) setQuery("");
        if (steer && isStillSelected) {
          void requestServerCancellation().catch(() => {
            toast.error(
              "The steering request was saved, but cancelling the active response failed.",
            );
          });
          cancelStream();
          reconnectToQueuedRun(conversationId, requestId);
        }
        return true;
      } catch (error) {
        toast.error(
          error instanceof Error
            ? error.message
            : "Unable to queue this message. Your draft is still available.",
        );
        return false;
      }
    },
    [
      cancelStream,
      getReadyConversationId,
      reconnectToQueuedRun,
      requestServerCancellation,
      thinkingEnabled,
      requestReasoningEffort,
    ],
  );

  useEffect(() => {
    const conversationId = getReadyConversationId();
    const requestId = queueState.activeRequestId;
    if (!conversationId || !requestId || state.isStreaming) return;
    if (
      resumedRunRef.current?.conversationId === conversationId &&
      resumedRunRef.current?.requestId === requestId
    ) {
      return;
    }
    reconnectToQueuedRun(conversationId, requestId);
  }, [
    activeConversationId,
    queueState.activeRequestId,
    reconnectToQueuedRun,
    getReadyConversationId,
    state.currentConversationId,
    state.isStreaming,
  ]);

  useEffect(() => {
    const conversationId = getReadyConversationId();
    const hasWaitingTurn = queuedTurns.some((turn: QueuedTurn) => turn.status === "queued");
    if (
      !conversationId ||
      !hasWaitingTurn ||
      queueState.paused ||
      queueState.activeRequestId ||
      state.isStreaming
    ) {
      return;
    }

    // A queued turn has no worker behind it yet, so the browser only
    // watches the queue state. The claim is picked up by the effect above,
    // which attaches to a turn a worker has actually started.
    let cancelled = false;
    let timer: number | undefined;
    const refreshQueueState = async () => {
      await loadQueueState(conversationId);
      if (!cancelled) timer = window.setTimeout(refreshQueueState, 4_000);
    };
    timer = window.setTimeout(refreshQueueState, 2_000);

    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [
    activeConversationId,
    getReadyConversationId,
    loadQueueState,
    queueState.activeRequestId,
    queueState.paused,
    queuedTurns,
    state.currentConversationId,
    state.isStreaming,
  ]);

  const startQueuedTurnEdit = useCallback(
    (clientRequestId: string) => {
      if (editingQueuedTurn || queueAction) return;
      const turn = queuedTurns.find((item: QueuedTurn) => item.clientRequestId === clientRequestId);
      if (!turn || turn.status !== "queued") return;
      queueEditDraftRef.current = query;
      setQuery(turn.prompt);
      const edit = {
        clientRequestId: turn.clientRequestId,
        originalPrompt: turn.prompt,
      };
      editingQueuedTurnRef.current = edit;
      setEditingQueuedTurn(edit);
    },
    [editingQueuedTurn, query, queueAction, queuedTurns],
  );

  const cancelQueuedTurnEdit = useCallback(() => {
    if (queueAction) return;
    editingQueuedTurnRef.current = null;
    setEditingQueuedTurn(null);
    setQuery(queueEditDraftRef.current ?? "");
    queueEditDraftRef.current = null;
  }, [queueAction]);

  const saveQueuedTurnEdit = useCallback(
    async (clientRequestId: string, message: string): Promise<boolean> => {
      const conversationId = getReadyConversationId();
      const edit = editingQueuedTurn;
      const prompt = message.trim();
      if (
        !conversationId ||
        !edit ||
        edit.clientRequestId !== clientRequestId ||
        !prompt ||
        queueAction
      ) {
        return false;
      }

      queueEditSaveInProgressRef.current = true;
      setQueueAction(`edit:${clientRequestId}`);
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/queue/${encodeURIComponent(clientRequestId)}`,
          {
            method: "PATCH",
            body: JSON.stringify({ message: prompt, expected_prompt: edit.originalPrompt }),
          },
        )) as Response;
        if (!response.ok) {
          let messageFromServer = "Unable to update this queued prompt.";
          let errorCode: string | undefined;
          try {
            const payload = (await response.json()) as {
              error?: { code?: string; message?: string };
              detail?: { code?: string; message?: string } | string;
              code?: string;
              message?: string;
            };
            const detail = payload.detail;
            errorCode =
              (typeof detail === "object" ? detail.code : undefined) ??
              payload.error?.code ??
              payload.code;
            messageFromServer =
              (typeof detail === "string" ? detail : detail?.message) ??
              payload.error?.message ??
              payload.message ??
              messageFromServer;
          } catch {
            // Keep the actionable fallback when the server did not return JSON.
          }

          if (response.status === 409 || response.status === 404) {
            await loadQueuedTurns(conversationId);
            editingQueuedTurnRef.current = null;
            setEditingQueuedTurn(null);
            queueEditDraftRef.current = null;
            toast.error(
              errorCode === "QUEUE_TURN_EDIT_CONFLICT"
                ? "This prompt changed in another tab. Your text is still in the composer; reopen the latest queue item to apply it."
                : "This prompt already started or was removed. Your edited text is still in the composer.",
            );
            return false;
          }
          throw new Error(messageFromServer);
        }
        if (getReadyConversationId() !== conversationId) return true;

        const updated = (await response.json()) as {
          client_request_id: string;
          prompt: string;
        };
        if (activeConversationIdRef.current === conversationId) {
          setQueuedTurns((current: QueuedTurn[]) =>
            current.map((turn: QueuedTurn) =>
              turn.clientRequestId === updated.client_request_id
                ? { ...turn, prompt: updated.prompt }
                : turn,
            ),
          );
        }
        editingQueuedTurnRef.current = null;
        setEditingQueuedTurn(null);
        setQuery(queueEditDraftRef.current ?? "");
        queueEditDraftRef.current = null;
        toast.success("Queued prompt updated in the same position.");
        return true;
      } catch (error) {
        toast.error(
          error instanceof Error ? error.message : "Unable to update this queued prompt.",
        );
        return false;
      } finally {
        queueEditSaveInProgressRef.current = false;
        setQueueAction(null);
      }
    },
    [editingQueuedTurn, getReadyConversationId, loadQueuedTurns, queueAction],
  );

  const cancelQueuedTurn = useCallback(
    async (clientRequestId: string) => {
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/queued/${encodeURIComponent(clientRequestId)}/cancel`,
          { method: "POST" },
        )) as Response;
        if (!response.ok) throw new Error("Unable to cancel queued message");
        if (editingQueuedTurn?.clientRequestId === clientRequestId) {
          editingQueuedTurnRef.current = null;
          setEditingQueuedTurn(null);
          queueEditDraftRef.current = null;
        }
        setQueuedTurns((current: QueuedTurn[]) =>
          current.filter((turn: QueuedTurn) => turn.clientRequestId !== clientRequestId),
        );
      } catch {
        toast.error("Unable to remove the queued message.");
      }
    },
    [editingQueuedTurn],
  );

  const retryFailedTurn = useCallback(
    async (clientRequestId: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId || queueAction) return;
      const retryRequestId = crypto.randomUUID();
      setQueueAction(clientRequestId);
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/queue/${encodeURIComponent(clientRequestId)}/retry`,
          {
            method: "POST",
            body: JSON.stringify({ client_request_id: retryRequestId }),
          },
        )) as Response;
        if (!response.ok) {
          let message = "Unable to retry this prompt.";
          try {
            const payload = (await response.json()) as {
              detail?: { message?: string } | string;
              message?: string;
            };
            message =
              (typeof payload.detail === "string" ? payload.detail : payload.detail?.message) ??
              payload.message ??
              message;
          } catch {
            // Keep the actionable fallback if the server did not return JSON.
          }
          throw new Error(message);
        }
        if (getReadyConversationId() !== conversationId) return;
        const retry = (await response.json()) as {
          client_request_id?: string | null;
          status?: string;
        };
        const nextState = await loadQueueState(conversationId);
        await loadQueuedTurns(conversationId);
        const requestId = retry.client_request_id;
        if (
          requestId &&
          !nextState?.paused &&
          nextState?.activeRequestId === requestId &&
          !state.isStreaming
        ) {
          reconnectToQueuedRun(conversationId, requestId);
        } else if (requestId) {
          toast.success(
            nextState?.paused
              ? "Retry added. Resume the queue when you are ready."
              : nextState?.activeRequestId
                ? "Retry added to the queue. It will start when the active turn clears."
                : "Retry added to the queue. It will connect when a worker starts it.",
          );
        }
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "Unable to retry this prompt.");
      } finally {
        setQueueAction(null);
      }
    },
    [
      loadQueueState,
      loadQueuedTurns,
      getReadyConversationId,
      queueAction,
      reconnectToQueuedRun,
      state.isStreaming,
    ],
  );

  const resumeQueue = useCallback(async () => {
    const conversationId = getReadyConversationId();
    if (!conversationId || queueAction) return;
    setQueueAction("resume");
    try {
      const response = (await fetchWithAuth(`/deepspace/chats/${conversationId}/queue/resume`, {
        method: "POST",
      })) as Response;
      if (!response.ok) throw new Error("Unable to resume the queue.");
      const payload = (await response.json().catch(() => null)) as {
        paused?: boolean;
        active_request_id?: string | null;
        paused_at?: string | null;
      } | null;
      if (activeConversationIdRef.current === conversationId) {
        setQueueState({
          paused: Boolean(payload?.paused),
          failedRequestId: null,
          activeRequestId: payload?.active_request_id ?? null,
          pausedAt: payload?.paused_at ?? null,
        });
      }
      await loadQueueState(conversationId);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to resume the queue.");
    } finally {
      setQueueAction(null);
    }
  }, [getReadyConversationId, loadQueueState, queueAction]);

  const steerQueuedTurn = useCallback(
    async (clientRequestId: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId || queueAction) return;
      const activeRequestId = activeRequestIdRef.current;
      setQueueAction(clientRequestId);
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/queue/${encodeURIComponent(clientRequestId)}/steer`,
          { method: "POST" },
        )) as Response;
        if (!response.ok) {
          throw new Error(await apiResponseError(response, "Unable to steer queued message."));
        }
        if (getReadyConversationId() !== conversationId) return;
        const turn = (await response.json()) as QueuedTurn & { client_request_id?: string };
        if (activeConversationIdRef.current === conversationId) {
          setQueuedTurns((current: QueuedTurn[]) =>
            current
              .map((item: QueuedTurn) =>
                item.clientRequestId === clientRequestId
                  ? { ...item, priority: turn.priority, status: turn.status }
                  : item,
              )
              .sort(
                (left: QueuedTurn, right: QueuedTurn) =>
                  Number(left.status === "failed") - Number(right.status === "failed") ||
                  right.priority - left.priority ||
                  left.sequence - right.sequence,
              ),
          );
        }
        const cancellation = activeRequestId
          ? await requestServerCancellation(activeRequestId)
          : null;
        if (cancellation && !cancellation.ok) {
          toast.error(
            "Moved this prompt to the front, but could not stop the current response. It will run when that response finishes.",
          );
        } else {
          cancelStream();
        }
        const [nextState] = await Promise.all([
          loadQueueState(conversationId),
          loadQueuedTurns(conversationId),
        ]);
        // Only a turn a worker has claimed is attached to. The steered turn
        // is still queued at this point, and connecting to it would show a
        // stream that never produces an answer. The claim is picked up by
        // the queue-state effect above.
        const nextActiveId = nextState?.activeRequestId;
        if (nextActiveId) {
          queueReconnectRef.current = null;
          reconnectToQueuedRun(conversationId, nextActiveId);
        }
      } catch (error) {
        if (getReadyConversationId() === conversationId) {
          await Promise.all([loadQueueState(conversationId), loadQueuedTurns(conversationId)]);
        }
        toast.error(error instanceof Error ? error.message : "Unable to steer the queued message.");
      } finally {
        setQueueAction(null);
      }
    },
    [
      cancelStream,
      loadQueueState,
      loadQueuedTurns,
      getReadyConversationId,
      queueAction,
      reconnectToQueuedRun,
      requestServerCancellation,
    ],
  );

  return {
    enqueueTurn,
    startQueuedTurnEdit,
    cancelQueuedTurnEdit,
    saveQueuedTurnEdit,
    cancelQueuedTurn,
    retryFailedTurn,
    resumeQueue,
    steerQueuedTurn,
  };
}
