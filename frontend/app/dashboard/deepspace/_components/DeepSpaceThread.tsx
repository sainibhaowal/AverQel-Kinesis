"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import {
  ArrowLeftToLine,
  Bot,
  Check,
  Copy,
  Folder,
  User2,
  Edit3,
  RotateCw,
  ChevronLeft,
  ChevronRight,
  X,
  AlertCircle,
  ThumbsUp,
  ThumbsDown,
  Download,
  Flag,
  FileCode,
  FileText,
  FileType,
  GitBranch,
  History,
  ShieldCheck,
  Database,
  ArrowUp,
  MessageCircleQuestion,
  Activity,
  Timer,
} from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { memo, useCallback, useId, useMemo, useState, useEffect, useRef } from "react";
import { createPortal } from "react-dom";

import { fetchWithAuth } from "@/lib/api";
import { exportToDocx, exportToMarkdown, exportToPDF } from "@/lib/export/exportUtils";
import DeepSpaceWormhole from "@/app/components/ui/brand/DeepSpaceWormhole";

import DeepSpaceThinkingPanel from "./DeepSpaceThinkingPanel";
import DeepSpacePlanReviewCard from "./cards/DeepSpacePlanReviewCard";
import DeepSpaceQuestionCard, {
  type MCPConnectionPromptOption,
} from "./cards/DeepSpaceQuestionCard";
import DeepSpaceMarkdownRenderer from "./visuals/DeepSpaceMarkdownRenderer";
import DeepSpaceSourcesPanel, { extractDeepSpaceSources } from "./panels/DeepSpaceSourcesPanel";
import DeepSpaceMediaArtifacts from "./library/DeepSpaceMediaArtifacts";
import DeepSpaceRichContent from "./visuals/DeepSpaceRichContent";
import DeepSpaceStartCards from "./cards/DeepSpaceStartCards";
import DeepSpaceApprovalCard from "./cards/DeepSpaceApprovalCard";
import type {
  GalleryAssetRef,
  GalleryAssetRetention,
} from "../../query/_components/blocks/GalleryBlock";

import { extractStructuredQuestions } from "../_lib/deepspace-thread";
import type {
  DeepSpaceMediaArtifact,
  DeepSpaceMessage,
  StructuredBlock,
} from "../_lib/streaming/deepspace-stream";
import type { TerminalShell, WorkspaceEntry } from "../_lib/workspace/workspace-panel-api";
import { collectMessageWrapFiles } from "../_lib/workspace/workspace-wrap-files";
import { formatWorkspaceBytes, workspaceFileBadge } from "./library/DeepSpaceLibraryFormats";

import {
  LARGE_THREAD_THRESHOLD,
  RECENT_MESSAGE_WINDOW,
  HISTORY_REVEAL_BATCH,
  HISTORY_SCROLL_THRESHOLD,
  VIRTUAL_WINDOW_MIN_MESSAGES,
  VIRTUAL_WINDOW_OVERSCAN_ROWS,
  EMPTY_RETRYABLE_REQUEST_IDS,
  ROTATING_PROMPT_BANK,
  ROTATING_WELCOME_STATUSES,
  PROMPT_MOTION_EASE,
  PROMPT_MOTION_VARIANTS,
  getPromptMotionVariant,
  formatUserName,
  ResponseLoadingIndicator,
  type DeepSpaceThreadProps,
  type MessageWindow,
  type MessageLayout,
} from "./thread-view/thread-shared";
import { MessageBubble } from "./thread-view/MessageBubble";
import {
  areMessageBubblesEqual,
  buildMessageLayout,
  buildWindowedMessages,
  estimateMessageHeight,
  findFirstInvisibleIndex,
  findFirstVisibleIndex,
} from "./thread-view/thread-virtualization";

