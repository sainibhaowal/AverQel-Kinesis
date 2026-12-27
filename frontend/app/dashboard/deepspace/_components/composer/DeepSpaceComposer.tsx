"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

/* Local object URLs are short-lived, private composer previews; Next image optimization cannot fetch them. */
/* eslint-disable @next/next/no-img-element */

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  Bot,
  ChevronDown,
  Check,
  CircleHelp,
  ClipboardList,
  Gauge,
  GitBranch,
  Mic,
  ShieldCheck,
  Square,
  Trash2,
  ClipboardPaste,
  Paperclip,
  X,
  File as FileIcon,
  FileArchive,
  FileAudio,
  FileCode2,
  FileImage,
  FileSpreadsheet,
  FileText,
  FileVideo,
  RotateCw,
  FolderOpen,
  Pencil,
  ArrowDown,
  ArrowUp,
  PanelRight,
  Play,
  Plus,
  Target,
  Sparkles,
  Download,
  MessageSquare,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import toast from "react-hot-toast";
import { fetchWithAuth } from "@/lib/api";
import {
  getVoiceStatus,
  setupSherpaVoice,
  transcribeVoiceAudio,
  voiceStreamWebSocketUrl,
} from "../../_lib/api/voice-api";
import ProviderLogo from "@/app/components/providers/display/ProviderLogo";
import {
  formatReasoningEffortLabel,
  reasoningOptionsForModel,
} from "../../_lib/streaming/reasoning-options";
import type { TaskProgress } from "../../_lib/streaming/task-progress";
import type { AgentMode } from "../../_lib/api/agent-mode-api";
import type { Workspace } from "../../_lib/workspace/workspace-api";
import DeepSpaceAgentModeMenu from "./DeepSpaceAgentModeMenu";
import DeepSpaceWorkspaceMenu from "./DeepSpaceWorkspaceMenu";
import { formatLineRangeLabel, type LineReviewComment } from "../../_lib/modules/review-comments";
import DeepSpaceTaskPlanDrawer from "../panels/DeepSpaceTaskPlanDrawer";
import DeepSpaceSkillReference from "./DeepSpaceSkillReference";
import DeepSpaceFileMentions from "./DeepSpaceFileMentions";
import DeepSpaceSlashMenu from "./DeepSpaceSlashMenu";
import {
  ASK_DEEPSPACE_EVENT,
  insertSelectionIntoQuery,
  type AskDeepSeekDetail,
} from "../../_lib/modules/ask-selection";

import {
  ReasoningEffort,
  DeepSpaceComposerProps,
  ComposerExtractionStatus,
  ComposerAttachment,
  attachmentExtractionLabel,
  formatAttachmentBytes,
  renderAttachmentFileIcon,
  AttachmentTooltipKind,
  ActiveAttachmentTooltip,
  DeepSpaceRuntimePhase,
  attachmentTooltipClassName,
  getAttachmentTooltipPosition,
  SendIcon,
  resizeComposerTextarea,
  StopIcon,
} from "./composer-panel/composer-shared";
import { useComposerController } from "./composer-panel/useComposerController";
import { renderComposerToolbarLeft } from "./composer-panel/ComposerToolbarLeft";
import { renderComposerModelAndSend } from "./composer-panel/ComposerModelAndSend";
import { renderComposerSendControls } from "./composer-panel/ComposerSendControls";
import { renderComposerPortals } from "./composer-panel/ComposerPortals";
export type { DeepSpaceRuntimePhase };

