"use client";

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
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import toast from "react-hot-toast";
import { usePathname } from "next/navigation";
import { useAuth } from "@/app/context/AuthContext";
import { hasAdminRole } from "@/lib/auth/roles";

import {
  Briefcase,
  FileCode,
  GitBranch,
  HeartPulse,
  History,
  Package,
  Users,
  X,
  Maximize2,
  Minimize2,
} from "lucide-react";
import ChatSidebar from "@/app/components/dashboard/ChatSidebar";
import DeepSpaceJobsPanel from "./panels/DeepSpaceJobsPanel";
import DeepSpaceAgentTeamPanel from "./panels/DeepSpaceAgentTeamPanel";
import DeepSpaceWorkflowEditor from "./workspace/DeepSpaceWorkflowEditor";
import { WorkflowsTab, TrajectoryTab, DeliverablesTab } from "./panels/DeepSpaceSidePanel";
import { fetchWithAuth } from "@/lib/api";
import { connectMarketplaceEntry, getMCPServer } from "@/lib/domain/mcp-api";
import {
  chooseModel,
  letDeepSpaceChoose,
  readConversationModel,
} from "../_lib/streaming/model-selection";
import { useRealtimeEvents } from "@/lib/domain/realtime";
import { saveMCPActiveContext } from "@/lib/domain/mcp-context";
import {
  listProviders,
  listProviderModels,
  refreshProviderModels,
  getModelReasoningCapabilities,
  listAssignments,
  createAssignment,
  updateAssignment,
} from "@/lib/domain/providers-api";
import type { ProviderConfig, ModelReasoningCapabilities } from "@/lib/domain/providers-api";

import { useDeepSpaceStream } from "../_hooks/useDeepSpaceStream";
import { useDeepSpaceThreadAutoFollow } from "../_hooks/useDeepSpaceThreadAutoFollow";
import {
  findPendingApprovalPrompt,
  findPendingUserQuestion,
  findPendingUserQuestionPrompt,
  initialDeepSpaceThreadState,
  deepSpaceThreadReducer,
  parseTimestampMs,
} from "../_lib/deepspace-thread";
import {
  isValidReasoningEffort,
  normalizeReasoningEffortForModel,
  shouldRefreshModelMetadata,
} from "../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../_lib/api/queue-api";
import type { ReasoningEffort } from "../_lib/streaming/reasoning-options";
import type {
  AgentStep,
  DeepSpaceHistoryMessage,
  DeepSpaceHistoryVersion,
  DeepSpaceStreamEvent,
  StructuredBlock,
} from "../_lib/streaming/deepspace-stream";
import type {
  GalleryAssetRef,
  GalleryAssetRetention,
} from "../../query/_components/blocks/GalleryBlock";
import {
  calculateLiveTokensPerSecond,
  estimateLiveOutputTokens,
  mergeOutputTokenEstimate,
} from "../_lib/streaming/live-token-metrics";

import DeepSpaceComposer, { type DeepSpaceRuntimePhase } from "./composer/DeepSpaceComposer";
import type { DeepSpaceAgentNotePreview } from "./workspace/DeepSpaceEditor";
import DeepSpaceThread from "./DeepSpaceThread";
import DeepSpaceApprovalCard from "./cards/DeepSpaceApprovalCard";
import DeepSpaceQuestionCard, {
  type MCPConnectionPromptOption,
} from "./cards/DeepSpaceQuestionCard";
import DeepSpaceAgentTree from "./workspace/DeepSpaceAgentTree";
import DeepSpaceSidePanel, { type DeepSpaceSidePanelTab } from "./panels/DeepSpaceSidePanel";
import {
  listWorkspaceTree,
  type TerminalShell,
  type WorkspaceEntry,
} from "../_lib/workspace/workspace-panel-api";
import { normalizeWorkspaceFilePath } from "../_lib/workspace/workspace-wrap-files";
import {
  listAgentModes,
  readConversationAgentMode,
  writeConversationAgentMode,
  subscribeDefaultPresetChanged,
} from "../_lib/api/agent-mode-api";
import type { AgentMode } from "../_lib/api/agent-mode-api";
import {
  createWorkspace,
  deleteWorkspace,
  listWorkspaces,
  readConversationWorkspace,
  writeConversationWorkspace,
} from "../_lib/workspace/workspace-api";
import type { Workspace } from "../_lib/workspace/workspace-api";
import DeepSpaceScrollTracker from "./workspace/DeepSpaceScrollTracker";
import {
  DeepSpaceOperationalSummaryContent,
  type OperationalSummary,
} from "./workspace/DeepSpaceOperationalSummary";
import DeepSpaceGoalBar, {
  firstRealConversationId,
  isRealConversationId,
} from "./workspace/DeepSpaceGoalBar";
import { forkConversation } from "../_lib/api/conversation-api";
import DeepSpaceRevertModal from "./cards/DeepSpaceRevertModal";
import DeepSpaceHandoffModal from "./cards/DeepSpaceHandoffModal";
import {
  formatReviewCommentsPrompt,
  type LineReviewComment,
} from "../_lib/modules/review-comments";
import {
  dismissRecoveryState,
  getRecoveryState,
  type ExecutionClaimCheckpoint,
} from "../_lib/api/recovery-api";

