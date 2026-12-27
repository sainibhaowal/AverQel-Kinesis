"use client";
import { useChatVisualAndGallery } from "./useChatVisualAndGallery";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { AnimatePresence, motion } from "framer-motion";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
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
import {
  refreshProviderModels,
  getModelReasoningCapabilities,
  listAssignments,
  createAssignment,
  updateAssignment,
} from "@/lib/domain/providers-api";
import type { ProviderConfig, ModelReasoningCapabilities } from "@/lib/domain/providers-api";

import { useDeepSpaceStream } from "../../_hooks/useDeepSpaceStream";
import { useDeepSpaceThreadAutoFollow } from "../../_hooks/useDeepSpaceThreadAutoFollow";
import { initialDeepSpaceThreadState, deepSpaceThreadReducer } from "../../_lib/deepspace-thread";
import {
  isValidReasoningEffort,
  normalizeReasoningEffortForModel,
  shouldRefreshModelMetadata,
} from "../../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../../_lib/api/queue-api";
import type { ReasoningEffort } from "../../_lib/streaming/reasoning-options";
import type { DeepSpaceHistoryVersion } from "../../_lib/streaming/deepspace-stream";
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
import { type OperationalSummary } from "../workspace/DeepSpaceOperationalSummary";
import DeepSpaceGoalBar, { isRealConversationId } from "../workspace/DeepSpaceGoalBar";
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
import {
  SCROLL_TO_LATEST_SHOW_THRESHOLD_PX,
  SCROLL_TO_LATEST_HIDE_THRESHOLD_PX,
  LinkCopyStatus,
  resolveConversationPath,
  readWritePreview,
  DeepSpaceChatClientProps,
  QueuedTurn,
  EditingQueuedTurn,
  QueueState,
  parseOperationalSummary,
} from "./chat-client-shared";