export default function DeepSpaceThread({
  messages,
  conversationId,
  emptyPrompts,
  userName,
  onPromptSelect,
  canOpenWorkspace = false,
  onOpenWorkspaceFiles,
  onOpenWorkspaceFile,
  onOpenArtifact,
  onOpenFileDiff,
  onOpenPreview,
  workspaceEntries,
  workspaceRoot,
  onOpenTerminal,
  onOpenBrowser,
  onRegenerate = () => {},
  onStartEdit = () => {},
  onCancelEdit = () => {},
  onUpdateDraft = () => {},
  onSaveEdit = () => {},
  onActivateVersion = () => {},
  onResolveApproval,
  onSubmitUserQuestion,
  renderPendingPromptsInline = true,
  onConnectMCP,
  onCancelMCP,
  onStopMCPTask,
  onApprovePlan,
  onRequestPlanChanges,
  onRetryFailedTurn,
  onVisualBlockChange,
  onSaveVisualArtifact,
  onImportGalleryAsset,
  onRetainGalleryAsset,
  onFork,
  onRevert,
  retryableRequestIds = EMPTY_RETRYABLE_REQUEST_IDS,
  retryingRequestId = null,
  retryActionDisabled = false,
  queuedAssistantId = null,
  scrollMetrics = null,
  hasMoreHistory = false,
  isLoadingOlderHistory = false,
  onLoadOlderHistory,
}: DeepSpaceThreadProps) {
  const [revealedHistoryCount, setRevealedHistoryCount] = useState(RECENT_MESSAGE_WINDOW);
  const [measuredHeights, setMeasuredHeights] = useState<ReadonlyMap<string, number>>(
    () => new Map(),
  );
  const pendingHeightsRef = useRef<Map<string, number>>(new Map());
  const measureRafRef = useRef<number | null>(null);
  const rowObserversRef = useRef<Map<string, ResizeObserver>>(new Map());

  const scheduleHeightCommit = useCallback(() => {
    if (measureRafRef.current !== null || typeof window === "undefined") return;
    measureRafRef.current = window.requestAnimationFrame(() => {
      measureRafRef.current = null;
      const pending = pendingHeightsRef.current;
      if (pending.size === 0) return;
      const batch = new Map(pending);
      pending.clear();
      setMeasuredHeights((prev) => {
        let changed = false;
        const next = new Map(prev);
        for (const [id, height] of batch) {
          const existing = next.get(id);
          if (existing === undefined || Math.abs(existing - height) >= 2) {
            next.set(id, height);
            changed = true;
          }
        }
        return changed ? next : prev;
      });
    });
  }, []);

  useEffect(() => {
    const observers = rowObserversRef.current;
    return () => {
      if (measureRafRef.current !== null && typeof window !== "undefined") {
        window.cancelAnimationFrame(measureRafRef.current);
      }
      for (const observer of observers.values()) {
        observer.disconnect();
      }
      observers.clear();
    };
  }, []);

  const attachRowObserver = useCallback(
    (messageId: string) => (node: HTMLDivElement | null) => {
      const existing = rowObserversRef.current.get(messageId);
      if (existing) {
        existing.disconnect();
        rowObserversRef.current.delete(messageId);
      }
      if (!node || typeof ResizeObserver === "undefined") return;
      const recordHeight = (height: number) => {
        if (!Number.isFinite(height) || height <= 0) return;
        pendingHeightsRef.current.set(messageId, Math.round(height));
        scheduleHeightCommit();
      };
      const initialRect = node.getBoundingClientRect();
      if (initialRect.height > 0) {
        recordHeight(initialRect.height);
      }
      const observer = new ResizeObserver((entries) => {
        for (const entry of entries) {
          const h = entry.contentRect?.height || node.getBoundingClientRect().height;
          recordHeight(h);
        }
      });
      observer.observe(node);
      rowObserversRef.current.set(messageId, observer);
    },
    [scheduleHeightCommit],
  );

  const compactedHistoryMessages = useMemo(() => {
    if (messages.length <= LARGE_THREAD_THRESHOLD) {
      return messages;
    }
    return messages.slice(-Math.max(revealedHistoryCount, RECENT_MESSAGE_WINDOW));
  }, [messages, revealedHistoryCount]);

  const renderSourceMessages = scrollMetrics ? messages : compactedHistoryMessages;

  const isCompactedHistory =
    !scrollMetrics &&
    messages.length > LARGE_THREAD_THRESHOLD &&
    compactedHistoryMessages.length < messages.length;

  // Keep the live answer mounted while it grows. Its height changes on every
  // streamed update, so virtualizing the thread can hide the answer or shift
  // the viewport before auto-follow has a chance to keep it in view.
  const hasStreamingMessage = renderSourceMessages.some(
    (message) => message.status === "streaming",
  );

  useEffect(() => {
    if (!scrollMetrics) return;
    if (scrollMetrics.scrollTop > HISTORY_SCROLL_THRESHOLD) return;
    if (hasMoreHistory && !isLoadingOlderHistory && onLoadOlderHistory) {
      onLoadOlderHistory();
    }
  }, [hasMoreHistory, isLoadingOlderHistory, onLoadOlderHistory, scrollMetrics]);

  // Keep the full thread mounted during streaming because the active answer's
  // height changes on every token. Otherwise, virtualize against measured row
  // heights so agentic, tool, and markdown rows can unmount off-screen safely.
  const windowedMessages = useMemo(
    () =>
      buildWindowedMessages(
        renderSourceMessages,
        hasStreamingMessage ? null : scrollMetrics,
        measuredHeights,
      ),
    [hasStreamingMessage, measuredHeights, renderSourceMessages, scrollMetrics],
  );
  const shouldVirtualize = windowedMessages.visibleMessages.length < renderSourceMessages.length;
  const prefersReducedMotion = useReducedMotion();
  const [promptRotation, setPromptRotation] = useState(0);
  const [welcomeStatusRotation, setWelcomeStatusRotation] = useState(0);
  const promptPool = Array.from(new Set([...emptyPrompts, ...ROTATING_PROMPT_BANK]));
  const visiblePrompts = Array.from(
    { length: 4 },
    (_, index) => promptPool[(promptRotation + index) % promptPool.length],
  );

  useEffect(() => {
    if (messages.length > 0 || promptPool.length <= 4) return;
    const timer = window.setInterval(() => {
      setPromptRotation((current) => (current + 1) % promptPool.length);
    }, 6500);
    return () => window.clearInterval(timer);
  }, [messages.length, promptPool.length]);

  useEffect(() => {
    if (messages.length > 0 || prefersReducedMotion) return;
    const timer = window.setInterval(() => {
      setWelcomeStatusRotation((current) => (current + 1) % ROTATING_WELCOME_STATUSES.length);
    }, 4200);
    return () => window.clearInterval(timer);
  }, [messages.length, prefersReducedMotion]);

  if (messages.length === 0) {
    return (
      <div className="relative isolate flex h-full min-h-0 flex-col px-2 py-4">
        <div className="relative z-10 mx-auto flex w-full max-w-5xl flex-1 flex-col">
          <div className="mb-6 flex items-start justify-between gap-4">
            <div>
              <h1 className="deepspace-welcome-title-accent text-2xl font-semibold tracking-[-0.03em] sm:text-3xl">
                Welcome, {formatUserName(userName)}
              </h1>
              <div className="mt-3 grid min-h-[1.5rem] max-w-2xl">
                <span className="sr-only">DeepSpace is ready when you are.</span>
                <div
                  aria-hidden="true"
                  className="deepspace-welcome-status col-start-1 row-start-1"
                >
                  <DeepSpaceWormhole size={24} />
                  <AnimatePresence initial={false} mode="wait">
                    <motion.span
                      key={welcomeStatusRotation}
                      initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 4 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: -3 }}
                      transition={{
                        duration: prefersReducedMotion ? 0.12 : 0.3,
                        ease: PROMPT_MOTION_EASE,
                      }}
                      className="deepspace-welcome-status-label"
                    >
                      {
                        ROTATING_WELCOME_STATUSES[
                          welcomeStatusRotation % ROTATING_WELCOME_STATUSES.length
                        ]
                      }
                    </motion.span>
                  </AnimatePresence>
                </div>
              </div>
            </div>
            <button
              type="button"
              aria-label="Insert latest answer"
              title="Insert latest answer"
              disabled
              className="theme-panel-muted text-muted-foreground border-glass-border bg-surface-2/40 flex h-11 w-11 items-center justify-center rounded-full border opacity-35"
            >
              <ArrowLeftToLine size={17} />
            </button>
          </div>

          {onOpenWorkspaceFiles || onOpenTerminal || onOpenBrowser ? (
            <DeepSpaceStartCards
              disabled={!canOpenWorkspace}
              onOpenFiles={() => onOpenWorkspaceFiles?.()}
              onOpenTerminal={(shell) => onOpenTerminal?.(shell)}
              onOpenBrowser={() => onOpenBrowser?.()}
            />
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div
      data-deepspace-thread-root="true"
      className="space-y-1 pt-5 pb-10 sm:pt-6"
      style={{ overflowAnchor: "none" }}
    >
      {isCompactedHistory ? (
        <div className="mx-auto w-full max-w-[min(100%,74rem)] px-2 pt-2 sm:px-3">
          <div className="dark:border-glass-border dark:bg-surface-2/70 flex items-center justify-between gap-3 rounded-2xl border border-slate-200/90 bg-white/90 px-4 py-3 text-[11px] font-medium text-slate-700 dark:text-slate-200">
            <span>
              Showing the most recent {compactedHistoryMessages.length} of {messages.length}{" "}
              messages to keep large missions fast.
            </span>
            <button
              type="button"
              onClick={() =>
                setRevealedHistoryCount((current) =>
                  Math.min(messages.length, current + HISTORY_REVEAL_BATCH),
                )
              }
              className="text-primary hover:text-primary/80 font-semibold"
            >
              Load older messages
            </button>
          </div>
        </div>
      ) : null}

      {windowedMessages.topSpacerHeight > 0 ? (
        <div aria-hidden="true" style={{ height: `${windowedMessages.topSpacerHeight}px` }} />
      ) : null}

      {windowedMessages.visibleMessages.map((message, index) => {
        const renderIndex = windowedMessages.startIndex + index;
        const latestUserIndex = renderSourceMessages.findLastIndex((m) => m.role === "user");
        const bubble = (
          <MessageBubble
            message={message}
            conversationId={conversationId}
            isLast={renderIndex === renderSourceMessages.length - 1}
            canEdit={renderIndex === latestUserIndex}
            onRegenerate={onRegenerate}
            onStartEdit={onStartEdit}
            onCancelEdit={onCancelEdit}
            onUpdateDraft={onUpdateDraft}
            onSaveEdit={onSaveEdit}
            onActivateVersion={onActivateVersion}
            onResolveApproval={onResolveApproval}
            onSubmitUserQuestion={onSubmitUserQuestion}
            renderPendingPromptsInline={renderPendingPromptsInline}
            onConnectMCP={onConnectMCP}
            onCancelMCP={onCancelMCP}
            onStopMCPTask={onStopMCPTask}
            onApprovePlan={onApprovePlan}
            onRequestPlanChanges={onRequestPlanChanges}
            onRetryFailedTurn={onRetryFailedTurn}
            onVisualBlockChange={onVisualBlockChange}
            onSaveVisualArtifact={onSaveVisualArtifact}
            onImportGalleryAsset={onImportGalleryAsset}
            onRetainGalleryAsset={onRetainGalleryAsset}
            onFork={onFork}
            onRevert={onRevert}
            onOpenWorkspaceFiles={onOpenWorkspaceFiles}
            onOpenWorkspaceFile={onOpenWorkspaceFile}
            onOpenArtifact={onOpenArtifact}
            onOpenFileDiff={onOpenFileDiff}
            onOpenPreview={onOpenPreview}
            workspaceEntries={workspaceEntries}
            workspaceRoot={workspaceRoot}
            canRetryFailedPrompt={
              message.status === "error" &&
              Boolean(message.clientRequestId && retryableRequestIds.has(message.clientRequestId))
            }
            isRetryingFailedPrompt={message.clientRequestId === retryingRequestId}
            isRetryActionDisabled={retryActionDisabled}
            isQueued={message.id === queuedAssistantId}
          />
        );

        return (
          <div
            key={message.id}
            ref={attachRowObserver(message.id)}
            data-message-id={message.id}
            data-role={message.role}
          >
            <div>{bubble}</div>
          </div>
        );
      })}

      {shouldVirtualize && windowedMessages.bottomSpacerHeight > 0 ? (
        <div aria-hidden="true" style={{ height: `${windowedMessages.bottomSpacerHeight}px` }} />
      ) : null}
    </div>
  );
}
