"use client";
import { useChatQueueActions } from "./useChatQueueActions";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from "react";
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
import { findPendingUserQuestion } from "../../_lib/deepspace-thread";
import {} from "../../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../../_lib/api/queue-api";
import type { ReasoningEffort } from "../../_lib/streaming/reasoning-options";
import type {
  DeepSpaceHistoryMessage,
  DeepSpaceStreamEvent,
} from "../../_lib/streaming/deepspace-stream";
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
import {} from "./chat-client-shared";
import type { useChatClientSetup } from "./useChatClientSetup";

export function useChatClientActions(setup: ReturnType<typeof useChatClientSetup>) {
  const {
    activeConversationId,
    activeConversationIdRef,
    activeConversationSelectionRef,
    activeRequestId,
    activeRequestIdRef,
    clearStopReconciliationTimer,
    completionPulseTimeoutRef,
    consumeNoteEvents,
    conversationSelectionVersionRef,
    creatingNewChat,
    currentConversationIdRef,
    dispatch,
    draftAgentModeRef,
    draftPlanModeRef,
    editingQueuedTurn,
    editingQueuedTurnRef,
    enqueueInFlightRef,
    getReadyConversationId,
    handleConversationUnavailable,
    historyRequestVersionRef,
    loadConversationRef,
    loadQueueState,
    loadQueuedTurns,
    markLiveNoteDraftsFailed,
    modelSwitchRef,
    pendingHistorySyncRef,
    query,
    queueAction,
    queueEditDraftRef,
    queueEditSaveInProgressRef,
    queueReconnectRef,
    queueRequestVersionRef,
    queueState,
    queuedTurns,
    refreshQueueForStartedConversation,
    requestReasoningEffort,
    resetAutoFollow,
    resumedRunRef,
    scrollMetricsRafRef,
    selectedConversationIdRef,
    setActiveRequestId,
    setCompletionPulse,
    setEditingQueuedTurn,
    setHistoryLoadErrorId,
    setIsStopping,
    setModelSelectionMode,
    setQuery,
    setQueueAction,
    setQueueState,
    setQueuedTurns,
    state,
    streamConversationIdRef,
    streamDetachRef,
    submissionInFlightRef,
    thinkingEnabled,
    unavailableConversationIdsRef,
    user,
  } = setup;
  const selectedConversationId = activeConversationId ?? state.currentConversationId;
  const acceptCurrentStreamEvents = useCallback((events: DeepSpaceStreamEvent[] = []) => {
    const startEvent = events.findLast(
      (event) => event.event === "start" && typeof event.data.conversation_id === "string",
    );
    if (startEvent && typeof startEvent.data.conversation_id === "string") {
      const startedConversationId = startEvent.data.conversation_id;
      const existingStreamConversationId = streamConversationIdRef.current;
      if (existingStreamConversationId && existingStreamConversationId !== startedConversationId) {
        streamDetachRef.current();
        streamConversationIdRef.current = null;
        return false;
      }
      // A new chat has no ID until its first start event. Adopt that ID only
      // when no conversation was selected, so later events are scoped too.
      if (!existingStreamConversationId && !selectedConversationIdRef.current) {
        selectedConversationIdRef.current = startedConversationId;
        currentConversationIdRef.current = startedConversationId;
        activeConversationIdRef.current = startedConversationId;
      }
      streamConversationIdRef.current = startedConversationId;
    }
    const streamConversationId = streamConversationIdRef.current;
    const selectedConversationId = selectedConversationIdRef.current;
    const isCurrentConversation =
      !streamConversationId || streamConversationId === selectedConversationId;
    if (!isCurrentConversation) {
      // Closing the stale browser reader prevents it from lingering while a
      // different chat is open. The durable worker continues on the server.
      streamDetachRef.current();
      streamConversationIdRef.current = null;
    }
    return isCurrentConversation;
  }, []);

  const stream = useDeepSpaceStream(
    useMemo(
      () => ({
        onEvent: (event) => {
          if (!acceptCurrentStreamEvents([event])) return;
          if (event.event === "done" || event.event === "error") {
            clearStopReconciliationTimer();
          }
          consumeNoteEvents([event]);
          dispatch({ type: "stream_event", event });
          if (event.event === "start" && typeof event.data.conversation_id === "string") {
            refreshQueueForStartedConversation(event.data.conversation_id);
          }
        },
        onEvents: (events) => {
          if (!acceptCurrentStreamEvents(events)) return;
          if (events.some((event) => event.event === "done" || event.event === "error")) {
            clearStopReconciliationTimer();
          }
          consumeNoteEvents(events);
          dispatch({ type: "stream_events", events });
          for (const event of events) {
            if (event.event === "start" && typeof event.data.conversation_id === "string") {
              refreshQueueForStartedConversation(event.data.conversation_id);
            }
          }
        },
        onTransportError: (error) => {
          if (!acceptCurrentStreamEvents()) return;
          clearStopReconciliationTimer();
          setIsStopping(false);
          markLiveNoteDraftsFailed();
          // A detached worker can persist a terminal provider error just
          // before the browser-side SSE reader closes. Treat a no-terminal
          // transport close as an interrupted live connection first, then
          // rehydrate the durable record below. Reporting it immediately as
          // STREAM_INCOMPLETE produced a second, misleading system-fault card
          // beside the real provider error.
          if (error.code === "STREAM_INCOMPLETE") {
            pendingHistorySyncRef.current = true;
            dispatch({ type: "stream_interrupted" });
            return;
          }
          dispatch({ type: "stream_failed", error });
        },
        onUserCancel: () => {
          clearStopReconciliationTimer();
          setIsStopping(false);
          const streamConversationId = streamConversationIdRef.current;
          if (streamConversationId && streamConversationId !== selectedConversationIdRef.current) {
            return;
          }
          streamConversationIdRef.current = null;
          markLiveNoteDraftsFailed();
          dispatch({ type: "stream_interrupted" });
        },
        onFinally: () => {
          if (!acceptCurrentStreamEvents()) return;
          clearStopReconciliationTimer();
          setIsStopping(false);
          const streamConversationId = streamConversationIdRef.current;
          setCompletionPulse(true);
          if (completionPulseTimeoutRef.current !== null) {
            window.clearTimeout(completionPulseTimeoutRef.current);
          }
          completionPulseTimeoutRef.current = window.setTimeout(() => {
            completionPulseTimeoutRef.current = null;
            setCompletionPulse(false);
          }, 950);
          dispatch({ type: "stream_finished" });
          const conversationId = streamConversationId ?? getReadyConversationId();
          if (conversationId) {
            void loadQueuedTurns(conversationId);
            void loadQueueState(conversationId);
            // The durable history is the authority once the stream ends. A
            // stream that closed without an answer may still have saved one
            // server-side, so the history is reloaded rather than leaving a
            // blank answer behind.
            pendingHistorySyncRef.current = true;
            queueMicrotask(() => void loadConversationRef.current(conversationId));
          }
          const desktopNotifications = window.electron?.notifications;
          if (desktopNotifications) {
            void (async () => {
              const focused =
                !document.hidden &&
                (await desktopNotifications.isWindowFocused().catch(() => true));
              if (focused) return;
              await desktopNotifications.show({
                title: "DeepSpace run finished",
                body: "Your DeepSpace task has completed.",
                tag: `deepspace-run-${conversationId || "latest"}`,
                route: conversationId
                  ? `/dashboard/deepspace?chatId=${encodeURIComponent(conversationId)}`
                  : "/dashboard/deepspace",
                conversationId: conversationId ?? null,
              });
            })();
          }
          queueReconnectRef.current = null;
          streamConversationIdRef.current = null;
        },
      }),
      [
        acceptCurrentStreamEvents,
        clearStopReconciliationTimer,
        consumeNoteEvents,
        getReadyConversationId,
        loadQueuedTurns,
        markLiveNoteDraftsFailed,
        loadQueueState,
        refreshQueueForStartedConversation,
      ],
    ),
  );
  const { cancel: cancelStream, detach: detachStream, start: startStream } = stream;
  useLayoutEffect(() => {
    streamDetachRef.current = detachStream;
  }, [detachStream]);
  const startScopedStream = useCallback(
    (args: Parameters<typeof startStream>[0]) => {
      // start() detaches the prior browser reader synchronously. Resolve the
      // scope from the request body or message endpoint before reading events.
      const operation = startStream(args);
      const endpointConversationId = args.endpoint?.match(
        /^\/deepspace\/chats\/([^/?]+)\/messages\//,
      )?.[1];
      streamConversationIdRef.current =
        (typeof args.body.conversation_id === "string" && args.body.conversation_id) ||
        (endpointConversationId ? decodeURIComponent(endpointConversationId) : null) ||
        selectedConversationIdRef.current;
      return operation;
    },
    [startStream],
  );
  const streamStartRef = useRef(startScopedStream);
  useEffect(() => {
    streamStartRef.current = startScopedStream;
  }, [startScopedStream]);

  useEffect(() => {
    const selectedConversationId = selectedConversationIdRef.current;
    const streamConversationId = streamConversationIdRef.current;
    if (streamConversationId && streamConversationId !== selectedConversationId) {
      detachStream();
      streamConversationIdRef.current = null;
    }
  }, [activeConversationId, state.currentConversationId, detachStream]);

  useEffect(
    () => () => {
      clearStopReconciliationTimer();
    },
    [clearStopReconciliationTimer],
  );

  const requestServerCancellation = useCallback(
    (requestIdOverride?: string | null) => {
      const selectedConversationId = selectedConversationIdRef.current;
      const conversationId = getReadyConversationId();
      const requestId =
        requestIdOverride === undefined ? activeRequestIdRef.current : requestIdOverride;
      if (selectedConversationId && !conversationId) return Promise.resolve(null);
      if (conversationId) {
        return fetchWithSingle503Retry(`/deepspace/chats/${conversationId}/cancel`, {
          method: "POST",
          body: JSON.stringify({ client_request_id: requestId }),
        });
      }
      if (requestId) {
        return fetchWithSingle503Retry(
          `/deepspace/chats/queued/${encodeURIComponent(requestId)}/cancel`,
          { method: "POST" },
        );
      }
      return Promise.resolve(null);
    },
    [getReadyConversationId],
  );

  const reconnectToQueuedRun = useCallback(
    (conversationId: string, clientRequestId: string | null | undefined) => {
      const currentReadyId = getReadyConversationId() ?? activeConversationIdRef.current;
      if (!clientRequestId || (currentReadyId && currentReadyId !== conversationId)) return;
      if (
        queueReconnectRef.current?.conversationId === conversationId &&
        queueReconnectRef.current.requestId === clientRequestId
      ) {
        return;
      }
      // Queue-control endpoints dispatch work outside the original browser
      // SSE request. Attach immediately to the durable event stream so retry,
      // resume, and steer are live actions rather than requiring a reload.
      queueReconnectRef.current = { conversationId, requestId: clientRequestId };
      activeRequestIdRef.current = clientRequestId;
      setActiveRequestId(clientRequestId);
      resumedRunRef.current = { conversationId, requestId: clientRequestId };
      pendingHistorySyncRef.current = true;
      void startScopedStream({
        endpoint: "/deepspace/chats/stream",
        body: {
          // Reconnect never enqueues or displays this placeholder; the API
          // only needs a non-empty message to validate the stream request.
          message: "Reconnecting to queued DeepSpace response.",
          conversation_id: conversationId,
          client_request_id: clientRequestId,
          reconnect: true,
          thinking_enabled: thinkingEnabled,
          reasoning_effort: requestReasoningEffort,
        },
      });
      // A queue worker may create its durable assistant record just after the
      // endpoint returns. Rehydrate twice to bridge that short race safely.
      window.setTimeout(() => void loadConversationRef.current(conversationId), 150);
      window.setTimeout(() => void loadConversationRef.current(conversationId), 750);
    },
    [requestReasoningEffort, getReadyConversationId, startScopedStream, thinkingEnabled],
  );

  const {
    enqueueTurn,
    startQueuedTurnEdit,
    cancelQueuedTurnEdit,
    saveQueuedTurnEdit,
    cancelQueuedTurn,
    retryFailedTurn,
    resumeQueue,
    steerQueuedTurn,
  } = useChatQueueActions({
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
  });
  const resolveMCPApproval = useCallback(
    async (approvalId: string, decision: "approved" | "denied") => {
      const conversationId = getReadyConversationId();
      if (!conversationId || !approvalId) return;
      const endpoint = `/deepspace/chats/${conversationId}/approvals/${encodeURIComponent(approvalId)}`;
      const requestInit = {
        method: "POST",
        body: JSON.stringify({ decision }),
      };
      let response = (await fetchWithAuth(endpoint, requestInit)) as Response;
      // Durable approval checkpoints may trail the live SSE frame briefly while
      // the turn settles; retry transient 404s before surfacing an error.
      for (const delayMs of [600, 1200, 2000]) {
        if (response.status !== 404 || getReadyConversationId() !== conversationId) {
          break;
        }
        await new Promise((resolve) => window.setTimeout(resolve, delayMs));
        response = (await fetchWithAuth(endpoint, requestInit)) as Response;
      }
      if (!response.ok) {
        if (response.status === 404) {
          dispatch({ type: "clear_stale_approval", approvalId });
          toast("That approval request already expired or finished.");
          return;
        }
        let errorMessage = "Unable to resolve approval request.";
        try {
          const payload = (await response.json()) as { detail?: string; message?: string };
          errorMessage = payload.message || payload.detail || errorMessage;
        } catch {
          // Ignore malformed error body and fall back to concise copy.
        }
        toast.error(errorMessage);
        return;
      }
      if (getReadyConversationId() !== conversationId) return;
      pendingHistorySyncRef.current = true;
      await startScopedStream({
        endpoint: "/deepspace/chats/stream",
        body: {
          conversation_id: conversationId,
          resume_approval_id: approvalId,
          thinking_enabled: thinkingEnabled,
          reasoning_effort: requestReasoningEffort,
        },
      });
    },
    [getReadyConversationId, startScopedStream, thinkingEnabled, requestReasoningEffort],
  );

  const reviewPlan = useCallback(
    async (
      planId: string,
      decision: "approved" | "revision_requested" | "rejected",
      feedback?: string,
    ) => {
      const conversationId = getReadyConversationId();
      if (!conversationId || !planId) return;
      const response = (await fetchWithAuth(`/deepspace/chats/${conversationId}/plan/review`, {
        method: "POST",
        body: JSON.stringify(
          feedback && feedback.trim() ? { decision, feedback: feedback.trim() } : { decision },
        ),
      })) as Response;
      if (!response.ok) {
        toast.error("Unable to record the plan decision.");
        return;
      }
      if (getReadyConversationId() !== conversationId) return;
      pendingHistorySyncRef.current = true;
      if (decision === "approved") {
        // Approving the plan starts the work, so the conversation continues
        // with a fresh turn that carries the approved plan.
        await startScopedStream({
          endpoint: "/deepspace/chats/stream",
          body: {
            conversation_id: conversationId,
            message: "The plan is approved. Carry it out now.",
            thinking_enabled: thinkingEnabled,
            reasoning_effort: requestReasoningEffort,
          },
        });
        return;
      }
      // Feedback and rejection are ordinary user messages, so the agent
      // reads them and revises.
      await startScopedStream({
        endpoint: "/deepspace/chats/stream",
        body: {
          conversation_id: conversationId,
          message: feedback && feedback.trim() ? feedback.trim() : "Please revise the plan.",
          thinking_enabled: thinkingEnabled,
          reasoning_effort: requestReasoningEffort,
        },
      });
    },
    [getReadyConversationId, startScopedStream, thinkingEnabled, requestReasoningEffort],
  );

  const approvePlan = useCallback(
    async (planId: string) => {
      await reviewPlan(planId, "approved");
    },
    [reviewPlan],
  );

  const requestPlanChanges = useCallback(
    async (planId: string, feedback: string) => {
      await reviewPlan(planId, "revision_requested", feedback);
    },
    [reviewPlan],
  );

  const loadConversation = useCallback(
    async (conversationId: string) => {
      if (unavailableConversationIdsRef.current.has(conversationId)) return;
      // History is requested from several effects (mount, queue refresh, and
      // post-stream reconciliation). Only the newest request may replace the
      // thread; an older response can otherwise erase a newer local timeline
      // after a quick navigation or reload.
      const requestVersion = ++historyRequestVersionRef.current;
      const isCurrentRequest = () =>
        requestVersion === historyRequestVersionRef.current &&
        selectedConversationIdRef.current === conversationId &&
        !unavailableConversationIdsRef.current.has(conversationId);
      if (isCurrentRequest()) {
        queueMicrotask(() => {
          if (isCurrentRequest()) setHistoryLoadErrorId(null);
        });
      }
      // A page transition can race the API request. Retry short transient
      // failures and keep the current thread visible instead of replacing it
      // with an empty reducer state.
      for (let attempt = 0; attempt < 3; attempt += 1) {
        if (!isCurrentRequest()) return;
        try {
          const response = (await fetchWithAuth(
            `/deepspace/chats/${conversationId}/messages`,
          )) as Response;
          if (response.ok) {
            const payload = (await response.json()) as { messages: DeepSpaceHistoryMessage[] };
            if (!isCurrentRequest()) return;
            // The queue/history requests below can resolve before React has
            // committed the reducer update. Keep the conversation refs
            // authoritative synchronously so those responses are not
            // discarded during the initial load.
            selectedConversationIdRef.current = conversationId;
            currentConversationIdRef.current = conversationId;
            activeConversationIdRef.current = conversationId;
            dispatch({ type: "load_history", conversationId, messages: payload.messages });
            setHistoryLoadErrorId(null);
            void loadQueuedTurns(conversationId);
            const queueStatePromise = loadQueueState(conversationId);
            // Reattach to a still-running worker after navigation or refresh.
            // The reconnect flag is read-only: it never starts a second run.
            const messages = payload.messages;
            const activeAssistant = [...messages]
              .map((message, index) => ({ message, index }))
              .reverse()
              .find(
                ({ message }) =>
                  message.role === "assistant" &&
                  message.metadata_json?.status === "streaming" &&
                  message.metadata_json?.runtime_active !== false &&
                  typeof message.metadata_json?.client_request_id === "string",
              );
            if (activeAssistant) {
              const requestId = String(
                activeAssistant.message.metadata_json?.client_request_id ?? "",
              );
              const source = [...messages.slice(0, activeAssistant.index)]
                .reverse()
                .find((message) => message.role === "user");
              const alreadyAttached =
                resumedRunRef.current?.conversationId === conversationId &&
                resumedRunRef.current?.requestId === requestId;
              activeRequestIdRef.current = requestId || null;
              setActiveRequestId(requestId || null);
              if (requestId && source && !alreadyAttached) {
                // A user can switch to another chat and return while this
                // worker is still active. Scope the reconnect cache to both
                // conversation and request; a request id alone prevented the
                // second visit from restoring its live stream.
                resumedRunRef.current = { conversationId, requestId };
                activeRequestIdRef.current = requestId;
                void streamStartRef.current({
                  endpoint: "/deepspace/chats/stream",
                  body: {
                    message: source.content,
                    conversation_id: conversationId,
                    client_request_id: requestId,
                    reconnect: true,
                    thinking_enabled: thinkingEnabled,
                    reasoning_effort: requestReasoningEffort,
                  },
                });
              }
            } else {
              // A worker can claim a queued turn just before it has created
              // the assistant message in history. Preserve the authoritative
              // queue-state ID during that small startup window so steering
              // and the reconnect effect still target the correct run.
              const queueSnapshot = await queueStatePromise;
              if (!isCurrentRequest()) return;
              const requestId = queueSnapshot?.activeRequestId ?? null;
              activeRequestIdRef.current = requestId;
              setActiveRequestId(requestId);
            }
            return;
          }
          if (response.status === 404) {
            if (!isCurrentRequest()) return;
            handleConversationUnavailable(conversationId);
            return;
          }
        } catch (error) {
          if (attempt === 2) {
            console.error("Failed to load DeepSpace conversation history", error);
          }
        }
        await new Promise((resolve) => window.setTimeout(resolve, 250 * (attempt + 1)));
      }
      if (isCurrentRequest()) setHistoryLoadErrorId(conversationId);
    },
    [
      requestReasoningEffort,
      handleConversationUnavailable,
      loadQueueState,
      loadQueuedTurns,
      thinkingEnabled,
    ],
  );

  useEffect(() => {
    loadConversationRef.current = loadConversation;
  }, [loadConversation]);

  useEffect(() => {
    const selectionVersion = conversationSelectionVersionRef.current;
    if (queueEditDraftRef.current !== null) {
      editingQueuedTurnRef.current = null;
      setEditingQueuedTurn(null);
      setQuery(queueEditDraftRef.current);
      queueEditDraftRef.current = null;
    }
    saveMCPActiveContext({ conversation_id: activeConversationId });
    if (activeConversationId) {
      if (unavailableConversationIdsRef.current.has(activeConversationId)) {
        return;
      }
      if (currentConversationIdRef.current !== activeConversationId) {
        activeRequestIdRef.current = null;
        queueReconnectRef.current = null;
        resumedRunRef.current = null;
        queueMicrotask(() => {
          if (conversationSelectionVersionRef.current !== selectionVersion) return;
          if (selectedConversationIdRef.current !== activeConversationId) return;
          setActiveRequestId(null);
          setQueueAction(null);
          setQueuedTurns([]);
          setQueueState({
            paused: false,
            failedRequestId: null,
            activeRequestId: null,
            pausedAt: null,
          });
        });
      }
      queueMicrotask(() => void loadConversation(activeConversationId));
    } else {
      historyRequestVersionRef.current += 1;
      queueRequestVersionRef.current += 1;
      setHistoryLoadErrorId(null);
      activeRequestIdRef.current = null;
      setActiveRequestId(null);
      queueMicrotask(() => {
        if (conversationSelectionVersionRef.current !== selectionVersion) return;
        if (activeConversationSelectionRef.current !== activeConversationId) return;
        dispatch({ type: "reset_thread" });
        setQueuedTurns([]);
        setQueueState({
          paused: false,
          failedRequestId: null,
          activeRequestId: null,
          pausedAt: null,
        });
      });
    }
  }, [activeConversationId, loadConversation, loadQueueState, loadQueuedTurns]);

  useEffect(() => {
    if (
      !state.isStreaming &&
      state.streamError?.code !== "STREAM_HTTP_ERROR" &&
      activeConversationId &&
      queuedTurns.some((turn) => turn.status === "running")
    ) {
      queueMicrotask(() => void loadConversation(activeConversationId));
    }
  }, [
    activeConversationId,
    loadConversation,
    queuedTurns,
    state.isStreaming,
    state.streamError?.code,
  ]);

  // The conversation's own model choice is read when the conversation is
  // loaded, so the switch shows what the conversation actually runs with.
  useEffect(() => {
    const conversationId = state.currentConversationId;
    if (!conversationId) return;
    let cancelled = false;
    void (async () => {
      try {
        const selection = await readConversationModel(conversationId);
        if (!cancelled) setModelSelectionMode(selection.mode);
      } catch {
        // A conversation without a readable choice runs on the deployment's
        // default, and the switch keeps showing that.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [state.currentConversationId]);

  useEffect(
    () => () => {
      if (scrollMetricsRafRef.current !== null) {
        window.cancelAnimationFrame(scrollMetricsRafRef.current);
      }
    },
    [],
  );

  useEffect(() => {
    if (!state.isStreaming && pendingHistorySyncRef.current && state.currentConversationId) {
      pendingHistorySyncRef.current = false;
      const transportInterrupted =
        state.streamError?.code === "STREAM_INCOMPLETE" ||
        state.streamError?.code === "STREAM_TRANSPORT_ERROR";
      if (state.streamError && !transportInterrupted) {
        return;
      }
      // A broken browser connection is not a cancelled run. Reload the
      // durable history so loadConversation can reattach to its worker.
      const conversationId = state.currentConversationId;
      queueMicrotask(() => void loadConversation(conversationId));
    }
  }, [loadConversation, state.currentConversationId, state.isStreaming, state.streamError]);

  const submitQuery = useCallback(
    async (
      nextQuery?: string,
      resumeUserQuestion?: { messageId: string; questionId: string },
      attachmentFileIds: string[] = [],
    ) => {
      const conversationId = selectedConversationIdRef.current;
      if (conversationId && currentConversationIdRef.current !== conversationId) return;
      const effectiveQuery = (nextQuery ?? query).trim();
      if ((!effectiveQuery && !attachmentFileIds.length) || creatingNewChat) return;

      // A composer message is always a new turn.  In particular, it must
      // never be guessed to be the answer to an older ask_user card: that
      // would turn a fresh request such as "hello" into stale task input.
      // Only an explicit action from that card supplies a question id.
      const answeringUserQuestion = Boolean(resumeUserQuestion);
      // Pausing controls dispatch, not composition. New messages remain
      // available in the composer and are stored as pending queue work until
      // the user resumes the queue. Check this before submissionInFlightRef so
      // queueing works while an active stream is awaiting startScopedStream.
      if ((queueState.paused || state.isStreaming) && !answeringUserQuestion) {
        if (enqueueInFlightRef.current) return;
        enqueueInFlightRef.current = true;
        try {
          await enqueueTurn(effectiveQuery, false, attachmentFileIds);
        } finally {
          enqueueInFlightRef.current = false;
        }
        return;
      }

      if (submissionInFlightRef.current) return;
      submissionInFlightRef.current = true;
      try {
        await modelSwitchRef.current;
        if (getReadyConversationId() !== conversationId) return;

        const requestId = crypto.randomUUID();
        if (completionPulseTimeoutRef.current !== null) {
          window.clearTimeout(completionPulseTimeoutRef.current);
          completionPulseTimeoutRef.current = null;
        }
        setCompletionPulse(false);
        setQuery("");
        resetAutoFollow();
        if (resumeUserQuestion) {
          dispatch({
            type: "resume_user_question",
            messageId: resumeUserQuestion.messageId,
            query: effectiveQuery,
          });
        } else {
          dispatch({
            type: "submit_query",
            query: effectiveQuery || "Attached Library file(s)",
            clientRequestId: requestId,
          });
        }
        pendingHistorySyncRef.current = true;
        activeRequestIdRef.current = requestId;
        setActiveRequestId(requestId);
        if (conversationId) {
          resumedRunRef.current = { conversationId, requestId };
        }

        await startScopedStream({
          endpoint: "/deepspace/chats/stream",
          body: {
            message: effectiveQuery,
            conversation_id: conversationId,
            client_request_id: requestId,
            thinking_enabled: thinkingEnabled,
            reasoning_effort: requestReasoningEffort,
            attachment_file_ids: attachmentFileIds,
            ...(conversationId == null && draftAgentModeRef.current
              ? { preset: draftAgentModeRef.current }
              : {}),
            ...(conversationId == null && draftPlanModeRef.current ? { plan_mode: true } : {}),
            ...(resumeUserQuestion
              ? { resume_user_question_id: resumeUserQuestion.questionId }
              : {}),
          },
        });
      } finally {
        submissionInFlightRef.current = false;
      }
    },
    [
      query,
      state.isStreaming,
      creatingNewChat,
      enqueueTurn,
      startScopedStream,
      getReadyConversationId,
      thinkingEnabled,
      requestReasoningEffort,
      queueState.paused,
      resetAutoFollow,
    ],
  );

  const submitUserQuestionAnswer = useCallback(
    async (answer: string) => {
      const pending = findPendingUserQuestion(state.messages);
      // The card may have become stale after a live update. Do not submit the
      // answer as an unrelated new request in that case.
      if (!pending) return;
      await submitQuery(answer, pending);
    },
    [state.messages, submitQuery],
  );

  const connectMCPFromQuestion = useCallback(
    async (questionId: string, option: MCPConnectionPromptOption) => {
      const pending = findPendingUserQuestion(state.messages);
      if (!pending || pending.questionId !== questionId) {
        throw new Error("This MCP connection request is no longer active.");
      }
      try {
        const response = await connectMarketplaceEntry(option.entry_id, {
          confirmLocalLaunch: true,
        });
        if (response.authorization_url || response.setup_required) {
          throw new Error(
            "This provider needs account authorization outside this local MCP prompt.",
          );
        }
        const deadline = Date.now() + 60_000;
        let server = response.server;
        while (server.status === "connecting" && Date.now() < deadline) {
          await new Promise<void>((resolve) => window.setTimeout(resolve, 800));
          server = await getMCPServer(response.server.id);
        }
        if (server.status !== "connected") {
          throw new Error(
            server.status === "failed"
              ? "The MCP process failed to start or publish its catalog. No tools were enabled."
              : "The MCP process did not finish its readiness check in time.",
          );
        }
        if (server.registry_entry_id !== option.entry_id) {
          throw new Error("The ready MCP connection did not match the selected provider.");
        }
        await submitQuery(
          `Connected ${option.name}; its MCP catalog is ready. Continue the original request using only the available tools and their normal policies.`,
          pending,
        );
      } catch (reason) {
        const message = reason instanceof Error ? reason.message : "MCP connection failed.";
        toast.error(message);
        throw reason;
      }
    },
    [state.messages, submitQuery],
  );

  const cancelMCPQuestion = useCallback(
    async (questionId: string) => {
      const pending = findPendingUserQuestion(state.messages);
      if (!pending || pending.questionId !== questionId) return;
      await submitQuery("Cancel this MCP connection. Continue without MCP tools.", pending);
    },
    [state.messages, submitQuery],
  );

  const stopMCPQuestionTask = useCallback(
    async (questionId: string) => {
      const pending = findPendingUserQuestion(state.messages);
      const conversationId = getReadyConversationId();
      if (!pending || pending.questionId !== questionId || !conversationId) {
        throw new Error("This paused DeepSpace task is no longer active.");
      }
      const response = await requestServerCancellation();
      if (!response) {
        throw new Error("DeepSpace could not identify the paused task to stop.");
      }
      if (!response.ok) {
        throw new Error(await apiResponseError(response, "DeepSpace could not stop this task."));
      }
      queueReconnectRef.current = null;
      cancelStream();
      await Promise.all([
        loadConversation(conversationId),
        loadQueueState(conversationId),
        loadQueuedTurns(conversationId),
      ]);
    },
    [
      cancelStream,
      getReadyConversationId,
      loadConversation,
      loadQueueState,
      loadQueuedTurns,
      requestServerCancellation,
      state.messages,
    ],
  );

  return {
    approvePlan,
    cancelMCPQuestion,
    cancelQueuedTurn,
    cancelQueuedTurnEdit,
    cancelStream,
    connectMCPFromQuestion,
    detachStream,
    enqueueTurn,
    loadConversation,
    requestPlanChanges,
    requestServerCancellation,
    resolveMCPApproval,
    resumeQueue,
    retryFailedTurn,
    saveQueuedTurnEdit,
    startQueuedTurnEdit,
    startScopedStream,
    steerQueuedTurn,
    stopMCPQuestionTask,
    stream,
    submitQuery,
    submitUserQuestionAnswer,
  };
}
