"use client";
import { useChatThreadActions } from "./useChatThreadActions";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import {
  findPendingApprovalPrompt,
  findPendingUserQuestion,
  findPendingUserQuestionPrompt,
} from "../../_lib/deepspace-thread";
import { normalizeReasoningEffortForModel } from "../../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../../_lib/api/queue-api";
import type { ReasoningEffort } from "../../_lib/streaming/reasoning-options";
import type { AgentStep } from "../../_lib/streaming/deepspace-stream";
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
import {
  listWorkspaceTree,
  type TerminalShell,
  type WorkspaceEntry,
} from "../../_lib/workspace/workspace-panel-api";
import { normalizeWorkspaceFilePath } from "../../_lib/workspace/workspace-wrap-files";
import {
  listAgentModes,
  readConversationAgentMode,
  writeConversationAgentMode,
  subscribeDefaultPresetChanged,
} from "../../_lib/api/agent-mode-api";
import type { AgentMode } from "../../_lib/api/agent-mode-api";
import {
  createWorkspace,
  deleteWorkspace,
  listWorkspaces,
  readConversationWorkspace,
  writeConversationWorkspace,
} from "../../_lib/workspace/workspace-api";
import type { Workspace } from "../../_lib/workspace/workspace-api";
import DeepSpaceScrollTracker from "../workspace/DeepSpaceScrollTracker";
import {} from "../workspace/DeepSpaceOperationalSummary";
import DeepSpaceGoalBar, { firstRealConversationId } from "../workspace/DeepSpaceGoalBar";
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
  COPY_LINK_FEEDBACK_MS,
  buildConversationLink,
  writeConversationLinkToClipboard,
  selectConversationLinkForManualCopy,
} from "./chat-client-shared";
import type { useChatClientSetup } from "./useChatClientSetup";
import { useChatContextMetrics } from "./useChatContextMetrics";
import type { useChatClientActions } from "./useChatClientActions";