export default function DeepSpaceComposer({
  showScrollToLatest = false,
  onScrollToLatest,
  conversationId,
  promptHistory = [],
  query,
  isStreaming,
  showActiveResponseControls,
  onQueryChange,
  onSubmit,
  editingQueuedTurnId = null,
  onEditQueuedTurn,
  onCancelQueueEdit,
  onSaveQueueEdit,
  onStop,
  stopping = false,
  taskProgress = null,
  onSteer,
  queuedTurns = [],
  queuePaused = false,
  queueAction = null,
  onCancelQueuedTurn,
  onSteerQueuedTurn,
  onResumeQueue,
  onRetryFailedTurn,
  resumableCheckpoint = null,
  onResumeCheckpoint,
  onDismissCheckpoint,
  onOpenHandoff,
  reviewComments = [],
  onRemoveReviewComment,
  onClearReviewComments,
  changedFiles = [],
  onOpenFileDiff,
  modelName,
  selectedProviderId = null,
  reasoningEffort = null,
  onReasoningEffortChange,
  availableModels = [],
  onModelSelect,
  contextUsedTokens = null,
  contextLimit = null,
  contextRemainingTokens = null,
  safeRemainingTokens = null,
  sessionTotalTokens = null,
  requestInputTokens = null,
  requestOutputTokens = null,
  requestInputTokensSource = null,
  requestOutputTokensSource = null,
  liveTokensPerSecond = null,
  reservedOutputTokens = null,
  maxOutputTokens = null,
  contextStatus = null,
  contextCompacted = false,
  contextEpoch = null,
  contextEpochReason = null,
  contextSourceUpdates = [],
  userVisibleInputTokens = null,
  userVisibleOutputTokens = null,
  conversationVisibleTokens = null,
  promptCacheMode = null,
  promptCacheEligible = false,
  promptCacheStatus = null,
  systemContextTokens = null,
  toolSchemaTokens = null,
  toolResultTokens = null,
  toolCallRequired = null,
  toolCallingSupported = null,
  toolRequirementSatisfied = null,
  toolCallRecoveryRetries = null,
  toolSchemaNames = [],
  toolChoiceHistory = [],
  adaptiveHistoryBudgetTokens = null,
  adaptiveToolResultBudgetTokens = null,
  uncachedInputTokens = null,
  providerUsage = null,
  providerUsageScope = null,
  providerUsageRoundCount = null,
  providerTurnUsage = null,
  sessionStats = null,
  tokenCategorySource = null,
  runtimePhase = "idle",
  activeToolName = null,
  hasRuntimeError = false,
  planModeActive = false,
  onPlanModeChange,
  sandboxMode = null,
  sandboxEffectiveMode = null,
  sandboxModeLimited = false,
  sandboxModeLimitReason = null,
  onSandboxModeChange,
  workspaces = [],
  workspace = null,
  onWorkspaceChange,
  onCreateWorkspace,
  onDeleteWorkspace,
  creatingWorkspace = false,
  agentModes = [],
  agentMode = null,
  defaultAgentMode,
  onAgentModeChange,
  agentTreeOpen = false,
  sidePanelOpen = false,
  modelSelectionMode = "manual",
  onModelSelectionModeChange,
  onAgentTreeToggle,
  onSidePanelToggle,
  dockedPrompt,
}: DeepSpaceComposerProps) {
  const composerCtx = useComposerController({
    showScrollToLatest,
    onScrollToLatest,
    conversationId,
    promptHistory,
    query,
    isStreaming,
    showActiveResponseControls,
    onQueryChange,
    onSubmit,
    editingQueuedTurnId,
    onEditQueuedTurn,
    onCancelQueueEdit,
    onSaveQueueEdit,
    onStop,
    stopping,
    taskProgress,
    onSteer,
    queuedTurns,
    queuePaused,
    queueAction,
    onCancelQueuedTurn,
    onSteerQueuedTurn,
    onResumeQueue,
    onRetryFailedTurn,
    resumableCheckpoint,
    onResumeCheckpoint,
    onDismissCheckpoint,
    onOpenHandoff,
    reviewComments,
    onRemoveReviewComment,
    onClearReviewComments,
    changedFiles,
    onOpenFileDiff,
    modelName,
    selectedProviderId,
    reasoningEffort,
    onReasoningEffortChange,
    availableModels,
    onModelSelect,
    contextUsedTokens,
    contextLimit,
    contextRemainingTokens,
    safeRemainingTokens,
    sessionTotalTokens,
    requestInputTokens,
    requestOutputTokens,
    requestInputTokensSource,
    requestOutputTokensSource,
    liveTokensPerSecond,
    reservedOutputTokens,
    maxOutputTokens,
    contextStatus,
    contextCompacted,
    contextEpoch,
    contextEpochReason,
    contextSourceUpdates,
    userVisibleInputTokens,
    userVisibleOutputTokens,
    conversationVisibleTokens,
    promptCacheMode,
    promptCacheEligible,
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
    tokenCategorySource,
    runtimePhase,
    activeToolName,
    hasRuntimeError,
    planModeActive,
    onPlanModeChange,
    sandboxMode,
    sandboxEffectiveMode,
    sandboxModeLimited,
    sandboxModeLimitReason,
    onSandboxModeChange,
    workspaces,
    workspace,
    onWorkspaceChange,
    onCreateWorkspace,
    onDeleteWorkspace,
    creatingWorkspace,
    agentModes,
    agentMode,
    defaultAgentMode,
    onAgentModeChange,
    agentTreeOpen,
    sidePanelOpen,
    modelSelectionMode,
    onModelSelectionModeChange,
    onAgentTreeToggle,
    onSidePanelToggle,
    dockedPrompt,
  });
  const {
    adaptiveBudgetLabel,
    attachmentError,
    attachments,
    cameraInputRef,
    cancelAttachment,
    composerQueuedTurns,
    composerSelectionStart,
    composerShell,
    contextDialogOpen,
    contextDialogRef,
    contextRatio,
    fileInputRef,
    fileMentionsOpen,
    handleComposerKeyDown,
    hasContextLimit,
    importAttachments,
    isRecordingVoice,
    isTranscribingVoice,
    liveVoicePreview,
    modelDropdownOpen,
    pendingHistoryCaretRef,
    promptHistoryDraftRef,
    promptHistoryIndexRef,
    providerTurnUsageAvailable,
    providerUsageAvailable,
    providerUsageScopeLabel,
    reasoningDropdownOpen,
    recordingSeconds,
    reduceMotion,
    removeAttachment,
    retryAttachment,
    reviewOpen,
    runtimeLegendOpen,
    runtimeStyle,
    setAttachmentError,
    setAttachmentPreview,
    setComposerSelectionStart,
    setContextDialogOpen,
    setReviewOpen,
    shellPadding,
    slashMenuOpen,
    submitWithAttachments,
    textareaClass,
    textareaRef,
    tokenCategorySourceLabel,
    toolKind,
    visualPhase,
    voiceLevels,
  } = composerCtx;

  return (
    <div className="border-glass-border/60 sticky bottom-0 z-20 w-full border-t bg-transparent px-3 pt-3 pb-0 sm:px-5">
      <AnimatePresence initial={false}>
        {showScrollToLatest && onScrollToLatest ? (
          <motion.button
            key="scroll-to-latest"
            type="button"
            aria-label="Scroll to latest message"
            title="Scroll to latest message"
            onClick={onScrollToLatest}
            initial={{ opacity: 0, y: reduceMotion ? 0 : 8, scale: reduceMotion ? 1 : 0.92 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : 6, scale: reduceMotion ? 1 : 0.92 }}
            transition={{ duration: reduceMotion ? 0 : 0.18, ease: "easeOut" }}
            className="border-primary/35 bg-surface-1/95 text-foreground hover:border-primary/65 hover:bg-surface-2 focus-visible:ring-primary/60 absolute bottom-full left-1/2 z-40 mb-2 -ml-5 flex h-10 w-10 items-center justify-center rounded-full border shadow-lg backdrop-blur-md transition-colors focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:outline-none"
          >
            <ArrowDown size={17} strokeWidth={2.25} aria-hidden="true" />
          </motion.button>
        ) : null}
      </AnimatePresence>
      <AnimatePresence initial={false}>
        {dockedPrompt ? (
          <div
            key="conversation-docked-prompt"
            className="mx-auto mb-2.5 w-full max-w-[min(100%,74rem)]"
          >
            {dockedPrompt}
          </div>
        ) : null}
        {taskProgress?.tasks.length ? (
          <DeepSpaceTaskPlanDrawer
            key="conversation-task-plan"
            progress={taskProgress}
            isStreaming={isStreaming}
          />
        ) : null}
      </AnimatePresence>
      <div
        className={`deepspace-composer-runtime relative mx-auto w-full max-w-[min(100%,74rem)] overflow-visible ${runtimeLegendOpen ? "z-[100]" : "z-0"}`}
        data-runtime-phase={visualPhase}
        data-runtime-tool={toolKind}
        style={runtimeStyle}
      >
        <div
          aria-hidden="true"
          className="deepspace-composer-border-trace pointer-events-none absolute inset-0 z-20 overflow-hidden rounded-[1.2rem]"
          style={
            {
              padding: "1.5px",
              WebkitMask: "linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0)",
              WebkitMaskComposite: "xor",
              maskComposite: "exclude",
            } as CSSProperties
          }
        >
          <div
            aria-hidden="true"
            className="deepspace-composer-border-gradient absolute -inset-[200%]"
          />
          {visualPhase === "tool_calling" && (
            <div className="absolute inset-0" aria-hidden="true">
              {["#22d3ee", "#2dd4bf", "#34d399"].map((color, index) => (
                <span
                  key={color}
                  className="deepspace-composer-tool-trace absolute inset-0"
                  style={
                    {
                      "--deepspace-trace-color": color,
                      animationDelay: `${index * -0.42}s`,
                    } as CSSProperties
                  }
                />
              ))}
            </div>
          )}
          {visualPhase === "tool_calling" && toolKind === "web" && (
            <div className="deepspace-composer-search-particles" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
          )}
        </div>

        <div
          className={`deepspace-composer-shell relative rounded-[1.2rem] shadow-xl ${
            runtimeLegendOpen
              ? "z-[110]"
              : modelDropdownOpen || contextDialogOpen || reasoningDropdownOpen
                ? "z-[80]"
                : "z-10"
          } ${composerShell} ${shellPadding}`}
          data-runtime-legend-open={runtimeLegendOpen ? "true" : undefined}
        >
          {composerQueuedTurns.length ||
          changedFiles.length ||
          reviewComments.length > 0 ||
          (resumableCheckpoint && !isStreaming) ? (
            <div className="mb-2 overflow-hidden rounded-t-xl border border-teal-700/25 bg-gradient-to-r from-white via-teal-50/60 to-emerald-50/55 shadow-sm dark:border-cyan-300/20 dark:bg-cyan-950/40 dark:bg-none">
              {changedFiles.length ? (
                <button
                  type="button"
                  onClick={() => setReviewOpen((open) => !open)}
                  className="flex w-full items-center justify-between px-3 py-2 text-xs text-slate-800 transition hover:bg-teal-500/[0.08] dark:text-cyan-100/85 dark:hover:bg-cyan-300/[0.06]"
                >
                  <span>
                    <strong className="text-slate-900 dark:text-cyan-100">
                      {changedFiles.length} file{changedFiles.length === 1 ? "" : "s"} changed
                    </strong>
                    <span className="ml-2 font-mono font-semibold text-emerald-700 dark:text-emerald-300">
                      +{changedFiles.reduce((total, file) => total + file.additions, 0)}
                    </span>
                    <span className="ml-1 font-mono font-semibold text-rose-700 dark:text-red-300">
                      -{changedFiles.reduce((total, file) => total + file.deletions, 0)}
                    </span>
                  </span>
                  <span className="font-semibold text-teal-700 dark:text-cyan-200">
                    {reviewOpen ? "Hide review" : "Review"}
                  </span>
                </button>
              ) : null}
              {reviewOpen ? (
                <div className="border-t border-teal-700/15 px-2 py-1.5 text-[11px] text-slate-700 dark:border-cyan-300/15 dark:text-cyan-100/75">
                  {changedFiles.map((file) => (
                    <button
                      key={file.path}
                      type="button"
                      onClick={() => {
                        setReviewOpen(false);
                        onOpenFileDiff?.(file.path);
                      }}
                      className="flex w-full items-center justify-between gap-3 rounded-md px-2 py-1 text-left transition hover:bg-teal-500/10 hover:text-slate-950 dark:hover:bg-cyan-300/[0.08] dark:hover:text-white"
                    >
                      <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-slate-800 dark:text-inherit">
                        {file.path}
                      </span>
                      <span className="shrink-0 font-mono font-semibold text-emerald-700 dark:text-emerald-300">
                        +{file.additions}
                      </span>
                      <span className="shrink-0 font-mono font-semibold text-rose-700 dark:text-red-300">
                        -{file.deletions}
                      </span>
                    </button>
                  ))}
                </div>
              ) : null}
              {reviewComments.length > 0 ? (
                <div
                  data-testid="composer-review-comments"
                  className="border-b border-teal-700/15 px-3 py-2 dark:border-cyan-300/15"
                >
                  <div className="mb-1.5 flex items-center justify-between text-[11px]">
                    <span className="text-primary font-semibold">
                      {reviewComments.length} inline review{" "}
                      {reviewComments.length === 1 ? "comment" : "comments"} attached
                    </span>
                    {onClearReviewComments ? (
                      <button
                        type="button"
                        onClick={onClearReviewComments}
                        className="text-muted-foreground hover:text-foreground text-[10px] hover:underline"
                      >
                        Clear all
                      </button>
                    ) : null}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {reviewComments.map((item) => (
                      <span
                        key={item.id}
                        className="border-primary/30 bg-primary/10 text-foreground inline-flex max-w-xs items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px]"
                      >
                        <span className="text-primary shrink-0 font-mono font-semibold">
                          {item.path}:{formatLineRangeLabel(item.startLine, item.endLine)}
                        </span>
                        <span className="truncate opacity-80">— {item.comment}</span>
                        {onRemoveReviewComment ? (
                          <button
                            type="button"
                            onClick={() => onRemoveReviewComment(item.id)}
                            aria-label={`Remove comment on ${item.path}:${formatLineRangeLabel(item.startLine, item.endLine)}`}
                            className="text-muted-foreground hover:text-foreground shrink-0 rounded p-0.5"
                          >
                            <X size={11} />
                          </button>
                        ) : null}
                      </span>
                    ))}
                  </div>
                </div>
              ) : null}
              {resumableCheckpoint && !isStreaming ? (
                <div
                  data-testid="checkpoint-recovery-banner"
                  className="mx-2 mb-1.5 flex items-center justify-between gap-2 rounded-lg border border-emerald-400/30 bg-emerald-500/10 px-3 py-1.5 text-[11px] text-emerald-900 dark:text-emerald-100"
                >
                  <span className="min-w-0 truncate">
                    Checkpoint saved (turn {resumableCheckpoint.turnNumber}, step{" "}
                    {resumableCheckpoint.roundIndex}
                    {resumableCheckpoint.lastTool ? ` · ${resumableCheckpoint.lastTool}` : ""}) —
                    ready to resume.
                  </span>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {onDismissCheckpoint ? (
                      <button
                        type="button"
                        onClick={onDismissCheckpoint}
                        aria-label="Dismiss checkpoint"
                        className="rounded px-1.5 py-0.5 text-[10px] opacity-70 hover:opacity-100"
                      >
                        Dismiss
                      </button>
                    ) : null}
                  </div>
                </div>
              ) : null}
              {composerQueuedTurns.length ? (
                <div
                  className="border-t border-slate-200 px-2 py-1.5 dark:border-cyan-300/15"
                  aria-label="Queued messages"
                  aria-live="polite"
                >
                  {queuePaused ? (
                    <div className="mb-1.5 flex items-center justify-between gap-2 rounded-md border border-amber-300/30 bg-amber-300/[0.08] px-2 py-1.5 text-[11px] text-amber-100">
                      <span>Queue paused. Resume it when you are ready.</span>
                      <button
                        type="button"
                        onClick={onResumeQueue}
                        disabled={queueAction !== null}
                        className="shrink-0 rounded-md px-2 py-1 font-semibold text-amber-100 transition hover:bg-amber-200/10 disabled:cursor-wait disabled:opacity-50"
                      >
                        Resume queue
                      </button>
                    </div>
                  ) : null}
                  {editingQueuedTurnId ? (
                    <div className="flex items-center gap-2 rounded-md border border-cyan-300/20 bg-cyan-300/[0.06] px-2 py-2 text-[11px] text-cyan-100/80">
                      <span className="min-w-0 flex-1">
                        Editing a queued prompt. Saving keeps its current place in line; its
                        existing attachments stay attached.
                      </span>
                      <button
                        type="button"
                        onClick={onCancelQueueEdit}
                        disabled={queueAction !== null}
                        className="shrink-0 rounded-md px-2 py-1 font-medium text-cyan-100 transition hover:bg-cyan-200/10 disabled:opacity-50"
                      >
                        Cancel edit
                      </button>
                    </div>
                  ) : null}
                  <AnimatePresence initial={false}>
                    {composerQueuedTurns.map((turn, index) => (
                      <motion.div
                        key={turn.clientRequestId}
                        data-queue-turn-id={turn.clientRequestId}
                        layout
                        initial={reduceMotion ? false : { opacity: 0, y: 7, scale: 0.985 }}
                        animate={{ opacity: 1, y: 0, scale: 1 }}
                        exit={
                          reduceMotion
                            ? { opacity: 0 }
                            : { opacity: 0, x: -12, height: 0, marginTop: 0, marginBottom: 0 }
                        }
                        transition={
                          reduceMotion
                            ? { duration: 0.01 }
                            : {
                                layout: { type: "spring", stiffness: 480, damping: 38 },
                                default: { duration: 0.18, ease: "easeOut" },
                              }
                        }
                        className="flex max-w-full items-center gap-2 rounded-md px-2 py-1.5 text-[11px] text-slate-700 hover:bg-slate-50 dark:text-cyan-100/80 dark:hover:bg-cyan-300/[0.06]"
                      >
                        <span className="text-slate-400 dark:text-cyan-200/60">↳</span>
                        <span className="min-w-0 flex-1 truncate">
                          {turn.regenerateMessageId ? "Regenerate reply: " : ""}
                          {turn.prompt}
                        </span>
                        <span className="shrink-0 text-[9px] font-semibold tracking-wide text-slate-500 uppercase dark:text-cyan-200/55">
                          {turn.status === "queued"
                            ? "Queued"
                            : turn.status === "running"
                              ? "Running"
                              : turn.status === "awaiting_user"
                                ? "Waiting for answer"
                                : turn.status === "awaiting_approval"
                                  ? "Waiting for approval"
                                  : turn.status === "failed"
                                    ? "Failed"
                                    : "Stopping"}
                        </span>
                        {turn.status === "failed" ? (
                          <button
                            type="button"
                            onClick={() => onRetryFailedTurn?.(turn.clientRequestId)}
                            disabled={queueAction !== null}
                            className="flex shrink-0 items-center gap-1 font-semibold text-amber-200 transition hover:text-amber-100 disabled:cursor-wait disabled:opacity-50"
                            aria-label="Retry prompt"
                          >
                            <RotateCw size={11} aria-hidden="true" /> Retry prompt
                          </button>
                        ) : null}
                        {turn.status === "queued" &&
                        !editingQueuedTurnId &&
                        !turn.regenerateMessageId ? (
                          <button
                            type="button"
                            onClick={() => onEditQueuedTurn?.(turn.clientRequestId)}
                            disabled={
                              queueAction !== null ||
                              attachments.some(
                                (item) =>
                                  item.status === "uploading" || item.status === "processing",
                              )
                            }
                            aria-label={`Edit queued message ${index + 1}`}
                            title="Edit this pending prompt without changing its queue position"
                            className="flex shrink-0 items-center gap-1 text-cyan-700 transition hover:text-cyan-900 disabled:cursor-wait disabled:opacity-50 dark:text-cyan-100/75 dark:hover:text-white"
                          >
                            <Pencil size={11} aria-hidden="true" /> Edit
                          </button>
                        ) : null}
                        {turn.status === "queued" && !editingQueuedTurnId ? (
                          <button
                            type="button"
                            onClick={() => onSteerQueuedTurn?.(turn.clientRequestId)}
                            disabled={queueAction !== null}
                            title="Move this prompt ahead of ordinary FIFO items"
                            className="text-slate-600 transition hover:text-slate-900 disabled:opacity-50 dark:text-cyan-100/65 dark:hover:text-cyan-100"
                          >
                            ↳ Steer
                          </button>
                        ) : null}
                        {turn.status !== "failed" ? (
                          <button
                            type="button"
                            onClick={() => onCancelQueuedTurn?.(turn.clientRequestId)}
                            className="text-slate-400 hover:text-red-600 dark:text-cyan-100/45 dark:hover:text-red-200"
                            aria-label={`Remove queued message ${index + 1}`}
                            title="Remove from queue"
                          >
                            <Trash2 size={12} />
                          </button>
                        ) : null}
                      </motion.div>
                    ))}
                  </AnimatePresence>
                </div>
              ) : null}
            </div>
          ) : null}

          <input
            ref={fileInputRef}
            type="file"
            multiple
            className="sr-only"
            disabled={editingQueuedTurnId !== null}
            onChange={(event) => {
              if (event.target.files) void importAttachments(event.target.files);
              event.target.value = "";
            }}
          />
          <input
            ref={cameraInputRef}
            type="file"
            accept="image/*"
            capture="environment"
            className="sr-only"
            disabled={editingQueuedTurnId !== null}
            onChange={(event) => {
              if (event.target.files) void importAttachments(event.target.files);
              event.target.value = "";
            }}
          />
          {attachmentError ? (
            <p className="mb-2 rounded-lg border border-amber-400/40 bg-amber-50 px-2 py-1 text-xs text-amber-900 dark:bg-amber-950/30 dark:text-amber-100">
              {attachmentError}
              <button
                type="button"
                className="ml-2 underline"
                onClick={() => setAttachmentError(null)}
              >
                Dismiss
              </button>
            </p>
          ) : null}
          {attachments.length ? (
            <div
              className="mb-2.5 flex flex-wrap items-center gap-2 px-0.5"
              aria-label="Files shared with this message"
            >
              {attachments.map((item) => {
                const isUploading = item.status === "uploading";
                const isProcessing = item.status === "processing";
                const isBusy = isUploading || isProcessing;
                const isError = item.status === "error";
                const uploadPercent = isUploading
                  ? Math.max(
                      12,
                      Math.min(
                        100,
                        Math.round(((item.loaded ?? 0) / Math.max(1, item.size)) * 100),
                      ),
                    )
                  : isProcessing
                    ? 100
                    : 0;
                const sizeLabel = formatAttachmentBytes(item.size);
                const extractionLabel = attachmentExtractionLabel(item.extractionStatus);
                const metaLabel = isUploading
                  ? "uploading"
                  : isProcessing
                    ? "processing"
                    : isError
                      ? item.error || "Upload failed"
                      : extractionLabel || sizeLabel || "Saved";
                const detailParts = [
                  item.name,
                  sizeLabel || null,
                  extractionLabel,
                  item.checksumSha256 ? `SHA-256 ${item.checksumSha256.slice(0, 12)}` : null,
                  isError && item.error ? item.error : null,
                ].filter(Boolean);

                return (
                  <div
                    key={item.id}
                    className={`group relative flex max-w-[260px] items-center gap-2.5 overflow-hidden rounded-2xl border px-2.5 py-2 text-left transition-colors ${
                      isError
                        ? "border-rose-400/50 bg-rose-50/90 text-rose-950 dark:border-rose-500/35 dark:bg-rose-950/35 dark:text-rose-100"
                        : "border-zinc-200/90 bg-zinc-100/90 text-zinc-900 dark:border-white/10 dark:bg-zinc-900/90 dark:text-zinc-100"
                    }`}
                    title={detailParts.join(" · ")}
                  >
                    <button
                      type="button"
                      onClick={() => setAttachmentPreview(item)}
                      className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                      title={`Preview ${item.name}`}
                    >
                      <span className="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-zinc-200/80 dark:bg-white/[0.07]">
                        {item.previewUrl ? (
                          <img
                            src={item.previewUrl}
                            alt=""
                            className="h-9 w-9 rounded-xl object-cover"
                          />
                        ) : (
                          renderAttachmentFileIcon(item)
                        )}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[12px] leading-tight font-medium">
                          {item.name}
                        </span>
                        <span
                          className={`mt-0.5 block truncate text-[11px] leading-tight ${
                            isError
                              ? "text-rose-700 dark:text-rose-300"
                              : "text-zinc-500 dark:text-zinc-400"
                          }`}
                        >
                          {metaLabel}
                        </span>
                      </span>
                    </button>

                    <div className="flex shrink-0 items-center gap-1 pl-0.5">
                      {isBusy ? (
                        <span
                          className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-zinc-400/30 border-t-sky-500 dark:border-white/15 dark:border-t-sky-400"
                          aria-label={isUploading ? "Uploading" : "Processing"}
                        />
                      ) : null}
                      {isError && item.file ? (
                        <button
                          type="button"
                          onClick={() => retryAttachment(item)}
                          className="rounded-full p-1 text-rose-700 transition-colors hover:bg-black/5 hover:text-rose-900 dark:text-rose-300 dark:hover:bg-white/10 dark:hover:text-rose-100"
                          aria-label={`Retry ${item.name}`}
                          title="Retry upload"
                        >
                          <RotateCw size={13} />
                        </button>
                      ) : null}
                      <button
                        type="button"
                        onClick={() =>
                          isBusy ? void cancelAttachment(item) : removeAttachment(item.id)
                        }
                        className="rounded-full p-1 text-zinc-400 transition-colors hover:bg-black/5 hover:text-zinc-700 dark:text-zinc-400 dark:hover:bg-white/10 dark:hover:text-zinc-100"
                        aria-label={isBusy ? `Cancel ${item.name}` : `Remove ${item.name}`}
                        title={isBusy ? "Cancel upload" : "Remove attachment"}
                      >
                        <X size={13} />
                      </button>
                    </div>

                    {isBusy || isError ? (
                      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-[2.5px] bg-black/5 dark:bg-white/5">
                        <div
                          className={`h-full transition-all duration-200 ${
                            isError
                              ? "w-full bg-rose-500/80"
                              : isProcessing
                                ? "w-full animate-pulse bg-sky-500"
                                : "bg-sky-500"
                          }`}
                          style={isUploading ? { width: `${uploadPercent}%` } : undefined}
                        />
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          ) : null}
          <div className="flex items-start gap-2">
            <div className="relative w-full min-w-0">
              {isRecordingVoice ? (
                <div
                  aria-live="polite"
                  className="bg-background/95 absolute inset-0 z-20 flex items-center gap-3 rounded-lg px-2 py-2 backdrop-blur-sm"
                >
                  <span className="h-2.5 w-2.5 shrink-0 animate-pulse rounded-full bg-sky-500" />
                  <div className="flex h-6 items-center gap-[3px]">
                    {voiceLevels.map((level, idx) => (
                      <span
                        key={idx}
                        className="bg-foreground/75 w-[2.5px] rounded-full transition-[height] duration-75"
                        style={{ height: `${Math.round(level * 22)}px` }}
                      />
                    ))}
                  </div>
                  <span className="text-foreground/70 font-mono text-xs tabular-nums">
                    {Math.floor(recordingSeconds / 60)}:
                    {String(recordingSeconds % 60).padStart(2, "0")}
                  </span>
                  {liveVoicePreview ? (
                    <span className="text-foreground/80 min-w-0 flex-1 truncate text-xs">
                      {liveVoicePreview}
                    </span>
                  ) : null}
                </div>
              ) : isTranscribingVoice ? (
                <div
                  aria-live="polite"
                  className="bg-background/95 absolute inset-0 z-20 flex items-center gap-2.5 rounded-lg px-2 py-2 backdrop-blur-sm"
                >
                  <div className="flex items-center gap-1">
                    {Array.from({ length: 12 }).map((_, idx) => (
                      <span
                        key={idx}
                        className="bg-foreground/50 h-1 w-1 animate-pulse rounded-full"
                        style={{ animationDelay: `${idx * 55}ms` }}
                      />
                    ))}
                  </div>
                  <span className="text-foreground/70 text-xs font-medium">Transcribing</span>
                </div>
              ) : null}
              <DeepSpaceSkillReference
                conversationId={conversationId ?? null}
                query={query}
                selectionStart={composerSelectionStart}
                onSelect={(next) => {
                  onQueryChange(next.slice(0, 4000));
                  setComposerSelectionStart(null);
                }}
              />
              <textarea
                ref={textareaRef}
                rows={2}
                value={query}
                onChange={(event) => {
                  promptHistoryIndexRef.current = null;
                  promptHistoryDraftRef.current = null;
                  pendingHistoryCaretRef.current = null;
                  onQueryChange(event.target.value.slice(0, 4000));
                  setComposerSelectionStart(event.currentTarget.selectionStart);
                }}
                onSelect={(event) => setComposerSelectionStart(event.currentTarget.selectionStart)}
                onKeyDown={(event) => {
                  if (handleComposerKeyDown(event)) return;
                  if (event.key === "Enter" && !event.shiftKey) {
                    if (slashMenuOpen || fileMentionsOpen) return;
                    event.preventDefault();
                    void submitWithAttachments();
                  }
                }}
                placeholder={editingQueuedTurnId ? "Edit queued prompt…" : "Message DeepSpace..."}
                onPaste={(event) => {
                  const files = Array.from(event.clipboardData.files);
                  if (files.length) {
                    event.preventDefault();
                    if (!editingQueuedTurnId) void importAttachments(files);
                  }
                }}
                onDrop={(event) => {
                  const files = Array.from(event.dataTransfer.files);
                  if (files.length) {
                    event.preventDefault();
                    if (!editingQueuedTurnId) void importAttachments(files);
                  }
                }}
                onDragOver={(event) => event.preventDefault()}
                className={`text-foreground placeholder:text-foreground/30 max-h-[8.5rem] w-full resize-none overflow-y-hidden border-none bg-transparent outline-none ${textareaClass}`}
              />
            </div>
          </div>

          <div
            ref={contextDialogRef}
            className="text-muted-foreground relative mt-1 px-2 text-[9px] dark:text-white/40"
          >
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setContextDialogOpen((open) => !open)}
                className="deepspace-context-label flex shrink-0 items-center gap-1 tracking-[0.14em] uppercase transition-colors hover:text-cyan-200"
                aria-expanded={contextDialogOpen}
                aria-label="Show context usage details"
              >
                <Gauge size={11} />
                Request context (est.)
              </button>
              <span className="deepspace-context-values min-w-0 overflow-x-auto whitespace-nowrap tabular-nums">
                {(contextUsedTokens ?? 0).toLocaleString()} /{" "}
                {hasContextLimit ? contextLimit?.toLocaleString() : "—"} ·{" "}
                {(requestInputTokens ?? 0).toLocaleString()} model in ·{" "}
                {(requestOutputTokens ?? 0).toLocaleString()} model out ·{" "}
                {hasContextLimit ? `${Math.round(contextRatio * 100)}%` : "—"}
                {isStreaming ? (
                  <>
                    {" · "}~
                    {typeof liveTokensPerSecond === "number" && Number.isFinite(liveTokensPerSecond)
                      ? liveTokensPerSecond.toFixed(1)
                      : "0.0"}{" "}
                    tok/s
                  </>
                ) : null}
              </span>
            </div>
            <div
              className="deepspace-context-progress mt-1 h-1 w-full overflow-hidden rounded-full bg-cyan-950/15 ring-1 ring-cyan-900/15 dark:bg-cyan-950/15"
              role="progressbar"
              aria-label="Estimated provider context usage"
              aria-valuemin={0}
              aria-valuemax={contextLimit ?? undefined}
              aria-valuenow={contextUsedTokens ?? 0}
              aria-valuetext={
                hasContextLimit
                  ? `${(contextUsedTokens ?? 0).toLocaleString()} of ${contextLimit?.toLocaleString()} estimated provider context tokens`
                  : "Estimated provider context limit unavailable"
              }
            >
              <div
                className="deepspace-context-progress-fill h-full rounded-full bg-linear-to-r from-cyan-400 via-teal-400 to-emerald-400 transition-[width] duration-300 ease-out"
                style={{ width: `${contextRatio * 100}%` }}
              />
            </div>
            <AnimatePresence>
              {contextDialogOpen && (
                <motion.div
                  initial={{ opacity: 0, y: 5, scale: 0.98 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 3, scale: 0.98 }}
                  role="dialog"
                  aria-label="Context usage details"
                  className="deepspace-diagnostics-card border-glass-border bg-surface-1 text-muted-foreground absolute right-0 bottom-full z-[75] mb-2 w-[min(28rem,calc(100vw-2rem))] rounded-2xl border p-4 text-[10px] leading-4 shadow-2xl"
                >
                  <div className="deepspace-diagnostics-header text-foreground mb-3 flex items-center justify-between gap-3 pb-3 text-[11px] font-semibold">
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="deepspace-diagnostics-icon flex h-7 w-7 shrink-0 items-center justify-center rounded-lg">
                        <Gauge size={14} />
                      </span>
                      <span>Request diagnostics</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setContextDialogOpen(false)}
                      className="deepspace-diagnostics-close border-border/60 bg-foreground/5 text-foreground/80 hover:bg-foreground/15 hover:text-foreground flex h-6 w-6 shrink-0 items-center justify-center rounded-full border transition-colors"
                      aria-label="Close context details"
                      title="Close"
                    >
                      <X size={13} />
                    </button>
                  </div>
                  <div className="deepspace-diagnostics-metrics grid grid-cols-2 gap-2">
                    <div className="deepspace-diagnostics-metric deepspace-diagnostics-metric--context rounded-xl border p-2.5">
                      <span className="deepspace-diagnostics-metric-label text-muted-foreground block">
                        Context &amp; Usage
                      </span>
                      <strong className="deepspace-diagnostics-metric-value text-foreground">
                        {(contextUsedTokens ?? 0).toLocaleString()} /{" "}
                        {hasContextLimit ? contextLimit?.toLocaleString() : "Unavailable"}
                      </strong>
                      <span className="deepspace-diagnostics-metric-percent ml-1">
                        ({Math.round(contextRatio * 100)}%)
                      </span>
                    </div>
                    <div className="deepspace-diagnostics-metric deepspace-diagnostics-metric--remaining rounded-xl border p-2.5">
                      <span className="deepspace-diagnostics-metric-label text-muted-foreground block">
                        Safe remaining
                      </span>
                      <strong className="deepspace-diagnostics-metric-value text-foreground">
                        {hasContextLimit
                          ? (safeRemainingTokens ?? contextRemainingTokens ?? 0).toLocaleString()
                          : "Unavailable"}
                      </strong>
                    </div>
                    <div className="deepspace-diagnostics-metric deepspace-diagnostics-metric--input rounded-xl border p-2.5">
                      <span className="deepspace-diagnostics-metric-label text-muted-foreground block">
                        Input Tokens (round)
                      </span>
                      <strong className="deepspace-diagnostics-metric-value text-foreground">
                        {(providerUsage?.input_tokens ?? requestInputTokens ?? 0).toLocaleString()}
                      </strong>
                    </div>
                    <div className="deepspace-diagnostics-metric deepspace-diagnostics-metric--output rounded-xl border p-2.5">
                      <span className="deepspace-diagnostics-metric-label text-muted-foreground block">
                        Output Tokens (round)
                      </span>
                      <strong className="deepspace-diagnostics-metric-value text-foreground">
                        {(
                          providerUsage?.output_tokens ??
                          requestOutputTokens ??
                          0
                        ).toLocaleString()}
                      </strong>
                    </div>
                    <div className="deepspace-diagnostics-metric deepspace-diagnostics-metric--session rounded-xl border p-2.5">
                      <span className="deepspace-diagnostics-metric-label text-muted-foreground block">
                        Session Total Tokens
                      </span>
                      <strong className="deepspace-diagnostics-metric-value text-foreground">
                        {(sessionTotalTokens ?? 0).toLocaleString()}
                      </strong>
                    </div>
                    <div className="deepspace-diagnostics-metric deepspace-diagnostics-metric--reserve rounded-xl border p-2.5">
                      <span className="deepspace-diagnostics-metric-label text-muted-foreground block">
                        Total Cost
                      </span>
                      <strong className="deepspace-diagnostics-metric-value text-foreground">
                        ${(sessionStats?.totalCostUsd ?? 0).toFixed(4)}
                      </strong>
                    </div>
                  </div>
                  {sessionStats ? (
                    <div className="border-border mt-3 grid grid-cols-2 gap-x-4 gap-y-2 border-t pt-3 text-[11px]">
                      <div className="min-w-0">
                        <span className="text-muted-foreground block text-[10px]">Provider</span>
                        <strong
                          className="text-foreground block truncate"
                          title={sessionStats.providerName || undefined}
                        >
                          {sessionStats.providerName || "—"}
                        </strong>
                      </div>
                      <div className="min-w-0">
                        <span className="text-muted-foreground block text-[10px]">Model</span>
                        <strong
                          className="text-foreground block truncate"
                          title={sessionStats.modelName || undefined}
                        >
                          {sessionStats.modelName || "—"}
                        </strong>
                      </div>
                      <div className="min-w-0">
                        <span className="text-muted-foreground block text-[10px]">
                          Reasoning Tokens
                        </span>
                        <strong className="text-foreground">
                          {sessionStats.reasoningTokens.toLocaleString()}
                        </strong>
                      </div>
                      <div className="min-w-0">
                        <span className="text-muted-foreground block text-[10px]">
                          Cache Tokens (read / write)
                        </span>
                        <strong className="text-foreground">
                          {sessionStats.cacheReadTokens.toLocaleString()} /{" "}
                          {sessionStats.cacheWriteTokens.toLocaleString()}
                        </strong>
                      </div>
                      <div className="min-w-0">
                        <span className="text-muted-foreground block text-[10px]">Messages</span>
                        <strong className="text-foreground">
                          {sessionStats.messageCount} ({sessionStats.userMessageCount} user ·{" "}
                          {sessionStats.assistantMessageCount} assistant)
                        </strong>
                      </div>
                      <div className="min-w-0">
                        <span className="text-muted-foreground block text-[10px]">
                          Reserved Output
                        </span>
                        <strong className="text-foreground">
                          {(reservedOutputTokens ?? maxOutputTokens ?? 0).toLocaleString()}
                        </strong>
                      </div>
                      {sessionStats.sessionCreatedAt ? (
                        <div className="min-w-0">
                          <span className="text-muted-foreground block text-[10px]">
                            Session Created
                          </span>
                          <strong className="text-foreground block truncate text-[10px]">
                            {new Date(sessionStats.sessionCreatedAt).toLocaleString()}
                          </strong>
                        </div>
                      ) : null}
                      {sessionStats.lastActivityAt ? (
                        <div className="min-w-0">
                          <span className="text-muted-foreground block text-[10px]">
                            Last Activity
                          </span>
                          <strong className="text-foreground block truncate text-[10px]">
                            {new Date(sessionStats.lastActivityAt).toLocaleString()}
                          </strong>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                  <details className="deepspace-diagnostics-description border-border text-muted-foreground mt-3 border-t pt-2.5 text-[10px]">
                    <summary className="text-foreground cursor-pointer font-medium">
                      Technical details
                    </summary>
                    <p className="mt-2">
                      Conversation: {(conversationVisibleTokens ?? 0).toLocaleString()} tokens ·{" "}
                      {(userVisibleInputTokens ?? 0).toLocaleString()} in ·{" "}
                      {(userVisibleOutputTokens ?? 0).toLocaleString()} out
                    </p>
                    <p className="mt-1">
                      Local estimate: system {systemContextTokens?.toLocaleString() ?? "—"} ·
                      schemas {toolSchemaTokens?.toLocaleString() ?? "—"} · results{" "}
                      {toolResultTokens?.toLocaleString() ?? "—"} · context{" "}
                      {uncachedInputTokens?.toLocaleString() ?? "—"}
                    </p>
                    <p className="mt-1">
                      Tool call: {toolCallRequired ? "required" : "optional"} · model{" "}
                      {toolCallingSupported === null
                        ? "capability not reported"
                        : toolCallingSupported
                          ? "supports tools"
                          : "does not support tools"}{" "}
                      · result{" "}
                      {toolRequirementSatisfied ? "tool used" : "no qualifying tool result"}
                      {toolCallRecoveryRetries
                        ? ` · correction retries ${toolCallRecoveryRetries}`
                        : ""}
                    </p>
                    {toolSchemaNames.length > 0 ? (
                      <details className="mt-1">
                        <summary className="cursor-pointer">
                          Schemas supplied ({toolSchemaNames.length})
                        </summary>
                        <p className="mt-1 break-words">{toolSchemaNames.join(", ")}</p>
                        {toolChoiceHistory.length > 0 ? (
                          <ul className="mt-2 space-y-1">
                            {toolChoiceHistory.map((round) => (
                              <li key={`tool-round-${round.round}`}>
                                Round {round.round}: {round.choice ?? "no forced choice"} ·{" "}
                                {round.tools.length} schemas
                              </li>
                            ))}
                          </ul>
                        ) : null}
                      </details>
                    ) : null}
                    <p className="mt-1">
                      Provider usage ({providerUsageScopeLabel})
                      {providerUsageAvailable
                        ? `: input ${providerUsage?.input_tokens?.toLocaleString() ?? "—"} · output ${providerUsage?.output_tokens?.toLocaleString() ?? "—"}${providerUsage?.reasoning_tokens != null ? ` · reasoning ${providerUsage.reasoning_tokens.toLocaleString()}` : ""} · cache read ${providerUsage?.cached_input_tokens?.toLocaleString() ?? "not reported"} · cache write ${providerUsage?.cache_write_input_tokens?.toLocaleString() ?? "not reported"}${providerUsage?.cost_usd != null ? ` · $${providerUsage.cost_usd.toFixed(4)}` : ""}`
                        : ": not reported by this adapter"}
                      {providerUsageRoundCount && providerUsageRoundCount > 1
                        ? ` · ${providerUsageRoundCount} rounds reported`
                        : ""}
                    </p>
                    {providerTurnUsageAvailable ? (
                      <p className="mt-1">
                        Provider turn total ({providerUsageRoundCount ?? 0} rounds): input{" "}
                        {providerTurnUsage?.input_tokens?.toLocaleString() ?? "not complete"} ·
                        output{" "}
                        {providerTurnUsage?.output_tokens?.toLocaleString() ?? "not complete"}
                        {providerTurnUsage?.reasoning_tokens != null
                          ? ` · reasoning ${providerTurnUsage.reasoning_tokens.toLocaleString()}`
                          : ""}{" "}
                        · cache read{" "}
                        {providerTurnUsage?.cached_input_tokens?.toLocaleString() ?? "not complete"}{" "}
                        · cache write{" "}
                        {providerTurnUsage?.cache_write_input_tokens?.toLocaleString() ??
                          "not complete"}
                        {providerTurnUsage?.cost_usd != null
                          ? ` · $${providerTurnUsage.cost_usd.toFixed(4)}`
                          : ""}
                      </p>
                    ) : null}
                    <p className="mt-1">
                      Adaptive budgets: history {adaptiveBudgetLabel(adaptiveHistoryBudgetTokens)} ·
                      tool results {adaptiveBudgetLabel(adaptiveToolResultBudgetTokens)}
                    </p>
                    <p className="mt-1 text-[9px]">
                      Estimate source: {tokenCategorySourceLabel}; turn input{" "}
                      {requestInputTokensSource === "serialized_request_estimate"
                        ? "serialized"
                        : requestInputTokensSource || "unavailable"}
                      ; turn output{" "}
                      {requestOutputTokensSource === "serialized_response_estimate"
                        ? "serialized"
                        : requestOutputTokensSource || "unavailable"}
                    </p>
                    <p className="mt-1">
                      Prompt cache:{" "}
                      {providerUsageAvailable &&
                      (providerUsage?.cached_input_tokens != null ||
                        providerUsage?.cache_write_input_tokens != null)
                        ? `${promptCacheMode || "provider cache"} reported by provider`
                        : promptCacheStatus === "native_requested"
                          ? `${promptCacheMode} requested; provider did not report cache usage`
                          : promptCacheStatus === "unsupported"
                            ? "not supported by this adapter"
                            : promptCacheStatus === "disabled"
                              ? "disabled"
                              : promptCacheEligible
                                ? `${promptCacheMode} eligible; usage not reported yet`
                                : "not reported"}
                    </p>
                  </details>
                  <div className="deepspace-diagnostics-footer border-border mt-3 border-t pt-2.5">
                    <div className="text-muted-foreground flex items-center justify-between">
                      <span>
                        Status:{" "}
                        <span className="text-foreground">
                          {contextStatus ?? (hasContextLimit ? "normal" : "unavailable")}
                        </span>
                      </span>
                      {contextCompacted ? (
                        <span className="text-emerald-300">Compacted</span>
                      ) : null}
                    </div>
                    {contextEpoch ? (
                      <div className="text-muted-foreground mt-1 flex items-center justify-between">
                        <span>Context epoch {contextEpoch}</span>
                        <span className="text-cyan-700 dark:text-cyan-200">
                          {contextEpochReason === "compaction" || contextCompacted
                            ? "Rebalanced"
                            : contextSourceUpdates.length
                              ? "Updated"
                              : "Stable"}
                        </span>
                      </div>
                    ) : null}
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
          <div className="border-glass-border/70 mt-2.5 flex items-center justify-between gap-3 border-t pt-2.5">
            <div className="flex min-w-0 flex-grow flex-wrap items-center gap-1.5 sm:gap-2">
              {renderComposerToolbarLeft(composerCtx)}
              {renderComposerModelAndSend(composerCtx)}
            </div>
            {renderComposerSendControls(composerCtx)}
          </div>
        </div>
      </div>
      {renderComposerPortals(composerCtx)}
    </div>
  );
}
