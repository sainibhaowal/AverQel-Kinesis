"use client";
import { STOP_RECONCILIATION_GRACE_MS } from "./chat-client-shared";
import type { DeepSpaceMessage } from "../../_lib/streaming/deepspace-stream";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useState } from "react";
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
import { initialDeepSpaceThreadState, deepSpaceThreadReducer } from "../../_lib/deepspace-thread";
import {} from "../../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../../_lib/api/queue-api";
import type { ReasoningEffort } from "../../_lib/streaming/reasoning-options";
import type { DeepSpaceHistoryMessage } from "../../_lib/streaming/deepspace-stream";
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
import {
  dismissRecoveryState,
  getRecoveryState,
  type ExecutionClaimCheckpoint,
} from "../../_lib/api/recovery-api";

// Deep links name a conversation with this query parameter. The DeepSpace
// page reads the same name when it opens a conversation from a link.

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function useChatThreadActions(deps: Record<string, any>) {
  const {
    activeConversationId,
    activeRequestIdRef,
    cancelStream,
    clearStopReconciliationTimer,
    currentConversationIdRef,
    detachStream,
    dispatch,
    editingQueuedTurnRef,
    enqueueTurn,
    getReadyConversationId,
    isStopping,
    loadConversationRef,
    loadQueueState,
    loadQueuedTurns,
    messagesRef,
    onConversationForked,
    onNewNote,
    pendingHistorySyncRef,
    queueEditDraftRef,
    queueReconnectRef,
    requestReasoningEffort,
    requestServerCancellation,
    selectedConversationIdRef,
    setActiveRequestId,
    setCreatingNewChat,
    setEditingQueuedTurn,
    setIsStopping,
    setQuery,
    startScopedStream,
    state,
    stopReconciliationTimerRef,
    stopRequestInFlightRef,
    stream,
    streamConversationIdRef,
    thinkingEnabled,
    user,
    versionActivationQueuesRef,
    versionActivationSequenceRef,
  } = deps;
  const startNewChat = useCallback(async () => {
    queueReconnectRef.current = null;
    detachStream();
    streamConversationIdRef.current = null;
    activeRequestIdRef.current = null;
    setActiveRequestId(null);
    editingQueuedTurnRef.current = null;
    setEditingQueuedTurn(null);
    queueEditDraftRef.current = null;
    setQuery("");
    pendingHistorySyncRef.current = false;
    dispatch({ type: "reset_thread" });
    if (!onNewNote) return;
    setCreatingNewChat(true);
    try {
      await onNewNote();
    } finally {
      setCreatingNewChat(false);
    }
  }, [detachStream, onNewNote]);

  const stopStreaming = useCallback(() => {
    if (stopRequestInFlightRef.current || isStopping) return;
    stopRequestInFlightRef.current = true;
    setIsStopping(true);
    void (async () => {
      try {
        const response = await requestServerCancellation();
        if (!response) {
          throw new Error("DeepSpace could not identify the active run to stop.");
        }
        if (!response.ok) {
          throw new Error(await apiResponseError(response, "DeepSpace could not stop this run."));
        }
        // Keep the reader briefly so a normal worker can publish its durable
        // terminal event. If the worker or SSE connection has failed after
        // acknowledging Stop, finish the local activity and reconcile history
        // instead of leaving the browser in a permanent "Working" state.
        clearStopReconciliationTimer();
        stopReconciliationTimerRef.current = window.setTimeout(() => {
          stopReconciliationTimerRef.current = null;
          pendingHistorySyncRef.current = true;
          cancelStream();
        }, STOP_RECONCILIATION_GRACE_MS);
      } catch (error) {
        setIsStopping(false);
        toast.error(
          error instanceof Error
            ? error.message
            : "DeepSpace could not confirm that this run stopped.",
        );
      } finally {
        stopRequestInFlightRef.current = false;
      }
    })();
  }, [cancelStream, clearStopReconciliationTimer, isStopping, requestServerCancellation]);

  const handleRegenerate = useCallback(
    async (messageId: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) return;

      const requestId = crypto.randomUUID();
      const queued = await enqueueTurn("", false, [], messageId, requestId);
      if (!queued || getReadyConversationId() !== conversationId) return;
      await Promise.all([loadQueueState(conversationId), loadQueuedTurns(conversationId)]);
    },
    [getReadyConversationId, enqueueTurn, loadQueueState, loadQueuedTurns],
  );

  const handleSaveEdit = useCallback(
    async (messageId: string, content: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) {
        toast.error("This conversation is not ready yet.");
        return;
      }
      if (state.isStreaming) {
        toast.error("Stop the current response before editing and resubmitting.");
        return;
      }
      const trimmed = content.trim();
      if (!trimmed) {
        toast.error("Message cannot be empty.");
        return;
      }

      dispatch({ type: "cancel_edit", messageId });
      // Keep the edited prompt in its original timeline position immediately.
      // The API still validates that this is the latest editable user turn;
      // using the clicked id prevents an edit from silently jumping to a
      // different turn when history contains multiple message versions.
      dispatch({
        type: "update_message",
        messageId,
        data: {
          content: trimmed,
          rawContent: trimmed,
          draftContent: null,
          isEditing: false,
        },
      });
      const currentMessages = messagesRef.current;
      const userIdx = currentMessages.findIndex((item: DeepSpaceMessage) => item.id === messageId);
      const pairedAssistant =
        userIdx >= 0
          ? currentMessages
              .slice(userIdx + 1)
              .find((item: DeepSpaceMessage) => item.role === "assistant")
          : undefined;
      if (pairedAssistant) {
        dispatch({
          type: "update_message",
          messageId: pairedAssistant.id,
          data: {
            status: "streaming",
            content: "",
            rawContent: "",
            thinkingContent: "",
            timeline: [],
          },
        });
      }
      pendingHistorySyncRef.current = true;

      try {
        await startScopedStream({
          endpoint: `/deepspace/chats/${conversationId}/messages/${messageId}/edit-and-regenerate/stream`,
          body: {
            client_request_id: crypto.randomUUID(),
            content: trimmed,
            thinking_enabled: thinkingEnabled,
            reasoning_effort: requestReasoningEffort,
          },
        });
      } catch (error) {
        toast.error(
          error instanceof Error ? error.message : "Could not save and regenerate this message.",
        );
      }
    },
    [
      getReadyConversationId,
      state.isStreaming,
      startScopedStream,
      thinkingEnabled,
      requestReasoningEffort,
    ],
  );

  const handleActivateVersion = useCallback(async (messageId: string, versionId: string) => {
    const conversationId = selectedConversationIdRef.current;
    if (!conversationId || currentConversationIdRef.current !== conversationId) {
      return;
    }
    const message = messagesRef.current.find((item: DeepSpaceMessage) => item.id === messageId);
    const version = message?.versions?.find((item: { id: string }) => item.id === versionId);
    if (!message || message.status === "streaming" || !version) return;
    if (message.activeVersionId === versionId) return;

    // Render from the immutable version already in history immediately. Keep
    // the ref in sync before the next click can arrive so rapid arrow presses
    // resolve from the latest optimistic selection rather than stale React
    // state. The serialized PATCHes below persist each press in its order.
    const optimisticState = deepSpaceThreadReducer(
      { ...initialDeepSpaceThreadState, messages: messagesRef.current },
      { type: "activate_version", messageId, version },
    );
    messagesRef.current = optimisticState.messages;
    dispatch({ type: "activate_version", messageId, version });

    const queueKey = JSON.stringify([conversationId, messageId]);
    const sequence = (versionActivationSequenceRef.current.get(queueKey) ?? 0) + 1;
    versionActivationSequenceRef.current.set(queueKey, sequence);
    const previousOperation = versionActivationQueuesRef.current.get(queueKey);
    const operation = (previousOperation ?? Promise.resolve())
      .catch(() => undefined)
      .then(async () => {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/messages/${messageId}/versions/${versionId}/activate`,
          { method: "PATCH" },
        )) as Response;
        if (!response.ok) throw new Error("Version activation failed");
        const updatedMessage = (await response.json()) as {
          versions?: DeepSpaceHistoryMessage["versions"];
        };
        const savedVersion = updatedMessage.versions?.find(
          (item: { id: string }) => item.id === versionId,
        );
        if (!savedVersion) throw new Error("The selected version was not returned");
        return savedVersion;
      });
    versionActivationQueuesRef.current.set(queueKey, operation);

    try {
      const savedVersion = await operation;
      if (
        versionActivationSequenceRef.current.get(queueKey) === sequence &&
        selectedConversationIdRef.current === conversationId &&
        currentConversationIdRef.current === conversationId
      ) {
        dispatch({ type: "activate_version", messageId, version: savedVersion });
      }
    } catch {
      if (
        versionActivationSequenceRef.current.get(queueKey) === sequence &&
        selectedConversationIdRef.current === conversationId &&
        currentConversationIdRef.current === conversationId
      ) {
        toast.error("Could not save that response version. Restoring the saved version.");
        void loadConversationRef.current(conversationId);
      }
    } finally {
      if (versionActivationQueuesRef.current.get(queueKey) === operation) {
        versionActivationQueuesRef.current.delete(queueKey);
      }
      if (versionActivationSequenceRef.current.get(queueKey) === sequence) {
        versionActivationSequenceRef.current.delete(queueKey);
      }
    }
  }, []);

  const [revertTargetMessageId, setRevertTargetMessageId] = useState<string | null>(null);
  const [handoffModalOpen, setHandoffModalOpen] = useState(false);
  const [reviewComments, setReviewComments] = useState<LineReviewComment[]>([]);

  const handleAddReviewComment = useCallback((comment: Omit<LineReviewComment, "id">) => {
    setReviewComments((prev) => [
      ...prev,
      {
        ...comment,
        id:
          typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
            ? crypto.randomUUID()
            : `${Date.now()}-${prev.length}`,
      },
    ]);
  }, []);
  const [recoveryClaim, setRecoveryClaim] = useState<ExecutionClaimCheckpoint | null>(null);

  useEffect(() => {
    const convId = state.currentConversationId;
    if (!convId || (activeConversationId && convId !== activeConversationId) || state.isStreaming) {
      return;
    }
    let active = true;
    void getRecoveryState(convId)
      .then((res) => {
        if (!active) return;
        setRecoveryClaim(res.resumable ? res.claim : null);
      })
      .catch(() => {
        if (!active) return;
        setRecoveryClaim(null);
      });
    return () => {
      active = false;
    };
  }, [activeConversationId, state.currentConversationId, state.isStreaming]);

  const handleResumeCheckpoint = useCallback(() => {
    const convId = getReadyConversationId() ?? activeConversationId ?? state.currentConversationId;
    if (!convId || state.isStreaming) return;
    setRecoveryClaim(null);
    pendingHistorySyncRef.current = true;
    void startScopedStream({
      endpoint: "/deepspace/chats/stream",
      body: {
        message: "",
        conversation_id: convId,
        resume_from_checkpoint: true,
        thinking_enabled: thinkingEnabled,
        reasoning_effort: requestReasoningEffort,
      },
    });
  }, [
    activeConversationId,
    getReadyConversationId,
    requestReasoningEffort,
    startScopedStream,
    state.currentConversationId,
    state.isStreaming,
    thinkingEnabled,
  ]);

  const handleDismissCheckpoint = useCallback(() => {
    const convId = activeConversationId ?? state.currentConversationId;
    setRecoveryClaim(null);
    if (convId) {
      void dismissRecoveryState(convId);
    }
  }, [activeConversationId, state.currentConversationId]);

  const handleFork = useCallback(
    async (messageId: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) return;
      try {
        const forked = await forkConversation(conversationId, {
          messageId,
          copyFiles: true,
        });
        onConversationForked?.(forked);
        toast.success("Fork created from this response.");
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "The conversation fork failed.");
      }
    },
    [getReadyConversationId, onConversationForked],
  );

  return {
    startNewChat,
    stopStreaming,
    handleRegenerate,
    handleSaveEdit,
    handleActivateVersion,
    handleAddReviewComment,
    handleResumeCheckpoint,
    handleDismissCheckpoint,
    handleFork,
    handoffModalOpen,
    recoveryClaim,
    revertTargetMessageId,
    reviewComments,
    setHandoffModalOpen,
    setRevertTargetMessageId,
    setReviewComments,
  };
}