export function useChatClientSetup({
  onInsertLatestAnswer,
  onAgentNotePreview,
  onAgentNoteCommitted,
  onVisualBlockChange,
  onSaveVisualArtifact,
  onSelectNote,
  onNewNote,
  onConversationRenamed,
  onConversationForked,
  onConversationUnavailable,
  activeConversationId: requestedConversationId,
  isMobileStacked,
  isHistoryOpen,
  onSetHistoryOpen,
  isSidePanelOpen,
  onSetSidePanelOpen,
}: DeepSpaceChatClientProps) {
  const streamBridgeRef = useRef<{ cancel: () => void } | null>(null);
  const activeConversationId = isRealConversationId(requestedConversationId)
    ? requestedConversationId
    : null;
  const { user } = useAuth();
  const [state, dispatch] = useReducer(deepSpaceThreadReducer, initialDeepSpaceThreadState);
  const [query, setQuery] = useState("");
  const [queuedTurns, setQueuedTurns] = useState<QueuedTurn[]>([]);
  const [editingQueuedTurn, setEditingQueuedTurn] = useState<EditingQueuedTurn | null>(null);
  const [activeRequestId, setActiveRequestId] = useState<string | null>(null);
  const [isStopping, setIsStopping] = useState(false);
  const [queueAction, setQueueAction] = useState<string | null>(null);
  const [queueState, setQueueState] = useState<QueueState>({
    paused: false,
    failedRequestId: null,
    activeRequestId: null,
    pausedAt: null,
  });
  const [operationalSummary, setOperationalSummary] = useState<OperationalSummary | null>(null);
  const [creatingNewChat, setCreatingNewChat] = useState(false);
  const [historyLoadErrorId, setHistoryLoadErrorId] = useState<string | null>(null);
  const [completionPulse, setCompletionPulse] = useState(false);
  const completionPulseTimeoutRef = useRef<number | null>(null);
  const [localHistoryOpen, setLocalHistoryOpen] = useState(false);
  const historyOpen = isHistoryOpen !== undefined ? isHistoryOpen : localHistoryOpen;
  const setHistoryOpen = onSetHistoryOpen !== undefined ? onSetHistoryOpen : setLocalHistoryOpen;
  const [activeAppOverlay, setActiveAppOverlay] = useState<
    | "jobs"
    | "agent-team"
    | "workflows"
    | "workflow-editor"
    | "trajectory"
    | "deliverables"
    | "health"
    | null
  >(null);
  const [overlayMaximized, setOverlayMaximized] = useState(false);
  // These surfaces must be outside the animated chat panel. A transformed
  // ancestor changes the containing block for `position: fixed`, which can
  // otherwise reduce a window overlay to the chat column's width. The
  // external-store snapshot keeps the server and first client render aligned.
  const overlayPortalReady = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );

  useEffect(() => {
    if (!activeAppOverlay) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setActiveAppOverlay(null);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activeAppOverlay]);

  const [reasoningEffort, setReasoningEffort] = useState<ReasoningEffort | null>(null);
  const [threadScrollMetrics, setThreadScrollMetrics] = useState<{
    scrollTop: number;
    viewportHeight: number;
  } | null>(null);
  const [showScrollToLatest, setShowScrollToLatest] = useState(false);
  const [liveMetricsNow, setLiveMetricsNow] = useState(() => Date.now());
  const pathname = usePathname();
  const conversationPath = resolveConversationPath(pathname);
  const [linkCopyStatus, setLinkCopyStatus] = useState<LinkCopyStatus>("idle");
  const linkCopyTimerRef = useRef<number | null>(null);
  const manualCopyFieldRef = useRef<HTMLTextAreaElement | null>(null);
  const operationalSummaryRequestRef = useRef(0);

  useEffect(() => {
    if (!state.isStreaming) return;
    const interval = window.setInterval(() => setLiveMetricsNow(Date.now()), 250);
    return () => window.clearInterval(interval);
  }, [state.isStreaming]);

  const refreshOperationalSummary = useCallback(async () => {
    const requestId = ++operationalSummaryRequestRef.current;
    try {
      const response = await fetchWithAuth("/deepspace/chats/operational-summary");
      if (!response.ok || requestId !== operationalSummaryRequestRef.current) return;
      const summary = parseOperationalSummary(await response.json());
      if (requestId === operationalSummaryRequestRef.current && summary) {
        setOperationalSummary(summary);
      }
    } catch {
      // Keep the last authoritative snapshot during a transient API failure.
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void refreshOperationalSummary(), 0);
    return () => {
      window.clearTimeout(timer);
      operationalSummaryRequestRef.current += 1;
    };
  }, [refreshOperationalSummary]);

  const realtimeConnectionState = useRealtimeEvents(
    (event) => {
      if (event.type === "deepspace.metric.recorded") {
        void refreshOperationalSummary();
      }
    },
    ["metrics"],
  );

  useEffect(() => {
    if (realtimeConnectionState === "connected") {
      const timer = window.setTimeout(() => void refreshOperationalSummary(), 0);
      return () => window.clearTimeout(timer);
    }
    return undefined;
  }, [realtimeConnectionState, refreshOperationalSummary]);

  const [availableModels, setAvailableModels] = useState<
    Array<{
      providerId: string;
      providerName: string;
      providerType: string;
      supportsModelListing?: boolean;
      modelName: string;
      displayName: string;
      quantization?: string | null;
      contextWindow?: number | null;
      contextWindowSource?: string | null;
      lastSeenAt?: string | null;
      supportedReasoningEfforts?: string[];
      supportsReasoning?: boolean;
      reasoningCapabilitiesKnown?: boolean;
      reasoningToggleOnly?: boolean;
      reasoningAlwaysOn?: boolean;
      canDisableReasoning?: boolean;
      capabilities?: Record<string, unknown>;
    }>
  >([]);
  const [selectedProviderOverride, setSelectedProviderOverride] = useState<string | null>(null);
  const [selectedModelOverride, setSelectedModelOverride] = useState<string | null>(null);
  const [, setSelectedModelReasoningCapabilities] = useState<ModelReasoningCapabilities | null>(
    null,
  );
  const [modelSelectionMode, setModelSelectionMode] = useState<"auto" | "manual">("manual");
  const effectiveModelName = selectedModelOverride ?? state.lastModelName ?? null;
  const selectedModel =
    availableModels.find(
      (model) =>
        model.modelName === effectiveModelName &&
        (!selectedProviderOverride || model.providerId === selectedProviderOverride),
    ) ?? availableModels.find((model) => model.modelName === effectiveModelName);
  const activeReasoningEffort = normalizeReasoningEffortForModel(reasoningEffort, selectedModel);
  const requestReasoningEffort = useMemo(() => {
    const modelName = selectedModelOverride ?? state.lastModelName ?? null;
    const model =
      availableModels.find(
        (candidate) =>
          candidate.modelName === modelName &&
          (!selectedProviderOverride || candidate.providerId === selectedProviderOverride),
      ) ?? availableModels.find((candidate) => candidate.modelName === modelName);
    const effort = normalizeReasoningEffortForModel(reasoningEffort, model);
    // Backend expects "none" instead of "off" for disabled reasoning.
    return (effort === "off" ? "none" : effort) ?? "auto";
  }, [
    reasoningEffort,
    availableModels,
    selectedModelOverride,
    selectedProviderOverride,
    state.lastModelName,
  ]);
  const thinkingEnabled =
    activeReasoningEffort !== null &&
    activeReasoningEffort !== "off" &&
    activeReasoningEffort !== "auto";
  const reasoningModelKey = selectedModel
    ? `${selectedModel.providerId}:${selectedModel.modelName}`
    : null;
  const reasoningModelKeyRef = useRef<string | null>(null);
  useEffect(() => {
    if (reasoningModelKeyRef.current === reasoningModelKey) return;
    reasoningModelKeyRef.current = reasoningModelKey;
    setReasoningEffort(null);
  }, [reasoningModelKey]);
  const modelSwitchRef = useRef<Promise<void> | null>(null);
  const modelSelectionVersionRef = useRef(0);
  const submissionInFlightRef = useRef(false);
  const enqueueInFlightRef = useRef(false);
  const stopRequestInFlightRef = useRef(false);

  const modelFromProvider = useCallback(
    (
      providerId: string,
      model: {
        model_name: string;
        display_name?: string | null;
        context_window?: number | null;
        last_seen_at?: string | null;
        capabilities_json?: Record<string, unknown>;
      },
      providerName = providerId,
      providerType = "unknown",
      supportsModelListing = false,
    ) => {
      const capabilities = model.capabilities_json ?? {};
      const efforts = Array.isArray(capabilities.supported_reasoning_efforts)
        ? capabilities.supported_reasoning_efforts.filter(isValidReasoningEffort)
        : [];
      return {
        providerId,
        providerName,
        providerType,
        supportsModelListing,
        modelName: model.model_name,
        displayName: model.display_name || model.model_name,
        quantization:
          typeof capabilities.quantization === "string" ? capabilities.quantization : null,
        contextWindow: model.context_window,
        lastSeenAt: model.last_seen_at ?? null,
        contextWindowSource:
          typeof capabilities.context_window_source === "string"
            ? capabilities.context_window_source
            : null,
        supportedReasoningEfforts: efforts,
        supportsReasoning: capabilities.supports_reasoning === true || efforts.length > 0,
        canDisableReasoning:
          Array.isArray(capabilities.request_controls_off) &&
          capabilities.request_controls_off.some(
            (control) => typeof control === "string" && control.length > 0,
          ),
        reasoningCapabilitiesKnown:
          typeof capabilities.reasoning_capabilities_known === "boolean"
            ? capabilities.reasoning_capabilities_known
            : capabilities.supports_reasoning === true ||
              efforts.length > 0 ||
              capabilities.supports_thinking_toggle === true,
        reasoningToggleOnly: capabilities.supports_thinking_toggle === true && efforts.length === 0,
        reasoningAlwaysOn:
          capabilities.supports_reasoning === true &&
          capabilities.supports_thinking_toggle !== true &&
          (!Array.isArray(capabilities.request_controls_off) ||
            capabilities.request_controls_off.length === 0),
        // Include full capabilities object for dynamic updates
        capabilities: {
          ...capabilities,
          supported_reasoning_efforts: efforts,
          supports_reasoning: capabilities.supports_reasoning === true || efforts.length > 0,
          supports_thinking_toggle: capabilities.supports_thinking_toggle === true,
          reasoning_capabilities_known: true,
          request_controls_on: capabilities.request_controls_on ?? [],
          request_controls_off: capabilities.request_controls_off ?? [],
          reasoning_effort_values: capabilities.reasoning_effort_values ?? {},
          response_formats: capabilities.response_formats ?? [],
        },
      };
    },
    [],
  );

  const messagesRef = useRef(state.messages);
  const activeConversationIdRef = useRef(activeConversationId);
  const notePreviewCallbackRef = useRef(onAgentNotePreview);
  const noteCommitCallbackRef = useRef(onAgentNoteCommitted);
  const noteArgumentBuffersRef = useRef(new Map<string, string>());
  const streamConversationIdRef = useRef<string | null>(null);
  const streamDetachRef = useRef<() => void>(() => {});
  const versionActivationQueuesRef = useRef(new Map<string, Promise<DeepSpaceHistoryVersion>>());
  const versionActivationSequenceRef = useRef(new Map<string, number>());
  const resumedRunRef = useRef<{ conversationId: string; requestId: string } | null>(null);
  const queueReconnectRef = useRef<{ conversationId: string; requestId: string } | null>(null);
  const activeRequestIdRef = useRef<string | null>(null);
  const historyRequestVersionRef = useRef(0);
  const queueRequestVersionRef = useRef(0);
  const pendingHistorySyncRef = useRef(false);
  const queueEditDraftRef = useRef<string | null>(null);
  const editingQueuedTurnRef = useRef<EditingQueuedTurn | null>(null);
  const queueEditSaveInProgressRef = useRef(false);
  const unavailableConversationIdsRef = useRef(new Set<string>());
  const loadConversationRef = useRef<(conversationId: string) => void>(() => {});
  const _unusedSelectedConvRef = useRef(activeConversationId ?? state.currentConversationId);
  const draftAgentModeRef = useRef<string | null>(null);
  const draftPlanModeRef = useRef(false);
  const currentConversationIdRef = useRef(state.currentConversationId);
  const conversationSelectionVersionRef = useRef(0);
  const activeConversationSelectionRef = useRef(activeConversationId);

  // The selected conversation follows the prop as soon as it changes.
  // Otherwise the guard that decides which conversation may load
  // still names the previous one, and the newly selected
  // conversation is never fetched.
  const selectedConversationIdRef = useRef<string | null>(
    activeConversationId ?? state.currentConversationId,
  );
  useLayoutEffect(() => {
    conversationSelectionVersionRef.current += 1;
    activeConversationSelectionRef.current = activeConversationId;
    selectedConversationIdRef.current = activeConversationId ?? state.currentConversationId;
    currentConversationIdRef.current = state.currentConversationId;
    activeConversationIdRef.current = activeConversationId ?? state.currentConversationId;
  }, [activeConversationId, state.currentConversationId]);
  const getReadyConversationId = useCallback(() => {
    const selectedConversationId = selectedConversationIdRef.current;
    return selectedConversationId && currentConversationIdRef.current === selectedConversationId
      ? selectedConversationId
      : null;
  }, []);

  const handleConversationUnavailable = useCallback(
    (conversationId: string) => {
      if (unavailableConversationIdsRef.current.has(conversationId)) return;
      unavailableConversationIdsRef.current.add(conversationId);
      historyRequestVersionRef.current += 1;
      queueRequestVersionRef.current += 1;

      const isCurrentConversation =
        selectedConversationIdRef.current === conversationId ||
        activeConversationIdRef.current === conversationId;
      if (isCurrentConversation) {
        streamDetachRef.current();
        streamConversationIdRef.current = null;
        activeRequestIdRef.current = null;
        queueReconnectRef.current = null;
        resumedRunRef.current = null;
        pendingHistorySyncRef.current = false;
        setActiveRequestId(null);
        setQueuedTurns([]);
        setQueueState({
          paused: false,
          failedRequestId: null,
          activeRequestId: null,
          pausedAt: null,
        });
        dispatch({ type: "reset_thread" });
        setHistoryLoadErrorId(conversationId);
      }
      onConversationUnavailable?.(conversationId);
    },
    [onConversationUnavailable],
  );

  const loadQueuedTurns = useCallback(
    async (conversationId: string): Promise<QueuedTurn[]> => {
      if (unavailableConversationIdsRef.current.has(conversationId)) return [];
      const requestVersion = ++queueRequestVersionRef.current;
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/queue`,
        )) as Response;
        if (!response.ok) {
          if (response.status === 404) handleConversationUnavailable(conversationId);
          return [];
        }
        const payload = (await response.json()) as Array<{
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
        }>;
        if (
          requestVersion !== queueRequestVersionRef.current ||
          activeConversationIdRef.current !== conversationId
        ) {
          return [];
        }
        const nextTurns: QueuedTurn[] = payload
          .filter(
            (turn) =>
              turn.status === "queued" ||
              turn.status === "awaiting_user" ||
              turn.status === "awaiting_approval" ||
              turn.status === "failed",
          )
          .map((turn) => ({
            clientRequestId: turn.client_request_id,
            regenerateMessageId: turn.regenerate_message_id ?? null,
            prompt: turn.prompt,
            priority: turn.priority,
            sequence: turn.sequence,
            status: turn.status,
          }))
          .sort(
            (left, right) =>
              Number(left.status === "failed") - Number(right.status === "failed") ||
              right.priority - left.priority ||
              left.sequence - right.sequence,
          );
        const edit = editingQueuedTurnRef.current;
        if (
          edit &&
          !queueEditSaveInProgressRef.current &&
          !nextTurns.some(
            (turn) => turn.clientRequestId === edit.clientRequestId && turn.status === "queued",
          )
        ) {
          editingQueuedTurnRef.current = null;
          setEditingQueuedTurn(null);
          queueEditDraftRef.current = null;
          toast.error(
            "This prompt started or left the queue. Your edited text is still in the composer.",
          );
        }
        setQueuedTurns(nextTurns);
        return nextTurns;
      } catch {
        // The active response remains usable if a background queue refresh fails.
        return [];
      }
    },
    [handleConversationUnavailable],
  );

  const loadQueueState = useCallback(
    async (conversationId: string) => {
      if (unavailableConversationIdsRef.current.has(conversationId)) return null;
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/queue/state`,
        )) as Response;
        if (!response.ok) {
          if (response.status === 404) handleConversationUnavailable(conversationId);
          return null;
        }
        if (activeConversationIdRef.current !== conversationId) return null;
        const payload = (await response.json()) as {
          paused?: boolean;
          failed_request_id?: string | null;
          active_request_id?: string | null;
          paused_at?: string | null;
        };
        const nextState = {
          paused: Boolean(payload.paused),
          failedRequestId: payload.failed_request_id ?? null,
          activeRequestId: payload.active_request_id ?? null,
          pausedAt: payload.paused_at ?? null,
        };
        setQueueState(nextState);
        return nextState;
      } catch {
        // Queue state is supplementary; the active chat remains usable if it is unavailable.
        return null;
      }
    },
    [handleConversationUnavailable],
  );

  useRealtimeEvents(
    (event) => {
      const conversationId = event.data?.conversation_id;
      const currentConversationId = activeConversationId ?? state.currentConversationId;
      if (currentConversationId && conversationId === currentConversationId) {
        void loadQueuedTurns(currentConversationId);
        void loadQueueState(currentConversationId);
      }
    },
    ["queues"],
  );

  useRealtimeEvents(
    (event) => {
      const conversationId = event.data?.conversation_id;
      const currentConversationId = activeConversationId ?? state.currentConversationId;
      if (
        currentConversationId &&
        conversationId === currentConversationId &&
        event.type === "conversation.visual_block_updated"
      ) {
        void loadConversationRef.current(currentConversationId);
      }
    },
    ["conversations"],
  );

  useLayoutEffect(() => {
    messagesRef.current = state.messages;
  }, [state.messages]);

  const { handleVisualBlockChange, handleImportGalleryAsset, handleRetainGalleryAsset } =
    useChatVisualAndGallery({
      onVisualBlockChange,
      onAgentNotePreview,
      onAgentNoteCommitted,
      activeConversationId,
      completionPulseTimeoutRef,
      dispatch,
      linkCopyTimerRef,
      manualCopyFieldRef,
      messagesRef,
      modelFromProvider,
      modelSelectionVersionRef,
      noteArgumentBuffersRef,
      noteCommitCallbackRef,
      notePreviewCallbackRef,
      queueReconnectRef,
      resumedRunRef,
      setAvailableModels,
      setSelectedModelOverride,
      setSelectedProviderOverride,
      state,
      user,
    });
  const changeModelSelectionMode = useCallback(
    async (mode: "auto" | "manual") => {
      const conversationId = activeConversationIdRef.current;
      if (!conversationId) return;
      try {
        const selection =
          mode === "auto"
            ? await letDeepSpaceChoose(conversationId)
            : await chooseModel(
                conversationId,
                selectedProviderOverride ?? "",
                selectedModelOverride ?? "",
              );
        setModelSelectionMode(selection.mode);
      } catch {
        // The choice could not be changed, so the conversation keeps the
        // model it had.
        toast.error("The model choice could not be changed.");
      }
    },
    [selectedModelOverride, selectedProviderOverride],
  );

  const handleModelSelect = useCallback(
    (providerId: string, modelName: string) => {
      const previousModel = selectedModelOverride;
      const previousProvider = selectedProviderOverride;
      const selectionVersion = ++modelSelectionVersionRef.current;

      // Update the visible model and its context window before the network round trip.
      setSelectedModelOverride(modelName);
      setSelectedProviderOverride(providerId);

      const waitForPrevious = modelSwitchRef.current ?? Promise.resolve();
      const operation = waitForPrevious
        .catch(() => undefined)
        .then(async () => {
          const toastId = toast.loading("Switching model...");
          try {
            const assignmentsList = await listAssignments();
            const chatAssignment = assignmentsList.find((a) => a.feature_scope === "chat");

            if (chatAssignment) {
              await updateAssignment(chatAssignment.id, {
                provider_config_id: providerId,
                model_name: modelName,
                enabled: true,
              });
            } else {
              await createAssignment({
                feature_scope: "chat",
                provider_config_id: providerId,
                model_name: modelName,
                enabled: true,
              });
            }

            // The conversation remembers the model it runs on, so this
            // conversation can use a different model of the same provider
            // than the workspace default.
            const conversationId = activeConversationIdRef.current;
            if (conversationId) {
              try {
                await fetchWithAuth(`/deepspace/chats/${conversationId}/model`, {
                  method: "PUT",
                  body: JSON.stringify({
                    provider_config_id: providerId,
                    model_name: modelName,
                  }),
                });
              } catch {
                // The deployment assignment is already saved, so a failure to
                // record the conversation's own choice is not fatal.
              }
            }

            // Refresh the selected provider after the assignment is saved. This
            // picks up newly-added models and authoritative per-model metadata
            // (especially context windows) without resetting the conversation.
            const selectedModelMetadata = availableModels.find(
              (model) => model.providerId === providerId && model.modelName === modelName,
            );
            if (
              selectedModelMetadata?.supportsModelListing &&
              shouldRefreshModelMetadata(selectedModelMetadata)
            ) {
              try {
                const refreshedModels = await refreshProviderModels(providerId);
                const selectedProvider = availableModels.find(
                  (model) => model.providerId === providerId,
                );
                const refreshedChatModels = refreshedModels
                  .filter((model) => model.model_kind === "chat" && model.is_available !== false)
                  .map((model) =>
                    modelFromProvider(
                      providerId,
                      model,
                      selectedProvider?.providerName ?? providerId,
                      selectedProvider?.providerType ?? "unknown",
                      selectedProvider?.supportsModelListing ?? false,
                    ),
                  );
                if (
                  refreshedChatModels.length > 0 &&
                  selectionVersion === modelSelectionVersionRef.current
                ) {
                  setAvailableModels((current) => {
                    const merged = new Map(
                      current.map((model) => [`${model.providerId}:${model.modelName}`, model]),
                    );
                    for (const model of refreshedChatModels) {
                      merged.set(`${model.providerId}:${model.modelName}`, model);
                    }
                    return [...merged.values()];
                  });
                }
              } catch (refreshError) {
                // Assignment success must not be rolled back merely because a
                // metadata refresh is unavailable. The backend still supplies
                // verified fallbacks for known model families.
                console.warn("Failed to refresh selected model metadata", refreshError);
              }
            }

            toast.success(`Switched model to ${modelName}`, { id: toastId });
          } catch (err) {
            console.error("Failed to switch model", err);
            if (selectionVersion === modelSelectionVersionRef.current) {
              setSelectedModelOverride(previousModel);
              setSelectedProviderOverride(previousProvider);
            }
            toast.error("Failed to switch model", { id: toastId });
          }
        });

      // Fetch reasoning capabilities for the selected model
      const fetchReasoningCapabilities = async () => {
        const selectedProvider = availableModels.find((model) => model.providerId === providerId);
        if (selectedProvider?.supportsModelListing) {
          try {
            const reasoningCaps = await getModelReasoningCapabilities(providerId, modelName);
            setSelectedModelReasoningCapabilities(reasoningCaps);

            // Merge reasoning capabilities into the model's capabilities_json
            // so that modelFromProvider and Composer can use them
            setAvailableModels((current) => {
              return current.map((model) => {
                if (model.providerId === providerId && model.modelName === modelName) {
                  const newCapabilities = {
                    ...model.capabilities,
                    ...reasoningCaps,
                    // Mark as known since we fetched from provider
                    reasoning_capabilities_known: true,
                  };
                  return { ...model, capabilities: newCapabilities };
                }
                return model;
              });
            });
          } catch (err) {
            console.warn("Failed to fetch reasoning capabilities", err);
          }
        }
      };
      void fetchReasoningCapabilities();

      modelSwitchRef.current = operation;
      void operation.finally(() => {
        if (modelSwitchRef.current === operation) modelSwitchRef.current = null;
      });
      return operation;
    },
    [availableModels, modelFromProvider, selectedModelOverride, selectedProviderOverride],
  );

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const stopReconciliationTimerRef = useRef<number | null>(null);
  const scrollMetricsRafRef = useRef<number | null>(null);
  const pendingScrollMetricsRef = useRef<{ scrollTop: number; viewportHeight: number } | null>(
    null,
  );
  const lastScrollMetricsRef = useRef<{ scrollTop: number; viewportHeight: number } | null>(null);

  const clearStopReconciliationTimer = useCallback(() => {
    if (stopReconciliationTimerRef.current === null) return;
    window.clearTimeout(stopReconciliationTimerRef.current);
    stopReconciliationTimerRef.current = null;
  }, []);

  const syncThreadScrollMetrics = useCallback((element: HTMLDivElement) => {
    const distanceToBottom = element.scrollHeight - element.scrollTop - element.clientHeight;
    setShowScrollToLatest(
      (current) =>
        distanceToBottom >
        (current ? SCROLL_TO_LATEST_HIDE_THRESHOLD_PX : SCROLL_TO_LATEST_SHOW_THRESHOLD_PX),
    );
    pendingScrollMetricsRef.current = {
      scrollTop: element.scrollTop,
      viewportHeight: element.clientHeight,
    };
    if (scrollMetricsRafRef.current !== null) return;
    scrollMetricsRafRef.current = window.requestAnimationFrame(() => {
      const next = pendingScrollMetricsRef.current;
      const previous = lastScrollMetricsRef.current;
      if (
        next &&
        (!previous ||
          Math.abs(next.scrollTop - previous.scrollTop) > 1 ||
          next.viewportHeight !== previous.viewportHeight)
      ) {
        lastScrollMetricsRef.current = next;
        setThreadScrollMetrics(next);
      }
      scrollMetricsRafRef.current = null;
    });
  }, []);

  const {
    shouldFollowRef,
    scheduleScrollToBottom,
    resetAutoFollow,
    scrollToLatest,
    handleUserScroll,
    handleWheel,
    handleTouchStart,
    handleTouchMove,
    handleTouchEnd,
    handleScrollCapture,
  } = useDeepSpaceThreadAutoFollow(scrollContainerRef, syncThreadScrollMetrics);

  const publishNotePreview = useCallback(
    (callKey: string, status: DeepSpaceAgentNotePreview["status"] = "streaming") => {
      const conversationId = activeConversationIdRef.current;
      const rawArguments = noteArgumentBuffersRef.current.get(callKey);
      if (!conversationId || !rawArguments) return;
      const preview = readWritePreview(rawArguments);
      if (!preview?.markdown) return;
      notePreviewCallbackRef.current?.({ ...preview, status, conversationId });
    },
    [],
  );

  const markLiveNoteDraftsFailed = useCallback(() => {
    for (const callKey of noteArgumentBuffersRef.current.keys()) {
      publishNotePreview(callKey, "failed");
    }
  }, [publishNotePreview]);

  const consumeNoteEvents = useCallback(
    (events: Array<{ event: string; data: Record<string, unknown> }>) => {
      for (const event of events) {
        if (event.event === "memory_candidate") {
          window.dispatchEvent(new CustomEvent("deepspace:memory-updated", { detail: event.data }));
        }
        const toolName = String(event.data.tool_name ?? "");
        const callKey = String(event.data.step_id ?? event.data.tool_id ?? "");
        if (event.event === "tool_delta" && toolName === "write" && callKey) {
          const fragment = String(event.data.text ?? "");
          if (!fragment) continue;
          noteArgumentBuffersRef.current.set(
            callKey,
            `${noteArgumentBuffersRef.current.get(callKey) ?? ""}${fragment}`,
          );
          publishNotePreview(callKey);
          continue;
        }
        if (event.event === "tool_error" && toolName === "write" && callKey) {
          publishNotePreview(callKey, "failed");
          continue;
        }
        if (event.event === "tool_result" && toolName === "write" && callKey) {
          try {
            const payload = JSON.parse(String(event.data.output ?? "{}")) as Record<
              string,
              unknown
            >;
            if (payload.destination === "library" || payload.workspace_file_id || payload.file_id) {
              window.dispatchEvent(
                new CustomEvent("deepspace-library-changed", { detail: payload }),
              );
            }
            const contentHtml = payload.content_html;
            const conversationId = activeConversationIdRef.current;
            if (conversationId && typeof contentHtml === "string") {
              noteCommitCallbackRef.current?.({ conversationId, contentHtml });
            }
          } catch {
            // The normal tool timeline still displays any malformed result safely.
          } finally {
            noteArgumentBuffersRef.current.delete(callKey);
          }
          continue;
        }
        if (event.event === "tool_result" && toolName === "artifact_create") {
          window.dispatchEvent(
            new CustomEvent("deepspace-library-changed", { detail: event.data }),
          );
          continue;
        }
        if (event.event === "error") markLiveNoteDraftsFailed();
      }
    },
    [markLiveNoteDraftsFailed, publishNotePreview],
  );

  const refreshQueueForStartedConversation = useCallback(
    (conversationId: string) => {
      const selectedConversationId = activeConversationId ?? state.currentConversationId;
      if (selectedConversationId && selectedConversationId !== conversationId) return;
      // The first stream event creates the conversation before the parent
      // selection prop necessarily changes. Keep queue response guards aligned
      // with that newly authoritative id immediately.
      activeConversationIdRef.current = conversationId;
      if (!selectedConversationIdRef.current && !currentConversationIdRef.current) {
        selectedConversationIdRef.current = conversationId;
        currentConversationIdRef.current = conversationId;
      }
      if (activeRequestIdRef.current) {
        resumedRunRef.current = {
          conversationId,
          requestId: activeRequestIdRef.current,
        };
      }
      void loadQueuedTurns(conversationId);
    },
    [activeConversationId, loadQueuedTurns, state.currentConversationId],
  );

  return {
    activeAppOverlay,
    activeConversationId,
    activeConversationIdRef,
    activeConversationSelectionRef,
    activeRequestId,
    activeRequestIdRef,
    availableModels,
    changeModelSelectionMode,
    clearStopReconciliationTimer,
    completionPulse,
    completionPulseTimeoutRef,
    consumeNoteEvents,
    conversationPath,
    conversationSelectionVersionRef,
    creatingNewChat,
    currentConversationIdRef,
    dispatch,
    draftAgentModeRef,
    draftPlanModeRef,
    editingQueuedTurn,
    editingQueuedTurnRef,
    effectiveModelName,
    enqueueInFlightRef,
    getReadyConversationId,
    handleConversationUnavailable,
    handleImportGalleryAsset,
    handleModelSelect,
    handleRetainGalleryAsset,
    handleScrollCapture,
    handleTouchEnd,
    handleTouchMove,
    handleTouchStart,
    handleUserScroll,
    handleVisualBlockChange,
    handleWheel,
    historyLoadErrorId,
    historyOpen,
    historyRequestVersionRef,
    isHistoryOpen,
    isMobileStacked,
    isSidePanelOpen,
    isStopping,
    linkCopyStatus,
    linkCopyTimerRef,
    liveMetricsNow,
    loadConversationRef,
    loadQueueState,
    loadQueuedTurns,
    manualCopyFieldRef,
    markLiveNoteDraftsFailed,
    messagesRef,
    modelSelectionMode,
    modelSwitchRef,
    onAgentNoteCommitted,
    onAgentNotePreview,
    onConversationForked,
    onConversationRenamed,
    onConversationUnavailable,
    onInsertLatestAnswer,
    onNewNote,
    onSaveVisualArtifact,
    onSelectNote,
    onSetHistoryOpen,
    onSetSidePanelOpen,
    onVisualBlockChange,
    operationalSummary,
    overlayMaximized,
    overlayPortalReady,
    pendingHistorySyncRef,
    query,
    queueAction,
    queueEditDraftRef,
    queueEditSaveInProgressRef,
    queueReconnectRef,
    queueRequestVersionRef,
    queueState,
    queuedTurns,
    reasoningEffort,
    refreshQueueForStartedConversation,
    requestReasoningEffort,
    resetAutoFollow,
    resumedRunRef,
    scheduleScrollToBottom,
    scrollContainerRef,
    scrollMetricsRafRef,
    scrollToLatest,
    selectedConversationIdRef,
    selectedModel,
    selectedProviderOverride,
    setActiveAppOverlay,
    setActiveRequestId,
    setCompletionPulse,
    setCreatingNewChat,
    setEditingQueuedTurn,
    setHistoryLoadErrorId,
    setHistoryOpen,
    setIsStopping,
    setLinkCopyStatus,
    setModelSelectionMode,
    setOverlayMaximized,
    setQuery,
    setQueueAction,
    setQueueState,
    setQueuedTurns,
    setReasoningEffort,
    shouldFollowRef,
    showScrollToLatest,
    state,
    stopReconciliationTimerRef,
    stopRequestInFlightRef,
    streamBridgeRef,
    streamConversationIdRef,
    streamDetachRef,
    submissionInFlightRef,
    thinkingEnabled,
    threadScrollMetrics,
    unavailableConversationIdsRef,
    user,
    versionActivationQueuesRef,
    versionActivationSequenceRef,
  };
}