export function useChatClientLifecycle(
  setup: ReturnType<typeof useChatClientSetup>,
  actions: ReturnType<typeof useChatClientActions>,
) {
  const {
    activeConversationId,
    activeRequestId,
    activeRequestIdRef,
    clearStopReconciliationTimer,
    completionPulse,
    conversationPath,
    creatingNewChat,
    currentConversationIdRef,
    dispatch,
    draftAgentModeRef,
    draftPlanModeRef,
    editingQueuedTurnRef,
    effectiveModelName,
    getReadyConversationId,
    historyLoadErrorId,
    isSidePanelOpen,
    isStopping,
    linkCopyTimerRef,
    liveMetricsNow,
    loadConversationRef,
    loadQueueState,
    loadQueuedTurns,
    manualCopyFieldRef,
    messagesRef,
    onConversationForked,
    onNewNote,
    onSetSidePanelOpen,
    pendingHistorySyncRef,
    query,
    queueAction,
    queueEditDraftRef,
    queueReconnectRef,
    queuedTurns,
    reasoningEffort,
    requestReasoningEffort,
    resetAutoFollow,
    scheduleScrollToBottom,
    scrollContainerRef,
    selectedConversationIdRef,
    selectedModel,
    setActiveRequestId,
    setCreatingNewChat,
    setEditingQueuedTurn,
    setIsStopping,
    setLinkCopyStatus,
    setQuery,
    shouldFollowRef,
    state,
    stopReconciliationTimerRef,
    stopRequestInFlightRef,
    streamConversationIdRef,
    thinkingEnabled,
    user,
    versionActivationQueuesRef,
    versionActivationSequenceRef,
  } = setup;
  const {
    cancelStream,
    detachStream,
    enqueueTurn,
    requestServerCancellation,
    startScopedStream,
    stream,
    submitQuery,
  } = actions;
  const {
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
  } = useChatThreadActions({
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
  });
  const latestAssistantContent = (() => {
    for (let index = state.messages.length - 1; index >= 0; index -= 1) {
      const message = state.messages[index];
      if (message?.role === "assistant") {
        const richBlocks = (message.blocks ?? [])
          .map((block) => {
            const fence = String.fromCharCode(96).repeat(3);
            if (block.type === "table") {
              return null;
            }
            if (block.type === "chart" || block.type === "card") {
              const payload = Object.fromEntries(
                Object.entries(block).filter(([key]) => key !== "type"),
              );
              return `${fence}${block.type}\n${JSON.stringify(payload, null, 2)}\n${fence}`;
            }
            if (block.type === "diagram") {
              if (block.source === "graph_json" && block.graph) {
                return `${fence}graph\n${JSON.stringify({ id: block.id, title: block.title, graph: block.graph }, null, 2)}\n${fence}`;
              }
              return `${fence}mermaid\n%% deepspace-block-id: ${block.id}\n${block.syntax}\n${fence}`;
            }
            return null;
          })
          .filter((block): block is string => Boolean(block));
        return [message.content.trim(), ...richBlocks].filter(Boolean).join("\n\n");
      }
    }
    return "";
  })();

  const activeAssistantMessage = state.messages.find(
    (message) => message.id === state.activeAssistantId,
  );
  const retryableFailedRequestIds = useMemo(
    () =>
      new Set(
        queuedTurns.filter((turn) => turn.status === "failed").map((turn) => turn.clientRequestId),
      ),
    [queuedTurns],
  );
  const retryingFailedRequestId =
    queueAction && retryableFailedRequestIds.has(queueAction) ? queueAction : null;
  const activeRequestIdForDisplay = activeAssistantMessage?.clientRequestId ?? activeRequestId;
  const activeRequestIsQueued =
    state.isStreaming &&
    queuedTurns.some(
      (turn) => turn.clientRequestId === activeRequestIdForDisplay && turn.status === "queued",
    );
  const visibleQueuedTurns = activeRequestIsQueued
    ? queuedTurns.filter((turn) => turn.clientRequestId !== activeRequestIdForDisplay)
    : queuedTurns;
  const composerQueuedTurns = visibleQueuedTurns;
  const latestAssistant = [...state.messages]
    .reverse()
    .find(
      (message) =>
        message.role === "assistant" &&
        (message.content.trim() ||
          message.rawContent?.trim() ||
          message.thinkingContent?.trim() ||
          message.error ||
          message.blocks?.length ||
          message.agentSteps?.length ||
          message.status === "streaming"),
    );
  const taskProgress = useMemo(
    () => taskProgressFromTimeline(latestAssistant?.timeline ?? []),
    [latestAssistant?.timeline],
  );
  const [planModeOverride, setPlanModeOverride] = useState<{
    conversationId: string;
    active: boolean;
  } | null>(null);
  const [agentTreeOpen, setAgentTreeOpen] = useState(false);
  const [localSidePanelOpen, setLocalSidePanelOpen] = useState(false);
  const sidePanelOpen = isSidePanelOpen !== undefined ? isSidePanelOpen : localSidePanelOpen;
  const setSidePanelOpen = onSetSidePanelOpen ?? setLocalSidePanelOpen;
  const [sidePanelTab, setSidePanelTab] = useState<DeepSpaceSidePanelTab>("start");
  const [sidePanelShell, setSidePanelShell] = useState<TerminalShell>("bash");
  const [sidePanelStartTerminal, setSidePanelStartTerminal] = useState(false);
  const [requestedFileDiff, setRequestedFileDiff] = useState<{
    path: string;
    seq: number;
    preferDiff?: boolean;
  } | null>(null);
  const [requestedPreview, setRequestedPreview] = useState<
    import("../../_lib/streaming/deepspace-stream").DeepSpacePreviewRequest | null
  >(null);
  const [sandboxMode, setSandboxMode] = useState<string | null>(null);
  const [sandboxEffectiveMode, setSandboxEffectiveMode] = useState<string | null>(null);
  const [sandboxModeLimited, setSandboxModeLimited] = useState(false);
  const [sandboxModeLimitReason, setSandboxModeLimitReason] = useState<string | null>(null);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceFor, setWorkspaceFor] = useState<{
    conversationId: string;
    workspace: Workspace | null;
  } | null>(null);
  const [workspaceTreeFor, setWorkspaceTreeFor] = useState<{
    conversationId: string;
    root: string | null;
    entries: WorkspaceEntry[];
  } | null>(null);
  const [creatingWorkspace, setCreatingWorkspace] = useState(false);
  const [agentModes, setAgentModes] = useState<AgentMode[]>([]);
  const [defaultAgentMode, setDefaultAgentMode] = useState<string>("standard");
  const [draftAgentMode, setDraftAgentMode] = useState<string | null>(null);
  useEffect(() => {
    draftAgentModeRef.current = draftAgentMode;
  }, [draftAgentMode]);
  const applySandboxModePayload = useCallback(
    (payload: {
      mode?: string;
      requested_mode?: string;
      effective_mode?: string;
      mode_limited?: boolean;
      limit_reason?: string | null;
    }) => {
      setSandboxMode(payload.requested_mode ?? payload.mode ?? null);
      setSandboxEffectiveMode(
        payload.effective_mode ?? payload.requested_mode ?? payload.mode ?? null,
      );
      setSandboxModeLimited(Boolean(payload.mode_limited));
      setSandboxModeLimitReason(payload.limit_reason ?? null);
    },
    [],
  );
  // The mode belongs to the conversation it was read for, so a mode left
  // over from another conversation never shows.
  const [agentModeFor, setAgentModeFor] = useState<{
    conversationId: string;
    mode: string;
  } | null>(null);
  // A plan that is with the user for review means the conversation is in
  // plan mode, so the toggle reads the thread rather than asking the server
  // a second time.
  const planModeFromThread = useMemo(
    () =>
      state.messages.some((message) =>
        (message.agentSteps ?? []).some(
          (step) => step.type === "plan_submitted" && step.status === "awaiting_approval",
        ),
      ),
    [state.messages],
  );
  const [draftPlanMode, setDraftPlanMode] = useState(false);
  useEffect(() => {
    draftPlanModeRef.current = draftPlanMode;
  }, [draftPlanMode]);
  const selectedConversationId = activeConversationId ?? state.currentConversationId;
  const hasReadyConversation = Boolean(
    selectedConversationId && selectedConversationId === state.currentConversationId,
  );
  const planModeActive = hasReadyConversation
    ? planModeOverride?.conversationId === selectedConversationId
      ? planModeOverride.active
      : planModeFromThread
    : draftPlanMode;

  useEffect(() => {
    const conversationId = getReadyConversationId();
    if (!conversationId) return;
    let cancelled = false;
    void (async () => {
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${encodeURIComponent(conversationId)}/plan`,
        )) as Response;
        if (!response.ok || cancelled) return;
        const payload = (await response.json()) as { active?: boolean };
        if (cancelled) return;
        setPlanModeOverride({ conversationId, active: Boolean(payload.active) });
        setDraftPlanMode(false);
      } catch {
        // Keep thread-inferred state if plan state cannot be read.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [getReadyConversationId, activeConversationId, state.currentConversationId]);

  const setPlanMode = useCallback(
    async (active: boolean) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) {
        setDraftPlanMode(active);
        toast.success(
          active
            ? "New conversation will start in plan mode."
            : "Plan mode turned off for new conversation.",
        );
        return;
      }
      const response = (await fetchWithAuth(`/deepspace/chats/${conversationId}/plan/mode`, {
        method: "PUT",
        body: JSON.stringify({ active }),
      })) as Response;
      if (!response.ok) {
        toast.error("Unable to change the plan mode.");
        return;
      }
      const payload = (await response.json().catch(() => null)) as { active?: boolean } | null;
      const effective = payload && typeof payload.active === "boolean" ? payload.active : active;
      setPlanModeOverride({ conversationId, active: effective });
      setDraftPlanMode(false);
      toast.success(effective ? "Plan mode enabled." : "Plan mode disabled.");
    },
    [getReadyConversationId],
  );

  // The side panel opens on the surface the user picked, so the start cards
  // and the panel's own tabs agree.
  const openSidePanel = useCallback(
    (tab: DeepSpaceSidePanelTab) => {
      setSidePanelTab(tab);
      setSidePanelOpen(true);
    },
    [setSidePanelOpen, setSidePanelTab],
  );

  const workspace =
    workspaceFor &&
    workspaceFor.conversationId === (activeConversationId ?? state.currentConversationId ?? "")
      ? workspaceFor.workspace
      : null;

  const workspaceTree =
    workspaceTreeFor &&
    workspaceTreeFor.conversationId === (activeConversationId ?? state.currentConversationId ?? "")
      ? workspaceTreeFor
      : null;

  useEffect(() => {
    const conversationId = getReadyConversationId();
    if (!conversationId) return;
    let cancelled = false;
    void (async () => {
      try {
        const tree = await listWorkspaceTree(conversationId);
        if (cancelled) return;
        setWorkspaceTreeFor({
          conversationId,
          root: tree.root ?? workspace?.path ?? null,
          entries: tree.entries,
        });
      } catch {
        // Optional index lookup for historical/script-created file chips.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [
    getReadyConversationId,
    activeConversationId,
    state.currentConversationId,
    workspace?.id,
    workspace?.path,
    state.isStreaming,
  ]);

  const openFileDiff = useCallback(
    (path: string, preferDiff = true) => {
      const normalized = normalizeWorkspaceFilePath(
        path,
        workspaceTree?.root ?? workspace?.path ?? null,
      );
      if (!normalized) return;
      setSidePanelOpen(true);
      setRequestedFileDiff({ path: normalized, seq: Date.now(), preferDiff });
    },
    [setSidePanelOpen, workspace?.path, workspaceTree?.root],
  );

  const openPreviewTab = useCallback(
    (
      preview: Omit<import("../../_lib/streaming/deepspace-stream").DeepSpacePreviewRequest, "seq">,
    ) => {
      setSidePanelOpen(true);
      setRequestedPreview({ ...preview, seq: Date.now() });
    },
    [setSidePanelOpen],
  );

  const openArtifactFromChip = useCallback(
    async (artifact: import("../../_lib/streaming/deepspace-stream").DeepSpaceMediaArtifact) => {
      const titleLower = artifact.title.trim().toLowerCase();
      const workspaceMatch = workspaceTree?.entries.find(
        (entry) =>
          entry.kind === "file" &&
          (entry.path.toLowerCase() === titleLower || entry.name.toLowerCase() === titleLower),
      );
      if (workspaceMatch) {
        openFileDiff(workspaceMatch.path, false);
        return;
      }
      const mime = (artifact.content_type || "").toLowerCase();
      const isTextOrWeb =
        mime.startsWith("text/") || mime === "image/svg+xml" || mime === "application/json";
      if (isTextOrWeb && artifact.url) {
        try {
          const response = (await fetchWithAuth(artifact.url, { timeoutMs: 30_000 })) as Response;
          if (response.ok) {
            const text = await response.text();
            openPreviewTab({
              kind: mime === "text/html" || mime === "image/svg+xml" ? "html" : "code",
              id: artifact.id,
              title: artifact.title,
              content: text,
            });
            return;
          }
        } catch {
          // Fall back to focusing the inline artifact card cleanly.
        }
      }
      document
        .querySelector<HTMLElement>(`[data-deepspace-artifact-id="${artifact.id}"]`)
        ?.scrollIntoView({ behavior: "smooth", block: "center" });
    },
    [openFileDiff, openPreviewTab, workspaceTree?.entries],
  );

  // The sandbox mode belongs to the conversation, so the composer reads the
  // real state and writes the user's choice back to it.
  useEffect(() => {
    const conversationId = getReadyConversationId();
    if (!conversationId) {
      queueMicrotask(() => setSandboxMode(null));
      queueMicrotask(() => setSandboxEffectiveMode(null));
      queueMicrotask(() => setSandboxModeLimited(false));
      queueMicrotask(() => setSandboxModeLimitReason(null));
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/sandbox-mode`,
        )) as Response;
        if (!response.ok || cancelled) return;
        const payload = (await response.json()) as {
          mode?: string;
          requested_mode?: string;
          effective_mode?: string;
          mode_limited?: boolean;
          limit_reason?: string | null;
        };
        if (!cancelled) applySandboxModePayload(payload);
      } catch {
        // A mode read that fails leaves the selector on the deployment's
        // default rather than claiming a boundary the conversation may not
        // have.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [
    getReadyConversationId,
    activeConversationId,
    state.currentConversationId,
    applySandboxModePayload,
  ]);

  // Sync parent side panel state to local when controlled
  const prevIsSidePanelOpenRef = useRef(isSidePanelOpen);
  useEffect(() => {
    if (isSidePanelOpen !== undefined && isSidePanelOpen !== prevIsSidePanelOpenRef.current) {
      prevIsSidePanelOpenRef.current = isSidePanelOpen;
      queueMicrotask(() => setLocalSidePanelOpen(isSidePanelOpen));
    }
  }, [isSidePanelOpen]);

  const changeSandboxMode = useCallback(
    async (mode: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) return;
      const response = (await fetchWithAuth(`/deepspace/chats/${conversationId}/sandbox-mode`, {
        method: "PUT",
        body: JSON.stringify({ mode }),
      })) as Response;
      if (!response.ok) {
        toast.error("Unable to change the sandbox mode.");
        return;
      }
      const payload = (await response.json()) as {
        mode?: string;
        requested_mode?: string;
        effective_mode?: string;
        mode_limited?: boolean;
        limit_reason?: string | null;
      };
      applySandboxModePayload(payload);
    },
    [getReadyConversationId, applySandboxModePayload],
  );

  // The workspace menu lists the workspaces the user holds, and the one the
  // conversation works in.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const catalogue = await listWorkspaces();
        if (cancelled) return;
        setWorkspaces(catalogue.workspaces);
      } catch {
        // A deployment without workspaces offers no menu.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const conversationId = getReadyConversationId();
    if (!conversationId) return;
    let cancelled = false;
    void (async () => {
      try {
        const current = await readConversationWorkspace(conversationId);
        if (cancelled) return;
        setWorkspaceFor({ conversationId, workspace: current.workspace });
      } catch {
        // A conversation whose workspace cannot be read keeps the default.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [getReadyConversationId, activeConversationId, state.currentConversationId]);

  const changeWorkspace = useCallback(
    async (id: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) return;
      try {
        await writeConversationWorkspace(conversationId, id);
        const current = await readConversationWorkspace(conversationId);
        setWorkspaceFor({ conversationId, workspace: current.workspace });
        toast.success("The conversation now works in that workspace.");
      } catch {
        toast.error("Unable to change the workspace.");
      }
    },
    [getReadyConversationId],
  );

  const addWorkspace = useCallback(
    async (name: string, path?: string) => {
      const conversationId = getReadyConversationId();
      setCreatingWorkspace(true);
      try {
        const created = await createWorkspace(name, path);
        setWorkspaces((current) =>
          current.some((entry) => entry.id === created.id)
            ? current.map((entry) => (entry.id === created.id ? created : entry))
            : [...current, created],
        );
        if (conversationId) {
          await writeConversationWorkspace(conversationId, created.id);
          const current = await readConversationWorkspace(conversationId);
          setWorkspaceFor({ conversationId, workspace: current.workspace });
        }
        toast.success(`${created.name} is ready.`);
      } catch (err: unknown) {
        const message = err instanceof Error ? err.message : "Unable to create the workspace.";
        toast.error(message);
      } finally {
        setCreatingWorkspace(false);
      }
    },
    [getReadyConversationId],
  );

  const removeWorkspace = useCallback(
    async (workspaceId: string) => {
      try {
        await deleteWorkspace(workspaceId);
        setWorkspaces((current) => current.filter((entry) => entry.id !== workspaceId));
        toast.success("Workspace unlinked (files and folders remain on disk).");
        const conversationId = getReadyConversationId();
        if (!conversationId) return;
        try {
          const current = await readConversationWorkspace(conversationId);
          if (current.recorded === workspaceId) {
            await writeConversationWorkspace(conversationId, "default");
            const refreshed = await readConversationWorkspace(conversationId);
            setWorkspaceFor({ conversationId, workspace: refreshed.workspace });
          }
        } catch {
          // The workspace is already gone; a failed follow-up read leaves the
          // previous selection on screen until the next successful read.
        }
      } catch (err: unknown) {
        const message = err instanceof Error ? err.message : "Unable to remove workspace.";
        toast.error(message);
      }
    },
    [getReadyConversationId],
  );

  // The agent mode menu lists the modes the deployment offers, and the mode
  // the conversation runs in.
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const catalogue = await listAgentModes();
        if (cancelled) return;
        setAgentModes(catalogue.modes);
        if (catalogue.defaultMode) {
          setDefaultAgentMode(catalogue.defaultMode);
        }
      } catch {
        // A deployment that cannot list its modes offers no menu; the agent
        // keeps the mode it already runs in.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    return subscribeDefaultPresetChanged(({ preset }) => {
      setDefaultAgentMode(preset);
      const conversationId = getReadyConversationId();
      if (!conversationId) {
        setDraftAgentMode(preset);
      }
    });
  }, [getReadyConversationId]);

  useEffect(() => {
    const conversationId = getReadyConversationId();
    if (!conversationId) return;
    let cancelled = false;
    void (async () => {
      try {
        const current = await readConversationAgentMode(conversationId);
        if (cancelled) return;
        setAgentModeFor({ conversationId, mode: current.mode });
      } catch {
        // A conversation whose mode cannot be read keeps the deployment's.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [getReadyConversationId, activeConversationId, state.currentConversationId]);

  // When a newly created conversation becomes ready and user had set a draft mode, persist it
  useEffect(() => {
    const conversationId = getReadyConversationId();
    if (!conversationId || !draftAgentMode) return;
    let cancelled = false;
    void (async () => {
      try {
        const recorded = await writeConversationAgentMode(conversationId, draftAgentMode);
        if (cancelled) return;
        setAgentModeFor({ conversationId, mode: recorded.mode });
        setDraftAgentMode(null);
      } catch {
        // Conversation mode write failed
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [getReadyConversationId, draftAgentMode]);

  const activeConversationKey = activeConversationId ?? state.currentConversationId ?? "";
  const conversationAgentMode =
    agentModeFor && agentModeFor.conversationId === activeConversationKey
      ? agentModeFor.mode
      : null;
  const agentMode = conversationAgentMode ?? draftAgentMode ?? defaultAgentMode;

  const changeAgentMode = useCallback(
    async (mode: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) {
        setDraftAgentMode(mode);
        toast.success(`New conversation will start in ${mode} mode.`);
        return;
      }
      setDraftAgentMode(null);
      try {
        const recorded = await writeConversationAgentMode(conversationId, mode);
        setAgentModeFor({ conversationId, mode: recorded.mode });
        const sandboxResponse = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/sandbox-mode`,
        )) as Response;
        if (sandboxResponse.ok) {
          applySandboxModePayload(
            (await sandboxResponse.json()) as {
              mode?: string;
              requested_mode?: string;
              effective_mode?: string;
              mode_limited?: boolean;
              limit_reason?: string | null;
            },
          );
        }
        toast.success(`The conversation now runs in ${mode} mode.`);
      } catch {
        toast.error("Unable to change the agent mode.");
      }
    },
    [getReadyConversationId, applySandboxModePayload],
  );

  const pendingUserQuestion = findPendingUserQuestion(state.messages);
  const pendingApprovalPrompt = findPendingApprovalPrompt(state.messages);
  const pendingQuestionPrompt = findPendingUserQuestionPrompt(state.messages);
  const lastNotifiedApprovalIdRef = useRef<string | null>(null);
  useEffect(() => {
    const approvalId = pendingApprovalPrompt?.approvalId;
    if (!approvalId) {
      lastNotifiedApprovalIdRef.current = null;
      return;
    }
    if (lastNotifiedApprovalIdRef.current === approvalId) return;
    lastNotifiedApprovalIdRef.current = approvalId;
    const desktopNotifications = window.electron?.notifications;
    if (!desktopNotifications) return;
    const conversationId = getReadyConversationId();
    void (async () => {
      const focused =
        !document.hidden && (await desktopNotifications.isWindowFocused().catch(() => true));
      if (focused) return;
      await desktopNotifications.show({
        title: "DeepSpace approval needed",
        body: pendingApprovalPrompt.toolName
          ? `Action '${pendingApprovalPrompt.toolName}' is waiting for your approval.`
          : "A DeepSpace step is waiting for your approval.",
        tag: `deepspace-approval-${approvalId}`,
        route: conversationId
          ? `/dashboard/deepspace?chatId=${encodeURIComponent(conversationId)}`
          : "/dashboard/deepspace",
        conversationId: conversationId ?? null,
      });
    })();
  }, [getReadyConversationId, pendingApprovalPrompt]);
  const [dockedApprovalBusy, setDockedApprovalBusy] = useState(false);
  const showActiveResponseControls = Boolean(
    state.isStreaming &&
    !pendingUserQuestion &&
    !creatingNewChat &&
    activeAssistantMessage?.role === "assistant" &&
    activeAssistantMessage.status === "streaming" &&
    (!state.currentConversationId || state.currentConversationId === activeConversationId),
  );
  const { changedFiles, fileDiffs } = useMemo(() => {
    const files = new Map<string, { path: string; additions: number; deletions: number }>();
    const diffs: Record<string, NonNullable<AgentStep["diffStats"]>> = {};
    for (const msg of state.messages) {
      if (msg.role !== "assistant") continue;
      for (const step of msg.agentSteps ?? []) {
        const diff = step.diffStats;
        if (!diff?.path) continue;
        diffs[diff.path] = diff;
      }
      for (const tStep of msg.timeline ?? []) {
        const diff = tStep.diffStats;
        if (!diff?.path) continue;
        diffs[diff.path] = diff;
      }
    }
    const latestDiffSteps = latestAssistant?.agentSteps?.some((s) => Boolean(s.diffStats?.path))
      ? latestAssistant.agentSteps
      : (latestAssistant?.timeline ?? []);
    for (const step of latestDiffSteps) {
      const diff = step.diffStats;
      if (!diff?.path) continue;
      const current = files.get(diff.path) ?? { path: diff.path, additions: 0, deletions: 0 };
      current.additions += diff.additions;
      current.deletions += diff.deletions;
      files.set(diff.path, current);
      diffs[diff.path] = diff;
    }
    return { changedFiles: [...files.values()], fileDiffs: diffs };
  }, [latestAssistant, state.messages]);
  const runtimeActivity = useMemo(() => {
    const hasError = Boolean(state.streamError || latestAssistant?.error);
    const activeSteps = (latestAssistant?.agentSteps ?? []).filter(
      (step) => step.status === "running" || step.status === "awaiting_approval",
    );
    const activeTool = activeSteps.find(
      (step) =>
        step.type === "tool_start" ||
        step.type === "observing" ||
        step.type === "tool_result" ||
        step.type === "tool_error",
    );
    const activeTimelineTool = (latestAssistant?.timeline ?? []).find(
      (step) =>
        step.status === "running" && (step.type === "tool_call" || step.type === "observation"),
    );

    let phase: DeepSpaceRuntimePhase = "idle";
    if (hasError) {
      phase = "error";
    } else if (completionPulse) {
      phase = "completed";
    } else if (
      state.isStreaming &&
      !latestAssistant?.rawContent?.trim() &&
      !latestAssistant?.thinkingContent?.trim() &&
      !(latestAssistant?.agentSteps?.length ?? 0) &&
      !(latestAssistant?.timeline?.length ?? 0)
    ) {
      phase = "submitting";
    } else if (state.isStreaming && (activeTool || activeTimelineTool)) {
      phase = "tool_calling";
    } else if (state.isStreaming && latestAssistant?.thinkingContent?.trim()) {
      phase = "thinking";
    } else if (state.isStreaming) {
      phase = "receiving";
    }

    return {
      phase,
      activeToolName: activeTool?.toolName ?? activeTimelineTool?.toolName ?? null,
      hasError,
    };
  }, [completionPulse, latestAssistant, state.isStreaming, state.streamError]);
  const renderableMessages = useMemo(
    () =>
      state.messages.filter(
        (message) =>
          message.role === "user" ||
          Boolean(
            message.content.trim() ||
            message.rawContent?.trim() ||
            message.thinkingContent?.trim() ||
            message.error ||
            message.blocks?.length ||
            message.agentSteps?.length ||
            message.status === "streaming",
          ),
      ),
    [state.messages],
  );
  const [historyLimitsByConversation, setHistoryLimitsByConversation] = useState<
    Record<string, number>
  >({});
  const historyKey = activeConversationId ?? state.currentConversationId ?? "__active__";
  const visibleHistoryLimit = historyLimitsByConversation[historyKey] ?? 28;
  const pagedRenderableMessages = useMemo(
    () =>
      renderableMessages.length > visibleHistoryLimit
        ? renderableMessages.slice(-visibleHistoryLimit)
        : renderableMessages,
    [renderableMessages, visibleHistoryLimit],
  );
  const hasMoreHistory = renderableMessages.length > visibleHistoryLimit;
  const handleLoadOlderHistory = useCallback(() => {
    const container = scrollContainerRef.current;
    const prevHeight = container?.scrollHeight ?? 0;
    const prevTop = container?.scrollTop ?? 0;
    setHistoryLimitsByConversation((prev) => {
      const current = prev[historyKey] ?? 28;
      if (current >= renderableMessages.length) return prev;
      return {
        ...prev,
        [historyKey]: Math.min(renderableMessages.length, current + 20),
      };
    });
    if (container) {
      window.requestAnimationFrame(() => {
        const nextHeight = container.scrollHeight;
        const delta = nextHeight - prevHeight;
        if (delta > 0) {
          container.scrollTop = prevTop + delta;
        }
      });
    }
  }, [historyKey, renderableMessages.length]);

  const promptHistory = useMemo(
    () =>
      state.messages.flatMap((message) => {
        if (message.role !== "user") return [];
        const prompt = (message.rawContent || message.content).trim();
        return prompt ? [prompt] : [];
      }),
    [state.messages],
  );
  const isConversationSwitching = Boolean(
    activeConversationId && state.currentConversationId !== activeConversationId,
  );
  const operationalSummaryConversationId = firstRealConversationId(
    activeConversationId,
    state.currentConversationId,
  );
  const selectedConversationLoadFailed = Boolean(
    isConversationSwitching && historyLoadErrorId === activeConversationId,
  );
  const {
    latestMetricsAssistant,
    metricsSource,
    contextUsedTokens,
    draftTokens,
    streamedOutputTokens,
    requestOutputTokens,
    visibleOutputTokens,
    liveTokensPerSecond,
    liveContextUsedTokens,
    userVisibleInputTokens,
    userVisibleOutputTokens,
    conversationVisibleTokens,
    verifiedClientContextLimit,
    contextLimit,
    contextRemainingTokens,
    safeRemainingTokens,
    sessionInputTokens,
    sessionOutputTokens,
    sessionTotalTokens,
    requestInputTokens,
    reservedOutputTokens,
    maxOutputTokens,
    liveSessionOutputTokens,
    liveSessionTotalTokens,
    liveSafeRemainingTokens,
    rawContextStatus,
    contextCompacted,
    contextStatus,
    contextEpoch,
    contextEpochReason,
    contextSourceUpdates,
    promptCacheStatus,
    systemContextTokens,
    toolSchemaTokens,
    toolResultTokens,
    toolCallRequired,
    toolCallingSupported,
    toolRequirementSatisfied,
    toolCallRecoveryRetries,
    toolSchemaNames,
    toolChoiceHistory,
    adaptiveHistoryBudgetTokens,
    adaptiveToolResultBudgetTokens,
    uncachedInputTokens,
    providerUsage,
    providerUsageScope,
    providerUsageRoundCount,
    providerTurnUsage,
    sessionStats,
    requestInputTokensSource,
    requestOutputTokensSource,
    tokenCategorySource,
  } = useChatContextMetrics({
    state,
    latestAssistant,
    query,
    selectedModel,
    effectiveModelName,
    liveMetricsNow,
  });

  const handlePromptSelect = useCallback(
    (prompt: string) => {
      setQuery(prompt);
      void submitQuery(prompt);
    },
    [submitQuery],
  );

  useEffect(() => {
    scheduleScrollToBottom();
  }, [scheduleScrollToBottom, state.messages, state.isStreaming]);

  const scrollConversationId = activeConversationId ?? state.currentConversationId;
  const scrollConversationIdRef = useRef(scrollConversationId);
  useEffect(() => {
    if (scrollConversationIdRef.current === scrollConversationId) return;
    scrollConversationIdRef.current = scrollConversationId;
    resetAutoFollow();
  }, [resetAutoFollow, scrollConversationId]);

  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container || typeof ResizeObserver === "undefined") return;

    const threadRoot = container.querySelector<HTMLElement>("[data-deepspace-thread-root]");
    if (!threadRoot) return;

    const observer = new ResizeObserver(() => {
      // A growing streamed answer should follow the bottom only while the
      // reader is already following it. Never pull the viewport back while
      // the user is inspecting an earlier thinking/tool step.
      if (shouldFollowRef.current) scheduleScrollToBottom();
    });
    observer.observe(threadRoot);

    return () => observer.disconnect();
  }, [scheduleScrollToBottom, shouldFollowRef, state.isStreaming]);

  const linkConversationId = activeConversationId ?? state.currentConversationId;

  const handleCopyConversationLink = useCallback(async () => {
    const conversationId = activeConversationId ?? state.currentConversationId;
    if (!conversationId) return;
    const url = buildConversationLink(conversationPath, conversationId);
    const copied =
      (await writeConversationLinkToClipboard(url)) ||
      selectConversationLinkForManualCopy(url, manualCopyFieldRef);
    if (linkCopyTimerRef.current !== null) {
      window.clearTimeout(linkCopyTimerRef.current);
      linkCopyTimerRef.current = null;
    }
    setLinkCopyStatus(copied ? "copied" : "selected");
    if (!copied) return;
    linkCopyTimerRef.current = window.setTimeout(() => {
      linkCopyTimerRef.current = null;
      setLinkCopyStatus("idle");
    }, COPY_LINK_FEEDBACK_MS);
  }, [activeConversationId, conversationPath, state.currentConversationId]);

  // Use normalized value for Composer display (handles "on" -> valid effort)
  const composerReasoningEffort = normalizeReasoningEffortForModel(reasoningEffort, selectedModel);

  return {
    activeRequestIsQueued,
    adaptiveHistoryBudgetTokens,
    adaptiveToolResultBudgetTokens,
    addWorkspace,
    agentMode,
    agentModes,
    agentTreeOpen,
    changeAgentMode,
    changeSandboxMode,
    changeWorkspace,
    changedFiles,
    composerQueuedTurns,
    composerReasoningEffort,
    contextCompacted,
    contextEpoch,
    contextEpochReason,
    contextLimit,
    contextRemainingTokens,
    contextSourceUpdates,
    contextStatus,
    contextUsedTokens,
    conversationVisibleTokens,
    creatingWorkspace,
    defaultAgentMode,
    dockedApprovalBusy,
    draftTokens,
    fileDiffs,
    handleActivateVersion,
    handleAddReviewComment,
    handleCopyConversationLink,
    handleDismissCheckpoint,
    handleFork,
    handleLoadOlderHistory,
    handlePromptSelect,
    handleRegenerate,
    handleResumeCheckpoint,
    handleSaveEdit,
    handoffModalOpen,
    hasMoreHistory,
    isConversationSwitching,
    latestAssistant,
    latestAssistantContent,
    linkConversationId,
    liveContextUsedTokens,
    liveSafeRemainingTokens,
    liveSessionOutputTokens,
    liveSessionTotalTokens,
    liveTokensPerSecond,
    maxOutputTokens,
    openArtifactFromChip,
    openFileDiff,
    openPreviewTab,
    openSidePanel,
    operationalSummaryConversationId,
    pagedRenderableMessages,
    pendingApprovalPrompt,
    pendingQuestionPrompt,
    pendingUserQuestion,
    planModeActive,
    promptCacheStatus,
    promptHistory,
    providerTurnUsage,
    providerUsage,
    providerUsageRoundCount,
    providerUsageScope,
    recoveryClaim,
    removeWorkspace,
    renderableMessages,
    requestInputTokens,
    requestInputTokensSource,
    requestOutputTokens,
    requestOutputTokensSource,
    requestedFileDiff,
    requestedPreview,
    reservedOutputTokens,
    retryableFailedRequestIds,
    retryingFailedRequestId,
    revertTargetMessageId,
    reviewComments,
    runtimeActivity,
    safeRemainingTokens,
    sandboxEffectiveMode,
    sandboxMode,
    sandboxModeLimitReason,
    sandboxModeLimited,
    selectedConversationLoadFailed,
    sessionInputTokens,
    sessionOutputTokens,
    sessionStats,
    sessionTotalTokens,
    setAgentTreeOpen,
    setDockedApprovalBusy,
    setHandoffModalOpen,
    setPlanMode,
    setRevertTargetMessageId,
    setReviewComments,
    setSidePanelOpen,
    setSidePanelShell,
    setSidePanelStartTerminal,
    setSidePanelTab,
    setWorkspaceFor,
    setWorkspaces,
    showActiveResponseControls,
    sidePanelOpen,
    sidePanelShell,
    sidePanelStartTerminal,
    sidePanelTab,
    startNewChat,
    stopStreaming,
    systemContextTokens,
    taskProgress,
    tokenCategorySource,
    toolCallRecoveryRetries,
    toolCallRequired,
    toolCallingSupported,
    toolChoiceHistory,
    toolRequirementSatisfied,
    toolResultTokens,
    toolSchemaNames,
    toolSchemaTokens,
    uncachedInputTokens,
    userVisibleInputTokens,
    userVisibleOutputTokens,
    visibleOutputTokens,
    workspace,
    workspaceTree,
    workspaces,
  };
}