// Deep links name a conversation with this query parameter. The DeepSpace
// page reads the same name when it opens a conversation from a link.
import {
  CONVERSATION_LINK_PARAM,
  COPY_LINK_FEEDBACK_MS,
  SCROLL_TO_LATEST_SHOW_THRESHOLD_PX,
  SCROLL_TO_LATEST_HIDE_THRESHOLD_PX,
  LinkCopyStatus,
  buildConversationLink,
  resolveConversationPath,
  writeConversationLinkToClipboard,
  selectConversationLinkForManualCopy,
  customProviderReasoningOptions,
  STOP_RECONCILIATION_GRACE_MS,
  readPartialJsonStringValue,
  readWritePreview,
  DeepSpaceChatClientProps,
  QueuedTurn,
  EditingQueuedTurn,
  QueueState,
  ProviderOperationalSummary,
  isNonNegativeInteger,
  isFailureRate,
  isLatency,
  normalizedPercentiles,
  isProviderOperationalSummary,
  parseOperationalSummary,
  EMPTY_PROMPTS,
} from "./chat-client/chat-client-shared";
import { useChatClientSetup } from "./chat-client/useChatClientSetup";
import { useChatClientActions } from "./chat-client/useChatClientActions";
import { useChatClientLifecycle } from "./chat-client/useChatClientLifecycle";

export default function DeepSpaceChatClient({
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
  const chatSetup = useChatClientSetup({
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
  });
  const chatActions = useChatClientActions(chatSetup);
  const chatLifecycle = useChatClientLifecycle(chatSetup, chatActions);
  const {
    activeAppOverlay,
    activeConversationId,
    activeConversationIdRef,
    availableModels,
    changeModelSelectionMode,
    currentConversationIdRef,
    dispatch,
    editingQueuedTurn,
    effectiveModelName,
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
    historyOpen,
    historyRequestVersionRef,
    isStopping,
    linkCopyStatus,
    modelSelectionMode,
    operationalSummary,
    overlayMaximized,
    overlayPortalReady,
    query,
    queueAction,
    queueRequestVersionRef,
    queueState,
    queuedTurns,
    reasoningEffort,
    scrollContainerRef,
    scrollToLatest,
    selectedConversationIdRef,
    selectedModel,
    selectedProviderOverride,
    setActiveAppOverlay,
    setHistoryOpen,
    setOverlayMaximized,
    setQuery,
    setReasoningEffort,
    showScrollToLatest,
    state,
    threadScrollMetrics,
    unavailableConversationIdsRef,
    user,
  } = chatSetup;
  const {
    approvePlan,
    cancelMCPQuestion,
    cancelQueuedTurn,
    cancelQueuedTurnEdit,
    connectMCPFromQuestion,
    enqueueTurn,
    loadConversation,
    requestPlanChanges,
    resolveMCPApproval,
    resumeQueue,
    retryFailedTurn,
    saveQueuedTurnEdit,
    startQueuedTurnEdit,
    steerQueuedTurn,
    stopMCPQuestionTask,
    submitQuery,
    submitUserQuestionAnswer,
  } = chatActions;
  const {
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
  } = chatLifecycle;

  return (
    <div className="relative flex h-full min-h-0 w-full overflow-hidden bg-transparent">
      <div className="relative min-w-0 flex-1 overflow-hidden bg-transparent">
        <div className="flex h-full min-h-0 min-w-0 flex-col bg-transparent">
          <DeepSpaceScrollTracker
            messages={renderableMessages}
            scrollContainerRef={scrollContainerRef}
            onInsertActiveAnswer={onInsertLatestAnswer}
            disabled={isConversationSwitching}
          />

          <div
            ref={scrollContainerRef}
            onScroll={handleUserScroll}
            onScrollCapture={handleScrollCapture}
            onWheel={handleWheel}
            onTouchStart={handleTouchStart}
            onTouchMove={handleTouchMove}
            onTouchEnd={handleTouchEnd}
            aria-busy={isConversationSwitching}
            style={{ overflowAnchor: "none" }}
            className={`custom-scrollbar scrollbar-hide min-h-0 flex-1 overflow-x-hidden overflow-y-auto pr-12 pl-3 ${
              isMobileStacked ? "pb-24 sm:pr-12 sm:pl-4" : "sm:pr-12 sm:pl-4"
            }`}
          >
            {/* Top Bar: sits inline naturally at top, pins automatically when scrolled (solid, non-transparent) */}
            {(activeConversationId ?? state.currentConversationId) && !isConversationSwitching && (
              <div className="bg-surface-0 border-border-subtle/50 pointer-events-none sticky top-0 z-20 -mr-12 mb-2 -ml-3 rounded-xl border-b pt-2.5 pr-12 pb-2 pl-3 shadow-xs transition-colors sm:-ml-4 sm:pl-4 dark:bg-[#0b0f0c]">
                <div className="pointer-events-auto mx-auto flex w-full max-w-5xl flex-col gap-1.5 px-2 sm:px-0">
                  <div className="flex w-full flex-wrap items-center justify-start gap-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        setActiveAppOverlay((prev) => (prev === "agent-team" ? null : "agent-team"))
                      }
                      className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                        activeAppOverlay === "agent-team"
                          ? "border-primary/60 bg-primary/20 text-primary shadow-xs"
                          : "border-border-subtle bg-surface-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground dark:bg-[#131c16] dark:hover:bg-[#1a271f]"
                      }`}
                    >
                      <Users size={12} className="shrink-0" />
                      <span>Agent Team</span>
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setActiveAppOverlay((prev) => (prev === "jobs" ? null : "jobs"))
                      }
                      className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                        activeAppOverlay === "jobs"
                          ? "border-primary/60 bg-primary/20 text-primary shadow-xs"
                          : "border-border-subtle bg-surface-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground dark:bg-[#131c16] dark:hover:bg-[#1a271f]"
                      }`}
                    >
                      <Briefcase size={12} className="shrink-0" />
                      <span>Jobs</span>
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setActiveAppOverlay((prev) => (prev === "workflows" ? null : "workflows"))
                      }
                      className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                        activeAppOverlay === "workflows"
                          ? "border-primary/60 bg-primary/20 text-primary shadow-xs"
                          : "border-border-subtle bg-surface-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground dark:bg-[#131c16] dark:hover:bg-[#1a271f]"
                      }`}
                    >
                      <GitBranch size={12} className="shrink-0" />
                      <span>Workflows</span>
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setActiveAppOverlay((prev) =>
                          prev === "workflow-editor" ? null : "workflow-editor",
                        )
                      }
                      className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                        activeAppOverlay === "workflow-editor"
                          ? "border-primary/60 bg-primary/20 text-primary shadow-xs"
                          : "border-border-subtle bg-surface-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground dark:bg-[#131c16] dark:hover:bg-[#1a271f]"
                      }`}
                    >
                      <FileCode size={12} className="shrink-0" />
                      <span>Workflow Editor</span>
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setActiveAppOverlay((prev) => (prev === "trajectory" ? null : "trajectory"))
                      }
                      className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                        activeAppOverlay === "trajectory"
                          ? "border-primary/60 bg-primary/20 text-primary shadow-xs"
                          : "border-border-subtle bg-surface-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground dark:bg-[#131c16] dark:hover:bg-[#1a271f]"
                      }`}
                    >
                      <History size={12} className="shrink-0" />
                      <span>Trajectory</span>
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setActiveAppOverlay((prev) =>
                          prev === "deliverables" ? null : "deliverables",
                        )
                      }
                      className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                        activeAppOverlay === "deliverables"
                          ? "border-primary/60 bg-primary/20 text-primary shadow-xs"
                          : "border-border-subtle bg-surface-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground dark:bg-[#131c16] dark:hover:bg-[#1a271f]"
                      }`}
                    >
                      <Package size={12} className="shrink-0" />
                      <span>Deliverables</span>
                    </button>
                    {operationalSummary && !isConversationSwitching && (
                      <button
                        type="button"
                        onClick={() =>
                          setActiveAppOverlay((prev) => (prev === "health" ? null : "health"))
                        }
                        className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                          activeAppOverlay === "health"
                            ? "border-primary/60 bg-primary/20 text-primary shadow-xs"
                            : "border-border-subtle bg-surface-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground dark:bg-[#131c16] dark:hover:bg-[#1a271f]"
                        }`}
                      >
                        <HeartPulse size={12} className="shrink-0" />
                        <span>Provider health</span>
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}

            {isConversationSwitching ? (
              <div
                className="sticky top-2 z-30 mx-auto mb-3 flex w-fit max-w-[min(36rem,100%)] items-center gap-3 rounded-xl border border-cyan-200/70 bg-white/95 px-4 py-2 text-sm text-slate-700 shadow-lg dark:border-cyan-900 dark:bg-slate-950/95 dark:text-slate-200"
                role={selectedConversationLoadFailed ? "alert" : "status"}
              >
                {selectedConversationLoadFailed ? (
                  <>
                    <span>Could not load this conversation. Your other chats are still saved.</span>
                    <button
                      type="button"
                      className="shrink-0 font-semibold text-cyan-800 underline underline-offset-2 dark:text-cyan-200"
                      onClick={() => {
                        if (activeConversationId) void loadConversation(activeConversationId);
                      }}
                    >
                      Try again
                    </button>
                  </>
                ) : (
                  <span className="flex items-center gap-3">
                    <AverQelLoader size={40} className="text-primary" aria-hidden="true" />
                    <span>Loading selected conversation…</span>
                  </span>
                )}
              </div>
            ) : null}
            <div
              aria-hidden={isConversationSwitching}
              inert={isConversationSwitching}
              className={`transition-opacity duration-200 ${isConversationSwitching ? "pointer-events-none opacity-45" : "opacity-100"}`}
            >
              <DeepSpaceThread
                messages={pagedRenderableMessages}
                conversationId={activeConversationId ?? state.currentConversationId}
                hasMoreHistory={hasMoreHistory}
                onLoadOlderHistory={handleLoadOlderHistory}
                emptyPrompts={EMPTY_PROMPTS}
                userName={user?.display_name?.trim() || user?.email}
                queuedAssistantId={activeRequestIsQueued ? state.activeAssistantId : null}
                retryableRequestIds={retryableFailedRequestIds}
                retryingRequestId={retryingFailedRequestId}
                retryActionDisabled={queueAction !== null}
                scrollMetrics={threadScrollMetrics}
                onPromptSelect={handlePromptSelect}
                canOpenWorkspace={Boolean(activeConversationId)}
                onOpenWorkspaceFiles={() => openSidePanel("files")}
                onOpenWorkspaceFile={(path) => openFileDiff(path, false)}
                onOpenArtifact={(artifact) => void openArtifactFromChip(artifact)}
                onOpenFileDiff={openFileDiff}
                onOpenPreview={openPreviewTab}
                workspaceEntries={workspaceTree?.entries}
                workspaceRoot={workspaceTree?.root ?? workspace?.path ?? null}
                onOpenTerminal={(shell) => {
                  setSidePanelShell(shell);
                  setSidePanelStartTerminal(true);
                  openSidePanel("terminal");
                }}
                onOpenBrowser={() => openSidePanel("browser")}
                onInsertLatestAnswer={() => {
                  if (latestAssistantContent) {
                    onInsertLatestAnswer?.(latestAssistantContent);
                  }
                }}
                onRegenerate={handleRegenerate}
                onStartEdit={(id) => dispatch({ type: "start_edit", messageId: id })}
                onCancelEdit={(id) => dispatch({ type: "cancel_edit", messageId: id })}
                onUpdateDraft={(id, content) =>
                  dispatch({ type: "update_draft", messageId: id, content })
                }
                onSaveEdit={handleSaveEdit}
                onActivateVersion={handleActivateVersion}
                onResolveApproval={async (id, decision, options) => {
                  if (options?.enableFullAccessSession) {
                    await changeSandboxMode("danger-full-access");
                  }
                  await resolveMCPApproval(id, decision);
                }}
                onSubmitUserQuestion={submitUserQuestionAnswer}
                renderPendingPromptsInline={false}
                onConnectMCP={connectMCPFromQuestion}
                onCancelMCP={cancelMCPQuestion}
                onStopMCPTask={stopMCPQuestionTask}
                onApprovePlan={approvePlan}
                onRequestPlanChanges={requestPlanChanges}
                onRetryFailedTurn={retryFailedTurn}
                onVisualBlockChange={handleVisualBlockChange}
                onSaveVisualArtifact={onSaveVisualArtifact}
                onImportGalleryAsset={handleImportGalleryAsset}
                onRetainGalleryAsset={handleRetainGalleryAsset}
                onFork={handleFork}
                onRevert={(messageId) => setRevertTargetMessageId(messageId)}
              />
            </div>
          </div>

          <div
            aria-busy={isConversationSwitching}
            aria-hidden={isConversationSwitching}
            inert={isConversationSwitching}
            className={`flex w-full shrink-0 flex-col items-center transition-opacity duration-200 ${isConversationSwitching ? "pointer-events-none opacity-45" : "opacity-100"}`}
          >
            <DeepSpaceGoalBar
              conversationId={activeConversationId ?? state.currentConversationId}
            />
            <DeepSpaceComposer
              showScrollToLatest={showScrollToLatest && !isConversationSwitching}
              onScrollToLatest={scrollToLatest}
              conversationId={activeConversationId ?? state.currentConversationId}
              promptHistory={promptHistory}
              query={query}
              isStreaming={state.isStreaming && !pendingUserQuestion}
              showActiveResponseControls={showActiveResponseControls}
              modelName={effectiveModelName}
              selectedProviderId={selectedProviderOverride ?? selectedModel?.providerId}
              onQueryChange={setQuery}
              editingQueuedTurnId={editingQueuedTurn?.clientRequestId ?? null}
              onEditQueuedTurn={startQueuedTurnEdit}
              onCancelQueueEdit={cancelQueuedTurnEdit}
              onSaveQueueEdit={saveQueuedTurnEdit}
              onSubmit={(attachmentFileIds) => {
                if (reviewComments.length > 0) {
                  const combined = formatReviewCommentsPrompt(reviewComments, query);
                  setReviewComments([]);
                  void submitQuery(combined, undefined, attachmentFileIds);
                  return;
                }
                void submitQuery(undefined, undefined, attachmentFileIds);
              }}
              onStop={stopStreaming}
              stopping={isStopping}
              taskProgress={taskProgress}
              planModeActive={planModeActive}
              onPlanModeChange={(active) => void setPlanMode(active)}
              sandboxMode={sandboxMode}
              sandboxEffectiveMode={sandboxEffectiveMode}
              sandboxModeLimited={sandboxModeLimited}
              sandboxModeLimitReason={sandboxModeLimitReason}
              onSandboxModeChange={(mode) => void changeSandboxMode(mode)}
              agentModes={agentModes}
              agentMode={agentMode}
              defaultAgentMode={defaultAgentMode}
              onAgentModeChange={(mode) => void changeAgentMode(mode)}
              workspaces={workspaces}
              workspace={workspace}
              onWorkspaceChange={
                workspaces.length > 0 ? (id) => void changeWorkspace(id) : undefined
              }
              onCreateWorkspace={(name, path) => void addWorkspace(name, path)}
              onDeleteWorkspace={(id) => void removeWorkspace(id)}
              creatingWorkspace={creatingWorkspace}
              agentTreeOpen={agentTreeOpen}
              onAgentTreeToggle={() => setAgentTreeOpen((open) => !open)}
              sidePanelOpen={sidePanelOpen}
              dockedPrompt={
                pendingApprovalPrompt ? (
                  <DeepSpaceApprovalCard
                    key={pendingApprovalPrompt.approvalId}
                    approvalId={pendingApprovalPrompt.approvalId}
                    toolName={pendingApprovalPrompt.toolName}
                    data={pendingApprovalPrompt.data}
                    busy={dockedApprovalBusy}
                    className="deepspace-approval-card relative overflow-hidden rounded-2xl border border-slate-200/90 bg-white/95 shadow-[0_12px_32px_-20px_rgba(15,23,42,0.28)] backdrop-blur-md dark:border-white/10 dark:bg-[#17181b]/95 dark:shadow-[0_18px_44px_-22px_rgba(0,0,0,0.85)]"
                    onResolve={async (id, decision, options) => {
                      setDockedApprovalBusy(true);
                      try {
                        if (options?.enableFullAccessSession) {
                          await changeSandboxMode("danger-full-access");
                        }
                        await resolveMCPApproval(id, decision);
                      } finally {
                        setDockedApprovalBusy(false);
                      }
                    }}
                  />
                ) : pendingQuestionPrompt ? (
                  <DeepSpaceQuestionCard
                    key={pendingQuestionPrompt.questionId}
                    question={pendingQuestionPrompt.question}
                    options={pendingQuestionPrompt.options}
                    questions={pendingQuestionPrompt.questions}
                    onSubmit={submitUserQuestionAnswer}
                    mcpConnectionOptions={pendingQuestionPrompt.mcpConnectionOptions}
                    onConnectMcp={(option) =>
                      connectMCPFromQuestion(pendingQuestionPrompt.questionId, option)
                    }
                    onCancelMcp={() => cancelMCPQuestion(pendingQuestionPrompt.questionId)}
                    onStopTask={() => stopMCPQuestionTask(pendingQuestionPrompt.questionId)}
                    className="deepspace-question-card relative w-full overflow-hidden rounded-2xl border border-cyan-500/25 bg-[linear-gradient(155deg,rgba(15,23,32,0.98),rgba(10,16,23,0.99))] p-5 shadow-[0_16px_48px_-16px_rgba(0,0,0,0.85),0_0_32px_-8px_rgba(6,182,212,0.12)] backdrop-blur-xl sm:p-6"
                  />
                ) : null
              }
              modelSelectionMode={modelSelectionMode}
              onModelSelectionModeChange={(mode) => void changeModelSelectionMode(mode)}
              onSteer={() => void enqueueTurn(query, true)}
              queuedTurns={composerQueuedTurns}
              queuePaused={queueState.paused}
              queueAction={queueAction}
              onCancelQueuedTurn={(requestId) => void cancelQueuedTurn(requestId)}
              onSteerQueuedTurn={(requestId) => void steerQueuedTurn(requestId)}
              onResumeQueue={() => void resumeQueue()}
              onRetryFailedTurn={(requestId) => void retryFailedTurn(requestId)}
              resumableCheckpoint={
                recoveryClaim
                  ? {
                      turnNumber: recoveryClaim.turn_number,
                      roundIndex: recoveryClaim.round_index,
                      lastTool: recoveryClaim.last_tool,
                      reason: recoveryClaim.reason,
                    }
                  : null
              }
              onResumeCheckpoint={handleResumeCheckpoint}
              onDismissCheckpoint={handleDismissCheckpoint}
              onOpenHandoff={() => setHandoffModalOpen(true)}
              reviewComments={reviewComments}
              onRemoveReviewComment={(id) =>
                setReviewComments((prev) => prev.filter((item) => item.id !== id))
              }
              onClearReviewComments={() => setReviewComments([])}
              changedFiles={changedFiles}
              onOpenFileDiff={openFileDiff}
              availableModels={availableModels}
              onModelSelect={handleModelSelect}
              reasoningEffort={composerReasoningEffort}
              onReasoningEffortChange={setReasoningEffort}
              contextUsedTokens={liveContextUsedTokens}
              contextLimit={contextLimit}
              contextRemainingTokens={contextRemainingTokens}
              safeRemainingTokens={liveSafeRemainingTokens}
              sessionInputTokens={sessionInputTokens}
              sessionOutputTokens={liveSessionOutputTokens}
              sessionTotalTokens={liveSessionTotalTokens}
              requestInputTokens={requestInputTokens}
              requestOutputTokens={requestOutputTokens}
              requestInputTokensSource={requestInputTokensSource}
              requestOutputTokensSource={requestOutputTokensSource}
              liveTokensPerSecond={liveTokensPerSecond}
              reservedOutputTokens={reservedOutputTokens}
              maxOutputTokens={maxOutputTokens}
              contextStatus={contextStatus}
              contextCompacted={contextCompacted}
              contextEpoch={contextEpoch}
              contextEpochReason={contextEpochReason}
              contextSourceUpdates={contextSourceUpdates}
              userVisibleInputTokens={userVisibleInputTokens + draftTokens}
              userVisibleOutputTokens={Math.max(userVisibleOutputTokens, visibleOutputTokens)}
              conversationVisibleTokens={Math.max(
                conversationVisibleTokens,
                conversationVisibleTokens + draftTokens + visibleOutputTokens,
              )}
              promptCacheMode={latestAssistant?.metrics?.promptCacheMode ?? null}
              promptCacheEligible={latestAssistant?.metrics?.promptCacheEligible ?? false}
              promptCacheStatus={promptCacheStatus}
              systemContextTokens={systemContextTokens}
              toolSchemaTokens={toolSchemaTokens}
              toolResultTokens={toolResultTokens}
              toolCallRequired={toolCallRequired}
              toolCallingSupported={toolCallingSupported}
              toolRequirementSatisfied={toolRequirementSatisfied}
              toolCallRecoveryRetries={toolCallRecoveryRetries}
              toolSchemaNames={toolSchemaNames}
              toolChoiceHistory={toolChoiceHistory}
              adaptiveHistoryBudgetTokens={adaptiveHistoryBudgetTokens}
              adaptiveToolResultBudgetTokens={adaptiveToolResultBudgetTokens}
              uncachedInputTokens={uncachedInputTokens}
              providerUsage={providerUsage}
              providerUsageScope={providerUsageScope}
              providerUsageRoundCount={providerUsageRoundCount}
              providerTurnUsage={providerTurnUsage}
              sessionStats={sessionStats}
              tokenCategorySource={tokenCategorySource}
              runtimePhase={runtimeActivity.phase}
              activeToolName={runtimeActivity.activeToolName}
              hasRuntimeError={runtimeActivity.hasError}
            />
          </div>
        </div>
      </div>

      {overlayPortalReady && typeof document !== "undefined"
        ? createPortal(
            <AnimatePresence>
              {historyOpen && (
                <>
                  <motion.div
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    onClick={() => setHistoryOpen(false)}
                    className="fixed inset-0 z-[100] bg-black/35 backdrop-blur-[1.5px]"
                  />
                  <motion.div
                    initial={{ x: 420, opacity: 0 }}
                    animate={{ x: 0, opacity: 1 }}
                    exit={{ x: 420, opacity: 0 }}
                    transition={{ type: "spring", damping: 25, stiffness: 200 }}
                    data-testid="deepspace-history-drawer"
                    style={{
                      top: "calc(var(--averqel-desktop-chrome-height, 0px) + 1rem)",
                    }}
                    className="fixed right-4 bottom-4 z-[110] flex w-[280px] max-w-[calc(100vw-2rem)] min-w-0 overflow-hidden rounded-[2rem] border border-slate-200/90 bg-white/95 shadow-2xl backdrop-blur-2xl sm:w-[320px] dark:border-white/10 dark:bg-[#0b120e]/88"
                  >
                    <ChatSidebar
                      endpointBase="/deepspace/chats"
                      enableArchived
                      enableRetentionControls
                      enableWorkspaceGroups
                      isTenantAdmin={hasAdminRole(user?.roles)}
                      variant="floating"
                      currentConversationId={state.currentConversationId}
                      onConversationRenamed={onConversationRenamed}
                      onConversationsDeleted={(deletedIds) => {
                        for (const id of deletedIds) {
                          unavailableConversationIdsRef.current.add(id);
                        }
                        if (
                          (selectedConversationIdRef.current &&
                            deletedIds.includes(selectedConversationIdRef.current)) ||
                          (activeConversationIdRef.current &&
                            deletedIds.includes(activeConversationIdRef.current))
                        ) {
                          historyRequestVersionRef.current += 1;
                          queueRequestVersionRef.current += 1;
                          selectedConversationIdRef.current = null;
                          activeConversationIdRef.current = null;
                          currentConversationIdRef.current = null;
                        }
                      }}
                      onSelectConversation={(id) => {
                        onSelectNote?.(id);
                        setHistoryOpen(false);
                      }}
                      onNewChat={() => {
                        startNewChat();
                        setHistoryOpen(false);
                      }}
                      onClose={() => setHistoryOpen(false)}
                    >
                      <div className="space-y-2">
                        <button
                          type="button"
                          onClick={() => void handleCopyConversationLink()}
                          disabled={!linkConversationId}
                          title="Copy link to this conversation"
                          className="dark:text-foreground/70 dark:hover:text-foreground inline-flex w-full items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-100 hover:text-slate-950 disabled:opacity-50 dark:border-white/10 dark:bg-white/5"
                        >
                          Copy link
                        </button>
                        <p
                          role="status"
                          className="text-foreground/60 min-h-4 text-center text-[11px] font-medium"
                        >
                          {linkCopyStatus === "copied"
                            ? "Link copied"
                            : linkCopyStatus === "selected"
                              ? "Press Ctrl+C to copy the selected link."
                              : ""}
                        </p>
                      </div>
                    </ChatSidebar>
                  </motion.div>
                </>
              )}
            </AnimatePresence>,
            document.body,
          )
        : null}
      {overlayPortalReady && typeof document !== "undefined"
        ? createPortal(
            <AnimatePresence>
              {agentTreeOpen &&
              !isConversationSwitching &&
              (activeConversationId ?? state.currentConversationId) ? (
                <div
                  className="pointer-events-none fixed inset-x-0 z-[115] flex justify-center px-3 sm:px-6"
                  style={{
                    top: "calc(var(--averqel-desktop-chrome-height, 0px) + 4rem)",
                  }}
                >
                  <motion.div
                    initial={{ opacity: 0, y: -10, scale: 0.98 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, y: -8, scale: 0.98 }}
                    transition={{ duration: 0.16, ease: "easeOut" }}
                    role="region"
                    aria-label="Agent tree overlay"
                    data-testid="deepspace-agent-tree-overlay"
                    className="pointer-events-auto w-full max-w-4xl overflow-y-auto"
                    style={{
                      maxHeight: "calc(100dvh - var(--averqel-desktop-chrome-height, 0px) - 5rem)",
                    }}
                  >
                    <DeepSpaceAgentTree
                      conversationId={activeConversationId ?? state.currentConversationId}
                      open={agentTreeOpen}
                      onClose={() => setAgentTreeOpen(false)}
                    />
                  </motion.div>
                </div>
              ) : null}
            </AnimatePresence>,
            document.body,
          )
        : null}
      <DeepSpaceSidePanel
        conversationId={activeConversationId}
        workspace={workspace}
        open={sidePanelOpen}
        onClose={() => {
          setSidePanelOpen(false);
          setSidePanelStartTerminal(false);
        }}
        tab={sidePanelTab}
        onTabChange={setSidePanelTab}
        terminalShell={sidePanelShell}
        startTerminal={sidePanelStartTerminal}
        fileDiffs={fileDiffs}
        requestedFileDiff={requestedFileDiff}
        requestedPreview={requestedPreview}
        onVisualBlockChange={handleVisualBlockChange}
        onSaveVisualArtifact={onSaveVisualArtifact}
        reviewComments={reviewComments}
        onAddReviewComment={handleAddReviewComment}
      />

      {overlayPortalReady && typeof document !== "undefined"
        ? createPortal(
            <AnimatePresence>
              {activeAppOverlay && (
                <div
                  data-testid="deepspace-app-overlay-root"
                  className="fixed inset-0 z-[120] flex min-h-0 min-w-0 items-center justify-center overflow-auto p-3 sm:p-6"
                >
                  <motion.div
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.15 }}
                    onClick={() => setActiveAppOverlay(null)}
                    className="fixed inset-0 bg-black/60 will-change-[opacity]"
                    aria-hidden="true"
                  />
                  <motion.div
                    initial={{ opacity: 0, scale: 0.98 }}
                    animate={{ opacity: 1, scale: 1 }}
                    exit={{ opacity: 0, scale: 0.98 }}
                    transition={{ duration: 0.15, ease: "easeOut" }}
                    role="dialog"
                    aria-modal="true"
                    aria-label={
                      activeAppOverlay === "agent-team"
                        ? "Agent Team"
                        : activeAppOverlay === "jobs"
                          ? "Jobs"
                          : activeAppOverlay === "workflows"
                            ? "Workflows"
                            : activeAppOverlay === "trajectory"
                              ? "Trajectory"
                              : activeAppOverlay === "health"
                                ? "Provider Health"
                                : "Deliverables"
                    }
                    className={`border-border-subtle/80 bg-surface-0 relative flex min-h-0 w-full min-w-0 transform-gpu flex-col overflow-hidden rounded-2xl border shadow-2xl ring-1 ring-black/[0.06] transition-all duration-200 will-change-transform dark:bg-neutral-950 dark:ring-white/[0.08] ${
                      overlayMaximized
                        ? "h-[94vh] max-h-[94vh] max-w-[96vw]"
                        : activeAppOverlay === "trajectory"
                          ? "h-[min(88vh,54rem)] max-h-[calc(100dvh-1.5rem)] max-w-6xl"
                          : "h-[min(84vh,50rem)] max-h-[calc(100dvh-1.5rem)] max-w-5xl"
                    }`}
                  >
                    <div className="border-border-subtle/80 bg-surface-1/80 flex min-w-0 shrink-0 items-center justify-between gap-3 border-b px-4 py-3 backdrop-blur-xs dark:bg-neutral-900/80">
                      <div className="flex min-w-0 items-center gap-2.5">
                        {activeAppOverlay === "agent-team" && (
                          <>
                            <div className="bg-primary/15 text-primary border-primary/25 rounded-xl border p-2 shadow-2xs">
                              <Users size={16} />
                            </div>
                            <div>
                              <h2 className="text-foreground text-sm font-semibold">Agent Team</h2>
                              <p className="text-muted-foreground text-[11px]">
                                Members, delegated children, messages, and shared tasks
                              </p>
                            </div>
                          </>
                        )}
                        {activeAppOverlay === "jobs" && (
                          <>
                            <div className="bg-primary/15 text-primary border-primary/25 rounded-xl border p-2 shadow-2xs">
                              <Briefcase size={16} />
                            </div>
                            <div>
                              <h2 className="text-foreground text-sm font-semibold">Jobs</h2>
                              <p className="text-muted-foreground text-[11px]">
                                Background jobs and batch executions
                              </p>
                            </div>
                          </>
                        )}
                        {activeAppOverlay === "workflows" && (
                          <>
                            <div className="bg-primary/15 text-primary border-primary/25 rounded-xl border p-2 shadow-2xs">
                              <GitBranch size={16} />
                            </div>
                            <div>
                              <h2 className="text-foreground text-sm font-semibold">Workflows</h2>
                              <p className="text-muted-foreground text-[11px]">
                                Automated multi-step workflow runs
                              </p>
                            </div>
                          </>
                        )}
                        {activeAppOverlay === "workflow-editor" && (
                          <>
                            <div className="bg-primary/15 text-primary border-primary/25 rounded-xl border p-2 shadow-2xs">
                              <FileCode size={16} />
                            </div>
                            <div>
                              <h2 className="text-foreground text-sm font-semibold">
                                Workflow Editor
                              </h2>
                              <p className="text-muted-foreground text-[11px]">
                                Create and edit the named workflows in this workspace
                              </p>
                            </div>
                          </>
                        )}
                        {activeAppOverlay === "trajectory" && (
                          <>
                            <div className="bg-primary/15 text-primary border-primary/25 rounded-xl border p-2 shadow-2xs">
                              <History size={16} />
                            </div>
                            <div>
                              <h2 className="text-foreground text-sm font-semibold">Trajectory</h2>
                              <p className="text-muted-foreground text-[11px]">
                                Turn-by-turn timing and tool execution ledger
                              </p>
                            </div>
                          </>
                        )}
                        {activeAppOverlay === "deliverables" && (
                          <>
                            <div className="bg-primary/15 text-primary border-primary/25 rounded-xl border p-2 shadow-2xs">
                              <Package size={16} />
                            </div>
                            <div>
                              <h2 className="text-foreground text-sm font-semibold">
                                Deliverables
                              </h2>
                              <p className="text-muted-foreground text-[11px]">
                                Modified files and declared output artifacts
                              </p>
                            </div>
                          </>
                        )}
                        {activeAppOverlay === "health" && (
                          <>
                            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/15 p-2 text-emerald-700 shadow-2xs dark:text-emerald-300">
                              <HeartPulse size={16} />
                            </div>
                            <div>
                              <h2 className="text-foreground text-sm font-semibold">
                                Provider Health
                              </h2>
                              <p className="text-muted-foreground text-[11px]">
                                Recent account latency and failure rates by provider and model
                              </p>
                            </div>
                          </>
                        )}
                      </div>

                      <div className="flex shrink-0 items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setOverlayMaximized((prev) => !prev)}
                          aria-label={overlayMaximized ? "Restore dialog size" : "Maximize dialog"}
                          title={overlayMaximized ? "Restore" : "Maximize"}
                          className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-xl p-1.5 shadow-2xs transition dark:hover:bg-neutral-800"
                        >
                          {overlayMaximized ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
                        </button>
                        <div className="bg-surface-2/90 text-muted-foreground border-border-subtle/40 hidden items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] sm:inline-flex dark:bg-neutral-800">
                          <span>Press</span>
                          <kbd className="bg-surface-1 border-border-subtle rounded border px-1 py-0.5 font-mono text-[9px] uppercase shadow-2xs dark:bg-neutral-900">
                            Esc
                          </kbd>
                          <span>to close</span>
                        </div>
                        <button
                          type="button"
                          onClick={() => setActiveAppOverlay(null)}
                          aria-label="Close overlay"
                          className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-xl p-1.5 shadow-2xs transition dark:hover:bg-neutral-800"
                        >
                          <X size={16} />
                        </button>
                      </div>
                    </div>

                    <div className="bg-surface-0 flex min-h-0 flex-1 flex-col overflow-hidden p-0 dark:bg-neutral-950">
                      {activeAppOverlay === "agent-team" && (
                        <DeepSpaceAgentTeamPanel
                          conversationId={activeConversationId}
                          onSelectSession={(sessionId) => {
                            setActiveAppOverlay(null);
                            void loadConversation(sessionId);
                          }}
                        />
                      )}
                      {activeAppOverlay === "jobs" && (
                        <DeepSpaceJobsPanel conversationId={activeConversationId} />
                      )}
                      {activeAppOverlay === "workflows" && (
                        <WorkflowsTab conversationId={activeConversationId} />
                      )}
                      {activeAppOverlay === "workflow-editor" && (
                        <DeepSpaceWorkflowEditor conversationId={activeConversationId} />
                      )}
                      {activeAppOverlay === "trajectory" && (
                        <TrajectoryTab conversationId={activeConversationId} />
                      )}
                      {activeAppOverlay === "deliverables" && (
                        <DeliverablesTab conversationId={activeConversationId} />
                      )}
                      {activeAppOverlay === "health" && operationalSummary && (
                        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
                          <DeepSpaceOperationalSummaryContent
                            summary={operationalSummary}
                            conversationId={operationalSummaryConversationId}
                          />
                        </div>
                      )}
                    </div>
                  </motion.div>
                </div>
              )}
            </AnimatePresence>,
            document.body,
          )
        : null}
      {revertTargetMessageId && (activeConversationId ?? state.currentConversationId) ? (
        <DeepSpaceRevertModal
          conversationId={(activeConversationId ?? state.currentConversationId)!}
          messageId={revertTargetMessageId}
          onClose={() => setRevertTargetMessageId(null)}
          onReverted={(result, rewound) => {
            const totalChanged = result.restored_files.length + result.removed_files.length;
            toast.success(
              `Time-machine revert applied (${totalChanged} ${totalChanged === 1 ? "file" : "files"} updated${rewound && result.rewound_messages > 0 ? `, ${result.rewound_messages} messages rewound` : ""}).`,
            );
            const convId = activeConversationId ?? state.currentConversationId;
            if (rewound && convId) {
              void loadConversation(convId);
            }
          }}
          onUndone={(result) => {
            const totalChanged = result.restored_files.length + result.removed_files.length;
            toast.success(
              `Undo revert completed (${totalChanged} ${totalChanged === 1 ? "file" : "files"} restored).`,
            );
          }}
        />
      ) : null}
      {handoffModalOpen && (activeConversationId ?? state.currentConversationId) ? (
        <DeepSpaceHandoffModal
          conversationId={(activeConversationId ?? state.currentConversationId)!}
          workspaces={workspaces}
          activeWorkspaceId={workspace?.id ?? null}
          defaultSummary={(() => {
            const recent = state.messages
              .slice(-4)
              .map((m) => `${m.role === "user" ? "User" : "DeepSpace"}: ${m.content.slice(0, 160)}`)
              .join("\n");
            const filesLine = changedFiles.length
              ? `\nChanged files: ${changedFiles.map((f) => f.path).join(", ")}`
              : "";
            return `${recent}${filesLine}`.trim();
          })()}
          onClose={() => setHandoffModalOpen(false)}
          onCompleted={(result) => {
            toast.success(
              `Session handed off to ${result.workspace_name}${result.branch ? ` (${result.branch})` : ""}.`,
            );
            void listWorkspaces()
              .then((catalogue) => setWorkspaces(catalogue.workspaces))
              .catch(() => undefined);
            void readConversationWorkspace(result.conversation_id)
              .then((current) =>
                setWorkspaceFor({
                  conversationId: result.conversation_id,
                  workspace: current.workspace,
                }),
              )
              .catch(() => undefined);
            void loadConversation(result.conversation_id);
          }}
        />
      ) : null}
    </div>
  );
}
