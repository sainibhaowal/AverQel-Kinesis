"use client";

import { AverQelLoader } from "@/app/components/ui/AverQelLoading";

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
import { exportToDocx, exportToMarkdown, exportToPDF } from "@/lib/exportUtils";
import DeepSpaceWormhole from "@/app/components/ui/DeepSpaceWormhole";

import DeepSpaceThinkingPanel from "./DeepSpaceThinkingPanel";
import DeepSpacePlanReviewCard from "./DeepSpacePlanReviewCard";
import DeepSpaceQuestionCard, { type MCPConnectionPromptOption } from "./DeepSpaceQuestionCard";
import DeepSpaceMarkdownRenderer from "./DeepSpaceMarkdownRenderer";
import DeepSpaceSourcesPanel, { extractDeepSpaceSources } from "./DeepSpaceSourcesPanel";
import DeepSpaceMediaArtifacts from "./DeepSpaceMediaArtifacts";
import DeepSpaceRichContent from "./DeepSpaceRichContent";
import DeepSpaceStartCards from "./DeepSpaceStartCards";
import DeepSpaceApprovalCard from "./DeepSpaceApprovalCard";
import type { GalleryAssetRef, GalleryAssetRetention } from "../../query/_components/GalleryBlock";

import { extractStructuredQuestions } from "../_lib/deepspace-thread";
import type {
  DeepSpaceMediaArtifact,
  DeepSpaceMessage,
  StructuredBlock,
} from "../_lib/deepspace-stream";
import type { TerminalShell, WorkspaceEntry } from "../_lib/workspace-panel-api";
import { collectMessageWrapFiles } from "../_lib/workspace-wrap-files";
import { formatWorkspaceBytes, workspaceFileBadge } from "./DeepSpaceLibraryFormats";

const LARGE_THREAD_THRESHOLD = 28;
const RECENT_MESSAGE_WINDOW = 14;
const HISTORY_REVEAL_BATCH = 20;
const HISTORY_SCROLL_THRESHOLD = 200;
const VIRTUAL_WINDOW_MIN_MESSAGES = 6;
const VIRTUAL_WINDOW_OVERSCAN_ROWS = 2;
const EMPTY_RETRYABLE_REQUEST_IDS: ReadonlySet<string> = new Set();
const THREAD_METRIC_PILL_CLASS =
  "inline-flex items-center gap-1.5 rounded-full border border-slate-200/90 bg-white/95 px-2.5 py-1 font-medium text-slate-700 shadow-2xs outline-none focus-visible:ring-2 focus-visible:ring-teal-500/50 dark:border-white/10 dark:bg-white/[0.06] dark:text-slate-300 dark:shadow-none dark:focus-visible:ring-cyan-300/50";
const ACTION_ICON_BUTTON_CLASS =
  "flex h-7 w-7 items-center justify-center rounded-full text-slate-600 transition-all duration-200 hover:bg-teal-50 hover:text-teal-900 dark:text-white/55 dark:hover:bg-white/10 dark:hover:text-white";
const ACTION_TOOLTIP_WRAPPER_CLASS =
  "pointer-events-none absolute bottom-full left-1/2 z-50 mb-2 -translate-x-1/2 opacity-0 transition-all duration-200 group-hover:pointer-events-auto group-hover:mb-3 group-hover:opacity-100";
const ACTION_TOOLTIP_CLASS =
  "rounded-md border border-slate-200 bg-white/95 px-2 py-1 text-[9px] font-bold tracking-wider whitespace-nowrap text-slate-900 uppercase shadow-xl backdrop-blur-sm dark:border-white/10 dark:bg-slate-950/95 dark:text-white";
const ROTATING_PROMPT_BANK = [
  "Turn a rough idea into a clear, practical plan.",
  "Rewrite this message so it sounds concise and confident.",
  "Compare these options and explain the trade-offs.",
  "Help me break this complex task into the next three steps.",
  "Summarize the important points and highlight what is missing.",
  "Review this draft and suggest a stronger structure.",
  "Explain this topic simply, then give me an expert version.",
  "Find the risks in this approach and propose safer alternatives.",
  "Create a focused checklist I can use to finish this work.",
  "Transform these notes into a polished update for my team.",
  "Help me decide what deserves attention first.",
  "Ask the right questions before helping me solve this problem.",
] as const;
const ROTATING_WELCOME_STATUSES = [
  "READY TO WORK",
  "READY TO STREAM IDEAS",
  "READY TO FIND CLARITY",
  "READY TO SEARCH",
  "READY TO OBSERVE DETAILS",
  "READY TO EXPLORE",
] as const;
const PROMPT_MOTION_EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];
const PROMPT_MOTION_VARIANTS = [
  {
    cardInitial: { opacity: 0, y: 12, scale: 0.985 },
    cardExit: { opacity: 0, y: -8, scale: 0.99 },
    textInitial: { opacity: 0, y: 5 },
    textExit: { opacity: 0, y: -3 },
  },
  {
    cardInitial: { opacity: 0, x: 11, scale: 0.99 },
    cardExit: { opacity: 0, x: -8, scale: 0.99 },
    textInitial: { opacity: 0, x: 6 },
    textExit: { opacity: 0, x: -4 },
  },
  {
    cardInitial: { opacity: 0, y: -10, scale: 0.99 },
    cardExit: { opacity: 0, y: 7, scale: 0.99 },
    textInitial: { opacity: 0, y: -4 },
    textExit: { opacity: 0, y: 3 },
  },
  {
    cardInitial: { opacity: 0, x: -10, y: 3, scale: 0.99 },
    cardExit: { opacity: 0, x: 8, y: -2, scale: 0.99 },
    textInitial: { opacity: 0, scale: 0.985 },
    textExit: { opacity: 0, scale: 0.99 },
  },
] as const;

function getPromptMotionVariant(prompt: string, index: number, rotation: number) {
  let hash = Math.imul(rotation + 1, 0x45d9f3b) ^ Math.imul(index + 1, 0x27d4eb2d);
  for (let offset = 0; offset < prompt.length; offset += 1) {
    hash = Math.imul(hash ^ prompt.charCodeAt(offset), 16777619);
  }
  return PROMPT_MOTION_VARIANTS[(hash >>> 0) % PROMPT_MOTION_VARIANTS.length];
}

function getExecutionErrorHeading(error: NonNullable<DeepSpaceMessage["error"]>): string {
  if (error.category === "request" || error.code === "LLM_REQUEST_REJECTED") {
    return "Request rejected";
  }
  if (error.code === "LLM_RATE_LIMITED") return "Provider rate limit";
  if (error.code === "LLM_PROVIDER_AUTH_REJECTED") return "Provider credentials rejected";
  if (error.code === "LLM_PROVIDER_ACCESS_DENIED") return "Provider access denied";
  if (error.code === "LLM_MODEL_OR_ENDPOINT_NOT_FOUND") return "Model or endpoint not found";
  if (error.code === "LLM_PROVIDER_UNAVAILABLE") return "Provider unavailable";
  if (error.category === "provider" || error.code === "LLM_REQUEST_FAILED") {
    return "Provider error";
  }
  return "System execution error";
}

function formatUserName(value?: string | null): string {
  const source = (value || "")
    .split("@")[0]
    .replace(/[._-]+/g, " ")
    .trim();
  if (!source) return "there";
  return source
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 3)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1).toLowerCase())
    .join(" ");
}

interface DeepSpaceThreadProps {
  messages: DeepSpaceMessage[];
  conversationId?: string | null;
  emptyPrompts: string[];
  userName?: string | null;
  onPromptSelect: (prompt: string) => void;
  /** Whether the conversation has a workspace the panel can show. */
  canOpenWorkspace?: boolean;
  /** Called when the user opens the workspace files from the start cards. */
  onOpenWorkspaceFiles?: () => void;
  /** Called when the user opens a file's reviewable diff in the side panel. */
  onOpenFileDiff?: (path: string) => void;
  /** Called when the user opens a workspace attachment file directly in the preview sidebar. */
  onOpenWorkspaceFile?: (path: string) => void;
  /** Called when the user opens an inline/media artifact chip. */
  onOpenArtifact?: (artifact: DeepSpaceMediaArtifact) => void;
  /** Workspace entries & root used to match historical/script-created file mentions. */
  workspaceEntries?: WorkspaceEntry[];
  workspaceRoot?: string | null;
  /** Called when the user opens a code, diff, diagram, or chart preview tab in the side panel. */
  onOpenPreview?: (
    preview: Omit<import("../_lib/deepspace-stream").DeepSpacePreviewRequest, "seq">,
  ) => void;
  /** Called when the user opens a terminal from the start cards. */
  onOpenTerminal?: (shell: TerminalShell) => void;
  /** Called when the user opens the in-app browser from the start cards. */
  onOpenBrowser?: () => void;
  onInsertLatestAnswer: () => void;
  onDeleteAssistant?: (messageId: string) => void;
  onRegenerate?: (messageId: string) => void;
  onStartEdit?: (messageId: string) => void;
  onCancelEdit?: (messageId: string) => void;
  onUpdateDraft?: (messageId: string, content: string) => void;
  onSaveEdit?: (messageId: string, content: string) => void;
  onActivateVersion?: (messageId: string, versionId: string) => void;
  onResolveApproval?: (
    approvalId: string,
    decision: "approved" | "denied",
    options?: { enableFullAccessSession?: boolean },
  ) => Promise<void>;
  onSubmitUserQuestion?: (answer: string) => Promise<void>;
  /** Set false when DeepSpaceChatClient docks pending approval/question cards above the composer. */
  renderPendingPromptsInline?: boolean;
  onConnectMCP?: (questionId: string, option: MCPConnectionPromptOption) => Promise<void>;
  onCancelMCP?: (questionId: string) => Promise<void>;
  onStopMCPTask?: (questionId: string) => Promise<void>;
  onApprovePlan?: (planId: string) => Promise<void>;
  onRequestPlanChanges?: (planId: string, feedback: string) => Promise<void>;
  onRetryFailedTurn?: (requestId: string) => void;
  onVisualBlockChange?: (
    messageId: string,
    block: StructuredBlock,
  ) => void | boolean | Promise<void | boolean>;
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  onImportGalleryAsset?: (
    messageId: string,
    url: string,
    retention: GalleryAssetRetention,
  ) => Promise<GalleryAssetRef>;
  onRetainGalleryAsset?: (messageId: string, fileId: string) => Promise<GalleryAssetRef>;
  onFork?: (messageId: string) => Promise<void> | void;
  onRevert?: (messageId: string) => Promise<void> | void;
  retryableRequestIds?: ReadonlySet<string>;
  retryingRequestId?: string | null;
  retryActionDisabled?: boolean;
  queuedAssistantId?: string | null;
  scrollMetrics?: {
    scrollTop: number;
    viewportHeight: number;
  } | null;
  hasMoreHistory?: boolean;
  isLoadingOlderHistory?: boolean;
  onLoadOlderHistory?: () => void;
}

type MessageWindow = {
  startIndex: number;
  endIndex: number;
  topSpacerHeight: number;
  bottomSpacerHeight: number;
  visibleMessages: DeepSpaceMessage[];
};

type MessageLayout = {
  heights: number[];
  offsets: number[];
  totalHeight: number;
};

const QuestionCard = DeepSpaceQuestionCard;

function ResponseLoadingIndicator() {
  return (
    <div
      className="deepspace-response-indicator"
      role="status"
      aria-label="AverQel is preparing a response"
    >
      <DeepSpaceWormhole size={24} />
      <span className="sr-only">Preparing response…</span>
    </div>
  );
}

const MessageBubble = memo(
  function MessageBubble({
    message,
    conversationId,
    onRegenerate,
    onStartEdit,
    onCancelEdit,
    onUpdateDraft,
    onSaveEdit,
    onActivateVersion,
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
    onOpenWorkspaceFiles,
    onOpenWorkspaceFile,
    onOpenArtifact,
    onOpenFileDiff,
    onOpenPreview,
    workspaceEntries,
    workspaceRoot,
    canRetryFailedPrompt,
    isRetryingFailedPrompt,
    isRetryActionDisabled,
    isQueued,
    isLast,
    canEdit = false,
  }: {
    message: DeepSpaceMessage;
    conversationId?: string | null;
    onRegenerate: (messageId: string) => void;
    onStartEdit: (messageId: string) => void;
    onCancelEdit: (messageId: string) => void;
    onUpdateDraft: (messageId: string, content: string) => void;
    onSaveEdit: (messageId: string, content: string) => void;
    onActivateVersion: (messageId: string, versionId: string) => void;
    isLast: boolean;
    canEdit?: boolean;
    isQueued: boolean;
    onResolveApproval?: (
      approvalId: string,
      decision: "approved" | "denied",
      options?: { enableFullAccessSession?: boolean },
    ) => Promise<void>;
    onSubmitUserQuestion?: (answer: string) => Promise<void>;
    renderPendingPromptsInline?: boolean;
    onConnectMCP?: (questionId: string, option: MCPConnectionPromptOption) => Promise<void>;
    onCancelMCP?: (questionId: string) => Promise<void>;
    onStopMCPTask?: (questionId: string) => Promise<void>;
    onApprovePlan?: (planId: string) => Promise<void>;
    onRequestPlanChanges?: (planId: string, feedback: string) => Promise<void>;
    onRetryFailedTurn?: (requestId: string) => void;
    onVisualBlockChange?: (
      messageId: string,
      block: StructuredBlock,
    ) => void | boolean | Promise<void | boolean>;
    onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
    onImportGalleryAsset?: (
      messageId: string,
      url: string,
      retention: GalleryAssetRetention,
    ) => Promise<GalleryAssetRef>;
    onRetainGalleryAsset?: (messageId: string, fileId: string) => Promise<GalleryAssetRef>;
    onFork?: (messageId: string) => Promise<void> | void;
    onRevert?: (messageId: string) => Promise<void> | void;
    onOpenWorkspaceFiles?: () => void;
    onOpenWorkspaceFile?: (path: string) => void;
    onOpenArtifact?: (artifact: DeepSpaceMediaArtifact) => void;
    onOpenFileDiff?: (path: string) => void;
    onOpenPreview?: (
      preview: Omit<import("../_lib/deepspace-stream").DeepSpacePreviewRequest, "seq">,
    ) => void;
    workspaceEntries?: WorkspaceEntry[];
    workspaceRoot?: string | null;
    canRetryFailedPrompt: boolean;
    isRetryingFailedPrompt: boolean;
    isRetryActionDisabled: boolean;
  }) {
    const [copied, setCopied] = useState(false);
    const prefersReducedMotion = useReducedMotion();
    const [feedbackState, setFeedbackState] = useState<"helpful" | "unhelpful" | null>(null);
    const extractedSources = useMemo(
      () => extractDeepSpaceSources(message.content, message.timeline),
      [message.content, message.timeline],
    );
    const [isSubmittingFeedback, setIsSubmittingFeedback] = useState(false);
    const [showExportMenu, setShowExportMenu] = useState(false);
    const [exportMenuPosition, setExportMenuPosition] = useState<{
      top: number;
      left: number;
    } | null>(null);
    const exportMenuId = useId();
    const exportMenuRef = useRef<HTMLDivElement>(null);
    const exportButtonRef = useRef<HTMLButtonElement>(null);
    const exportMenuOverlayRef = useRef<HTMLDivElement>(null);
    const closeExportMenu = useCallback(() => {
      setShowExportMenu(false);
      setExportMenuPosition(null);
    }, []);
    const [approvalBusy, setApprovalBusy] = useState(false);
    const pendingApprovalStep = [...(message.agentSteps ?? [])]
      .reverse()
      .find((step) => step.type === "permission_request" && step.status === "awaiting_approval");
    // History and live replay can contain the approval in either the durable
    // agent-step list or the reconstructed timeline. Use both sources so a
    // permission card cannot disappear when only timeline events were saved.
    const pendingApprovalTimeline = [...(message.timeline ?? [])]
      .reverse()
      .find((step) => step.type === "permission" && step.status === "awaiting_approval");
    const pendingApprovalData =
      pendingApprovalStep?.data ?? pendingApprovalTimeline?.data ?? ({} as Record<string, unknown>);
    const pendingApproval = pendingApprovalStep ?? pendingApprovalTimeline;
    const pendingApprovalId = String(pendingApprovalData.approval_id ?? "").trim();
    const pendingQuestion = [...(message.agentSteps ?? [])]
      .reverse()
      .find(
        (step) =>
          !message.userQuestionAnswer?.trim() &&
          step.type === "ask_user_question" &&
          step.status === "awaiting_approval" &&
          typeof step.data?.question_id === "string" &&
          !step.data.answer_submitted,
      );
    const pendingQuestionData = pendingQuestion?.data ?? {};
    const pendingQuestions = extractStructuredQuestions(
      pendingQuestionData,
      pendingQuestion?.toolInput,
    );
    const rawPendingQuestionText = String(
      pendingQuestionData.message ??
        pendingQuestionData.question ??
        pendingQuestionData.details ??
        pendingQuestions[0]?.question ??
        "",
    ).trim();
    const pendingQuestionText =
      rawPendingQuestionText || "DeepSpace needs your input before continuing.";
    const directQuestionOptions = Array.isArray(pendingQuestionData.options)
      ? pendingQuestionData.options
          .map((option) => String(option ?? "").trim())
          .filter(Boolean)
          .slice(0, 8)
      : [];
    const pendingQuestionOptions = (
      directQuestionOptions.length > 0
        ? directQuestionOptions
        : (pendingQuestions[0]?.options ?? []).map((opt) =>
            opt.description ? `${opt.label} — ${opt.description}` : opt.label,
          )
    ).slice(0, 8);
    const pendingQuestionId = String(pendingQuestionData.question_id ?? "").trim();
    const pendingMCPConnectionOptions: MCPConnectionPromptOption[] = Array.isArray(
      pendingQuestionData.mcp_connection_options,
    )
      ? pendingQuestionData.mcp_connection_options
          .filter(
            (option): option is Record<string, unknown> =>
              Boolean(option) && typeof option === "object" && !Array.isArray(option),
          )
          .filter(
            (option) =>
              typeof option.entry_id === "string" &&
              typeof option.name === "string" &&
              typeof option.command === "string" &&
              Array.isArray(option.args) &&
              option.args.every((arg) => typeof arg === "string") &&
              typeof option.permission_notice === "string",
          )
          .slice(0, 5)
          .map((option) => ({
            entry_id: option.entry_id as string,
            name: option.name as string,
            description: typeof option.description === "string" ? option.description : "",
            command: option.command as string,
            args: option.args as string[],
            permission_notice: option.permission_notice as string,
          }))
      : [];
    const pendingPlan = [...(message.agentSteps ?? [])]
      .reverse()
      .find((step) => step.type === "plan_submitted" && step.status === "awaiting_approval");
    const pendingPlanData = pendingPlan?.data ?? {};
    const pendingPlanId = String(pendingPlanData.plan_id ?? "").trim();
    const pendingPlanTitle = String(pendingPlanData.title ?? "").trim();
    const pendingPlanContent = String(pendingPlanData.content ?? "").trim();
    const responseMetrics = message.metrics;
    const showResponsePerformance = Boolean(
      responseMetrics &&
      (responseMetrics.tokensPerSecond !== undefined ||
        responseMetrics.timeToFirstTokenMs !== undefined ||
        responseMetrics.providerTimeToFirstOutputMs !== undefined),
    );
    const speedValue = responseMetrics?.tokensPerSecond;
    const speedLabel =
      typeof speedValue === "number" && Number.isFinite(speedValue) && speedValue >= 0
        ? `${speedValue > 0 && speedValue < 0.05 ? "<0.1" : speedValue.toFixed(1)} tok/s`
        : "Tok/s —";
    const speedDescription =
      typeof speedValue === "number" && Number.isFinite(speedValue)
        ? "Exact provider-reported output tokens divided by the server-observed interval between the first and last provider output events across generation rounds. Provider counts may include hidden reasoning or tool-call tokens; no reasoning text is shown."
        : responseMetrics?.tokensPerSecondUnavailableReason === "buffered_provider_fallback"
          ? "Speed is unavailable because this provider used a buffered one-shot fallback instead of a live stream."
          : responseMetrics?.tokensPerSecondUnavailableReason ===
              "usage_missing_for_generation_round"
            ? "Speed is unavailable because at least one generation round did not report exact output-token usage."
            : responseMetrics?.tokensPerSecondUnavailableReason === "insufficient_stream_samples"
              ? "Speed is unavailable because the provider did not deliver enough separate output events to measure a stream interval."
              : responseMetrics?.tokensPerSecondUnavailableReason === "stream_interval_too_short"
                ? "Speed is unavailable because the measured output interval was too short for a stable rate."
                : "Speed is unavailable because this provider did not report exact output-token usage.";
    const ttftValue = responseMetrics?.timeToFirstTokenMs;
    const ttftLabel =
      typeof ttftValue === "number" && Number.isFinite(ttftValue) && ttftValue >= 0
        ? ttftValue >= 1000
          ? `${(ttftValue / 1000).toFixed(2)}s`
          : `${Math.round(ttftValue)}ms`
        : "—";
    const providerFirstOutputValue = responseMetrics?.providerTimeToFirstOutputMs;
    const providerFirstOutputLabel =
      typeof providerFirstOutputValue === "number" &&
      Number.isFinite(providerFirstOutputValue) &&
      providerFirstOutputValue >= 0
        ? providerFirstOutputValue >= 1000
          ? `${(providerFirstOutputValue / 1000).toFixed(2)}s`
          : `${Math.round(providerFirstOutputValue)}ms`
        : "—";

    useEffect(() => {
      function handleClickOutside(event: MouseEvent) {
        const target = event.target as Node;
        if (
          exportMenuRef.current?.contains(target) ||
          exportMenuOverlayRef.current?.contains(target)
        ) {
          return;
        }
        closeExportMenu();
      }
      document.addEventListener("mousedown", handleClickOutside);
      return () => document.removeEventListener("mousedown", handleClickOutside);
    }, [closeExportMenu]);

    useEffect(() => {
      if (!showExportMenu) {
        return;
      }

      const updateExportMenuPosition = () => {
        const trigger = exportButtonRef.current;
        if (!trigger) return;

        const triggerRect = trigger.getBoundingClientRect();
        const menuRect = exportMenuOverlayRef.current?.getBoundingClientRect();
        const menuWidth = menuRect?.width || 144;
        const menuHeight = menuRect?.height || 104;
        const viewportPadding = 8;
        const gap = 8;
        const viewportWidth = window.innerWidth;
        const viewportHeight = window.innerHeight;
        const aboveTop = triggerRect.top - menuHeight - gap;
        const belowTop = triggerRect.bottom + gap;
        const hasRoomAbove = aboveTop >= viewportPadding;
        const hasRoomBelow = belowTop + menuHeight <= viewportHeight - viewportPadding;
        const top = hasRoomAbove
          ? aboveTop
          : hasRoomBelow
            ? belowTop
            : Math.max(
                viewportPadding,
                Math.min(aboveTop, viewportHeight - menuHeight - viewportPadding),
              );
        const maxLeft = Math.max(viewportPadding, viewportWidth - menuWidth - viewportPadding);
        const left = Math.max(
          viewportPadding,
          Math.min(triggerRect.left + (triggerRect.width - menuWidth) / 2, maxLeft),
        );

        setExportMenuPosition({ top, left });
      };

      const positionFrame = window.requestAnimationFrame(updateExportMenuPosition);
      window.addEventListener("resize", updateExportMenuPosition);
      window.addEventListener("scroll", updateExportMenuPosition, true);

      const handleEscape = (event: KeyboardEvent) => {
        if (event.key === "Escape") closeExportMenu();
      };
      document.addEventListener("keydown", handleEscape);

      return () => {
        window.cancelAnimationFrame(positionFrame);
        window.removeEventListener("resize", updateExportMenuPosition);
        window.removeEventListener("scroll", updateExportMenuPosition, true);
        document.removeEventListener("keydown", handleEscape);
      };
    }, [showExportMenu, closeExportMenu]);

    const submitFeedback = async (isHelpful: boolean) => {
      if (isSubmittingFeedback) return;
      setIsSubmittingFeedback(true);

      try {
        const response = await fetchWithAuth(
          conversationId
            ? `/deepspace/chats/${encodeURIComponent(conversationId)}/feedback`
            : "/feedback",
          {
            method: "POST",
            body: JSON.stringify(
              conversationId
                ? {
                    rating: isHelpful ? "positive" : "negative",
                    categories: ["helpfulness"],
                    comment: isHelpful ? undefined : "Marked as needs work.",
                  }
                : { message_id: message.id, is_helpful: isHelpful },
            ),
          },
        );

        if (response && response.ok) {
          setFeedbackState(isHelpful ? "helpful" : "unhelpful");
        }
      } catch (error) {
        console.error("Failed to submit feedback", error);
      } finally {
        setIsSubmittingFeedback(false);
      }
    };

    const handleCopy = async () => {
      try {
        await navigator.clipboard.writeText(message.content);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1200);
      } catch {
        setCopied(false);
      }
    };

    if (message.role === "user") {
      return (
        <article
          className="motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-1 mx-auto w-full max-w-[min(100%,74rem)] px-2 py-4 motion-safe:duration-300 motion-safe:ease-out sm:px-3"
          style={{
            containIntrinsicSize: "120px",
            overflowAnchor: "none",
          }}
        >
          <div className="flex items-start justify-end gap-3">
            <div className="w-full max-w-[min(100%,48rem)] min-w-0 sm:max-w-[min(78%,48rem)]">
              <div className="text-muted-foreground mb-2 text-right text-[10px] font-semibold tracking-[0.24em] uppercase">
                You
              </div>
              <div
                className={`text-foreground ml-auto text-[15px] leading-7 ${
                  message.isEditing
                    ? "w-full ring-0"
                    : "border-glass-border/60 bg-surface-1/40 w-fit rounded-2xl border px-4 py-3 text-left whitespace-pre-wrap shadow-sm backdrop-blur-sm"
                }`}
              >
                {message.isEditing ? (
                  <textarea
                    value={message.draftContent ?? message.content}
                    onChange={(e) => onUpdateDraft(message.id, e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        onSaveEdit(message.id, (message.draftContent ?? message.content).trim());
                      } else if (e.key === "Escape") {
                        onCancelEdit(message.id);
                      }
                    }}
                    className="border-glass-border bg-surface-1 min-h-[100px] w-full resize-none rounded-2xl border px-4 py-3 text-[15px] outline-none"
                    autoFocus
                  />
                ) : (
                  message.content
                )}
                {message.attachments?.length ? (
                  <div
                    className="mt-3 grid gap-2 sm:grid-cols-2"
                    aria-label="Attachments sent with this message"
                  >
                    {message.attachments.map((attachment) => (
                      <button
                        key={attachment.id}
                        type="button"
                        onClick={() =>
                          window.dispatchEvent(
                            new CustomEvent("deepspace-library-open", {
                              detail: { fileId: attachment.id },
                            }),
                          )
                        }
                        className="flex min-w-0 items-center gap-2 rounded-xl border border-emerald-500/25 bg-emerald-50/70 px-2 py-2 text-left text-xs hover:bg-emerald-100 dark:bg-emerald-950/30"
                        title="Open this secure file in Library"
                      >
                        <FileText size={15} className="shrink-0 text-emerald-600" />
                        <span className="min-w-0">
                          <span className="block truncate font-semibold">{attachment.name}</span>
                          <span className="text-[10px] text-emerald-800/70">Saved in Library</span>
                        </span>
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>

              <div className="text-muted-foreground mt-2 flex items-center justify-end gap-3 text-[10px]">
                {message.versionCount && message.versionCount > 1 && !message.isEditing && (
                  <div className="border-glass-border flex items-center gap-2 rounded-full border px-2 py-0.5">
                    <button
                      type="button"
                      aria-label="Show previous prompt version"
                      onClick={() => {
                        const idx = (message.activeVersionIndex ?? 1) - 1;
                        if (idx > 0) {
                          const prev = message.versions?.find((v) => v.version_index === idx);
                          if (prev) onActivateVersion(message.id, prev.id);
                        }
                      }}
                      disabled={(message.activeVersionIndex ?? 1) <= 1}
                      className="hover:text-primary disabled:opacity-30"
                    >
                      <ChevronLeft size={12} />
                    </button>
                    <span aria-live="polite" className="font-medium tracking-normal">
                      {message.activeVersionIndex} / {message.versionCount}
                    </span>
                    <button
                      type="button"
                      aria-label="Show next prompt version"
                      onClick={() => {
                        const idx = (message.activeVersionIndex ?? 1) + 1;
                        if (idx <= (message.versionCount || 0)) {
                          const next = message.versions?.find((v) => v.version_index === idx);
                          if (next) onActivateVersion(message.id, next.id);
                        }
                      }}
                      disabled={(message.activeVersionIndex ?? 1) >= (message.versionCount || 1)}
                      className="hover:text-primary disabled:opacity-30"
                    >
                      <ChevronRight size={12} />
                    </button>
                  </div>
                )}

                {message.isEditing ? (
                  <div className="flex items-center gap-3">
                    <button
                      onClick={() =>
                        onSaveEdit(message.id, (message.draftContent ?? message.content).trim())
                      }
                      className="text-primary hover:text-primary/80 flex items-center gap-1.5 font-bold"
                    >
                      <Check size={12} />
                      SAVE & SUBMIT
                    </button>
                    <button
                      onClick={() => onCancelEdit(message.id)}
                      className="text-muted-foreground hover:text-foreground flex items-center gap-1.5 font-bold"
                    >
                      <X size={12} />
                      CANCEL
                    </button>
                  </div>
                ) : (
                  <>
                    {canEdit ? (
                      <button
                        onClick={() => onStartEdit(message.id)}
                        className="hover:text-primary flex items-center gap-1.5 transition"
                      >
                        <Edit3 size={12} />
                        EDIT
                      </button>
                    ) : null}
                    {conversationId && onRevert ? (
                      <button
                        type="button"
                        onClick={() => void onRevert(message.id)}
                        aria-label="Revert workspace to this message"
                        className="hover:text-primary flex items-center gap-1.5 transition"
                      >
                        <History size={12} />
                        REVERT
                      </button>
                    ) : null}
                    <button
                      onClick={handleCopy}
                      aria-label={copied ? "Copied" : "Copy"}
                      className="hover:text-primary flex items-center gap-1.5 transition"
                    >
                      {copied ? <Check size={12} /> : <Copy size={12} />}
                      {copied ? "COPIED" : "COPY"}
                    </button>
                  </>
                )}
              </div>
            </div>
            <div className="theme-panel-muted mt-5 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg">
              <User2 size={17} />
            </div>
          </div>
        </article>
      );
    }

    // The response indicator is only a first-frame placeholder. Thinking text,
    // timeline entries, tool activity, or the answer itself all mean the
    // stream has started, so the placeholder must disappear immediately.
    const hasAssistantProgress = Boolean(
      message.content.trim() ||
      message.thinkingContent?.trim() ||
      message.agentSteps?.length ||
      message.timeline?.length,
    );
    const showResponseIndicator = message.status === "streaming" && !hasAssistantProgress;

    return (
      <article
        className="motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-1 mx-auto w-full max-w-[min(100%,74rem)] px-2 py-3 motion-safe:duration-300 motion-safe:ease-out sm:px-3 sm:py-4"
        style={{ containIntrinsicSize: "220px", overflowAnchor: "none" }}
      >
        <div className="relative flex items-start gap-4 p-0">
          {/* Simple Assistant Avatar */}
          <div className="mt-1 grid h-8 w-14 shrink-0 grid-cols-[2rem_1.5rem] items-start">
            <div className="dark:text-primary/80 flex h-8 w-8 items-center justify-center rounded-lg border border-teal-600/25 bg-teal-50/90 text-teal-700 dark:border-white/10 dark:bg-white/5">
              <Bot size={16} />
            </div>
            {showResponseIndicator ? (
              <div className="flex h-8 items-center justify-start">
                <ResponseLoadingIndicator />
              </div>
            ) : null}
          </div>

          <div className="w-full min-w-0 flex-1">
            <div className="text-foreground/90 leading-relaxed">
              {message.thinkingContent?.trim() ||
              message.agentSteps?.length ||
              message.timeline?.length ||
              message.subagentTimelines?.length ||
              message.status === "streaming" ? (
                <DeepSpaceThinkingPanel
                  content={message.thinkingContent ?? ""}
                  isStreaming={message.status === "streaming"}
                  isQueued={isQueued}
                  agentSteps={message.agentSteps}
                  timeline={message.timeline}
                  subagents={message.subagentTimelines}
                  startedAt={message.userQuestionAnsweredAt ?? message.createdAt}
                  onOpenFileDiff={onOpenFileDiff}
                />
              ) : null}

              {renderPendingPromptsInline &&
              pendingApproval &&
              pendingApprovalId &&
              onResolveApproval ? (
                <DeepSpaceApprovalCard
                  approvalId={pendingApprovalId}
                  toolName={pendingApproval?.toolName}
                  data={pendingApprovalData}
                  busy={approvalBusy}
                  onResolve={async (id, decision, options) => {
                    setApprovalBusy(true);
                    try {
                      await onResolveApproval(id, decision, options);
                    } finally {
                      setApprovalBusy(false);
                    }
                  }}
                />
              ) : null}

              {renderPendingPromptsInline && pendingQuestion && onSubmitUserQuestion ? (
                <QuestionCard
                  question={pendingQuestionText}
                  options={pendingQuestionOptions}
                  questions={pendingQuestions.length > 0 ? pendingQuestions : undefined}
                  onSubmit={onSubmitUserQuestion}
                  mcpConnectionOptions={pendingMCPConnectionOptions}
                  onConnectMcp={
                    onConnectMCP && pendingQuestionId
                      ? (option) => onConnectMCP(pendingQuestionId, option)
                      : undefined
                  }
                  onCancelMcp={
                    onCancelMCP && pendingQuestionId
                      ? () => onCancelMCP(pendingQuestionId)
                      : undefined
                  }
                  onStopTask={
                    onStopMCPTask && pendingQuestionId
                      ? () => onStopMCPTask(pendingQuestionId)
                      : undefined
                  }
                />
              ) : null}

              {pendingPlan && pendingPlanId && (onApprovePlan || onRequestPlanChanges) ? (
                <DeepSpacePlanReviewCard
                  planId={pendingPlanId}
                  title={pendingPlanTitle}
                  content={pendingPlanContent}
                  onApprove={onApprovePlan ?? (() => undefined)}
                  onRequestChanges={onRequestPlanChanges ?? (() => undefined)}
                />
              ) : null}

              {message.userQuestionAnswer ? (
                <motion.div
                  initial={{ opacity: 0, y: 5 }}
                  animate={{ opacity: 1, y: 0 }}
                  className="deepspace-answer-strip mb-4 flex items-center gap-2 rounded-xl border border-cyan-300/15 bg-cyan-300/[0.05] px-3 py-2 text-xs text-cyan-100/80"
                >
                  <MessageCircleQuestion
                    size={14}
                    className="deepspace-answer-icon shrink-0 text-cyan-300"
                  />
                  <span className="deepspace-answer-label font-semibold text-cyan-200/80">
                    Your answer
                  </span>
                  <span className="deepspace-answer-text min-w-0 truncate">
                    {message.userQuestionAnswer}
                  </span>
                </motion.div>
              ) : null}

              <DeepSpaceMediaArtifacts
                artifacts={message.artifacts}
                status={message.mediaStatus}
                onRegenerate={() => onRegenerate(message.id)}
              />

              <AnimatePresence mode="wait" initial={false}>
                <motion.div
                  key={message.activeVersionId ?? message.id}
                  initial={{ opacity: 0, y: 2 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -2 }}
                  transition={{ duration: prefersReducedMotion ? 0 : 0.16, ease: "easeOut" }}
                  aria-live="polite"
                  aria-atomic="true"
                  className="prose-premium prose dark:prose-invert max-w-none"
                >
                  {pendingQuestion ? null : message.status === "streaming" &&
                    message.content.trim() ? (
                    <DeepSpaceMarkdownRenderer
                      content={extractedSources.content}
                      streaming={true}
                      messageId={message.id}
                      onVisualBlockChange={onVisualBlockChange}
                      onSaveVisualArtifact={onSaveVisualArtifact}
                      onImportGalleryAsset={onImportGalleryAsset}
                      onRetainGalleryAsset={onRetainGalleryAsset}
                      onOpenPreview={onOpenPreview}
                    />
                  ) : message.status !== "streaming" ? (
                    <DeepSpaceMarkdownRenderer
                      content={extractedSources.content}
                      messageId={message.id}
                      onVisualBlockChange={onVisualBlockChange}
                      onSaveVisualArtifact={onSaveVisualArtifact}
                      onImportGalleryAsset={onImportGalleryAsset}
                      onRetainGalleryAsset={onRetainGalleryAsset}
                      onOpenPreview={onOpenPreview}
                    />
                  ) : null}
                </motion.div>
              </AnimatePresence>

              {message.blocks?.length ? (
                <DeepSpaceRichContent
                  blocks={message.blocks}
                  content={message.content}
                  isStreaming={message.status === "streaming"}
                  messageId={message.id}
                  onVisualBlockChange={onVisualBlockChange}
                  onSaveVisualArtifact={onSaveVisualArtifact}
                  onImportGalleryAsset={onImportGalleryAsset}
                  onRetainGalleryAsset={onRetainGalleryAsset}
                />
              ) : null}

              {message.memoryUsed?.length ? (
                <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl border border-teal-600/25 bg-teal-50/85 px-3 py-2 text-[10px] text-teal-900 dark:border-cyan-400/20 dark:bg-cyan-400/[0.06] dark:text-cyan-100/80">
                  <Database size={12} className="text-teal-700 dark:text-cyan-300" />
                  <span className="font-semibold">Memory used</span>
                  {message.memoryUsed.map((memory) => (
                    <span
                      key={memory.id}
                      className="rounded-full border border-teal-600/20 bg-white/90 px-2 py-0.5 text-teal-900 dark:border-cyan-300/20 dark:bg-black/25 dark:text-cyan-100"
                    >
                      {memory.key}
                    </span>
                  ))}
                </div>
              ) : null}

              {message.error ? (
                <div className="deepspace-execution-error mt-6 mb-6 rounded-2xl border border-red-500/20 bg-red-500/5 p-4 text-sm shadow-lg shadow-red-500/5">
                  <div className="deepspace-execution-error-title mb-2 flex flex-wrap items-center justify-between gap-2 text-red-400">
                    <span className="flex min-w-0 items-center gap-2">
                      <AlertCircle size={14} />
                      <span className="text-[10px] font-black tracking-widest uppercase">
                        {getExecutionErrorHeading(message.error)}
                      </span>
                    </span>
                    {canRetryFailedPrompt && message.clientRequestId && onRetryFailedTurn ? (
                      <button
                        type="button"
                        disabled={isRetryingFailedPrompt || isRetryActionDisabled}
                        onClick={() => {
                          const requestId = message.clientRequestId;
                          if (requestId) onRetryFailedTurn(requestId);
                        }}
                        aria-label={
                          isRetryingFailedPrompt ? "Retrying failed prompt" : "Retry failed prompt"
                        }
                        title="Retry the saved prompt with its original attachments. If its checkpoint expired, completed actions may run again."
                        className="deepspace-execution-error-retry inline-flex shrink-0 items-center gap-1.5 rounded-full border border-red-300/20 bg-red-300/[0.08] px-2.5 py-1 text-[10px] font-semibold text-red-100/80 transition-colors hover:border-red-300/35 hover:bg-red-300/[0.14] hover:text-red-50 focus-visible:ring-2 focus-visible:ring-red-300/50 focus-visible:outline-none disabled:cursor-wait disabled:opacity-60"
                      >
                        {isRetryingFailedPrompt ? (
                          <AverQelLoader size={12} className="animate-spin" aria-hidden="true" />
                        ) : (
                          <RotateCw size={12} aria-hidden="true" />
                        )}
                        {isRetryingFailedPrompt ? "Retrying…" : "Retry"}
                      </button>
                    ) : null}
                  </div>
                  <p className="deepspace-execution-error-message font-semibold text-red-200/90">
                    {message.error.message}
                  </p>
                  <p className="deepspace-execution-error-code mt-1 font-mono text-[10px] text-red-400/50">
                    {message.error.code}
                  </p>
                </div>
              ) : null}
            </div>

            {(() => {
              if (message.status === "streaming" || pendingQuestion) return null;
              const chips = collectMessageWrapFiles({
                message,
                workspaceEntries,
                workspaceRoot,
              });
              if (chips.length === 0) return null;
              const openChip = onOpenWorkspaceFile ?? onOpenFileDiff;
              return (
                <div
                  className="mt-3.5 flex flex-wrap gap-1.5"
                  data-testid="deepspace-workspace-file-chips"
                  aria-label="Workspace files produced in this response"
                >
                  {chips.map((file) => {
                    const badge = workspaceFileBadge(file.name, file.mime_type);
                    const metaLabel =
                      file.size_bytes > 0
                        ? `${badge.label} · ${formatWorkspaceBytes(file.size_bytes)}`
                        : badge.label;
                    const artifact = file.artifact;
                    const canOpen = Boolean(
                      artifact ? onOpenArtifact || typeof document !== "undefined" : openChip,
                    );
                    return (
                      <button
                        key={`${artifact ? "artifact" : "file"}:${file.path}`}
                        type="button"
                        onClick={() => {
                          if (artifact) {
                            if (onOpenArtifact) {
                              onOpenArtifact(artifact);
                            } else {
                              document
                                .querySelector<HTMLElement>(
                                  `[data-deepspace-artifact-id="${artifact.id}"]`,
                                )
                                ?.scrollIntoView({ behavior: "smooth", block: "center" });
                            }
                            return;
                          }
                          openChip?.(file.path);
                        }}
                        disabled={!canOpen}
                        title={
                          artifact
                            ? `${file.name} — Click to preview artifact`
                            : `${file.path} — Click to preview in sidebar`
                        }
                        className="group inline-flex max-w-[235px] cursor-pointer items-center gap-2 rounded-xl border border-teal-700/25 bg-gradient-to-r from-white to-teal-50/70 px-2.5 py-1.5 text-left shadow-xs transition hover:border-teal-600/50 hover:bg-teal-50 disabled:cursor-default dark:border-white/12 dark:bg-[#171918] dark:bg-none dark:shadow-none dark:hover:border-cyan-400/40 dark:hover:bg-white/[0.06]"
                      >
                        <span
                          className={`inline-flex h-6 min-w-[1.75rem] shrink-0 items-center justify-center rounded-md border px-1 font-mono text-[9px] font-bold tracking-tight ${badge.badgeClass}`}
                        >
                          {badge.label}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[11px] font-semibold text-slate-900 dark:text-slate-100">
                            {file.name}
                          </span>
                          <span className="block truncate text-[10px] text-slate-500 dark:text-slate-400">
                            {metaLabel}
                          </span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              );
            })()}

            {message.status !== "streaming" ? (
              <div className="mt-5 flex flex-wrap items-center justify-between gap-3 text-[10px] font-bold text-slate-600 dark:text-slate-300">
                {showResponsePerformance ? (
                  <div
                    role="group"
                    aria-label="Response performance"
                    className="flex flex-wrap items-center gap-2"
                  >
                    <span
                      tabIndex={0}
                      title={speedDescription}
                      aria-label={`${speedLabel}. ${speedDescription}`}
                      className={THREAD_METRIC_PILL_CLASS}
                    >
                      <Activity size={11} aria-hidden="true" />
                      {speedLabel}
                    </span>
                    <span
                      tabIndex={0}
                      title="End-to-end time from the server beginning to handle this DeepSpace request to the first visible answer text. This includes routing, context preparation, provider waiting, and any reasoning or tool work before the answer."
                      aria-label={`Time to first token: ${ttftLabel}`}
                      className={THREAD_METRIC_PILL_CLASS}
                    >
                      <Timer size={11} aria-hidden="true" />
                      TTFT {ttftLabel}
                    </span>
                    {responseMetrics?.providerTimeToFirstOutputMs !== undefined ? (
                      <span
                        tabIndex={0}
                        title="Time from the first provider or connector request to its first output event, which may be reasoning, a tool call, or answer text. It is a connector-level measurement, not the provider's internal model-compute time; Codex timing includes local CLI startup or the backend ChatGPT request path."
                        aria-label={`Provider first output: ${providerFirstOutputLabel}`}
                        className={THREAD_METRIC_PILL_CLASS}
                      >
                        <Timer size={11} aria-hidden="true" />
                        Provider {providerFirstOutputLabel}
                      </span>
                    ) : null}
                  </div>
                ) : null}
                <div
                  className="flex shrink-0 items-center gap-2"
                  role="group"
                  aria-label="Response actions"
                >
                  {extractedSources.sources.length ? (
                    <DeepSpaceSourcesPanel sources={extractedSources.sources} />
                  ) : null}
                  <div
                    className="flex items-center gap-1.5 rounded-full border border-slate-200/90 bg-white/95 px-2 py-1 shadow-2xs backdrop-blur-sm dark:border-white/10 dark:bg-white/[0.06] dark:shadow-none"
                    ref={exportMenuRef}
                  >
                    {message.versionCount && message.versionCount > 1 && (
                      <div className="mr-3 flex items-center gap-3 border-r border-slate-200 pr-3 dark:border-white/10">
                        <button
                          type="button"
                          aria-label="Show previous response version"
                          onClick={() => {
                            const idx = (message.activeVersionIndex ?? 1) - 1;
                            if (idx > 0) {
                              const prev = message.versions?.find((v) => v.version_index === idx);
                              if (prev) onActivateVersion(message.id, prev.id);
                            }
                          }}
                          disabled={(message.activeVersionIndex ?? 1) <= 1}
                          className="hover:text-primary transition-colors disabled:opacity-20"
                        >
                          <ChevronLeft size={14} />
                        </button>
                        <span
                          aria-live="polite"
                          className="text-foreground font-mono text-[11px] tabular-nums"
                        >
                          {message.activeVersionIndex}
                          <span className="mx-1 opacity-30">/</span>
                          {message.versionCount}
                        </span>
                        <button
                          type="button"
                          aria-label="Show next response version"
                          onClick={() => {
                            const idx = (message.activeVersionIndex ?? 1) + 1;
                            if (idx <= (message.versionCount || 0)) {
                              const next = message.versions?.find((v) => v.version_index === idx);
                              if (next) onActivateVersion(message.id, next.id);
                            }
                          }}
                          disabled={
                            (message.activeVersionIndex ?? 1) >= (message.versionCount || 1)
                          }
                          className="hover:text-primary transition-colors disabled:opacity-20"
                        >
                          <ChevronRight size={14} />
                        </button>
                      </div>
                    )}

                    {/* 1. Helpful */}
                    <div className="group relative">
                      <button
                        type="button"
                        disabled={isSubmittingFeedback || feedbackState !== null}
                        onClick={() => submitFeedback(true)}
                        className={
                          feedbackState === "helpful"
                            ? "flex h-7 w-7 items-center justify-center rounded-full border border-emerald-600/35 bg-emerald-500/15 text-emerald-700 transition-all duration-200 dark:border-emerald-500/30 dark:bg-emerald-500/20 dark:text-emerald-400"
                            : ACTION_ICON_BUTTON_CLASS
                        }
                      >
                        <ThumbsUp size={12} />
                      </button>
                      <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                        <div className={ACTION_TOOLTIP_CLASS}>Helpful</div>
                      </div>
                    </div>

                    {/* 2. Needs work */}
                    <div className="group relative">
                      <button
                        type="button"
                        disabled={isSubmittingFeedback || feedbackState !== null}
                        onClick={() => submitFeedback(false)}
                        className={
                          feedbackState === "unhelpful"
                            ? "flex h-7 w-7 items-center justify-center rounded-full border border-red-600/35 bg-red-500/15 text-red-700 transition-all duration-200 dark:border-red-500/30 dark:bg-red-500/20 dark:text-red-400"
                            : ACTION_ICON_BUTTON_CLASS
                        }
                      >
                        <ThumbsDown size={12} />
                      </button>
                      <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                        <div className={ACTION_TOOLTIP_CLASS}>Needs Work</div>
                      </div>
                    </div>

                    {/* 3. Export */}
                    <div className="group relative">
                      <button
                        type="button"
                        ref={exportButtonRef}
                        aria-label="Export response"
                        aria-expanded={showExportMenu}
                        aria-controls={exportMenuId}
                        onClick={() => {
                          if (showExportMenu) {
                            closeExportMenu();
                          } else {
                            setExportMenuPosition(null);
                            setShowExportMenu(true);
                          }
                        }}
                        className={`${ACTION_ICON_BUTTON_CLASS} ${
                          showExportMenu
                            ? "bg-teal-100 text-teal-900 dark:bg-white/15 dark:text-white"
                            : ""
                        }`}
                      >
                        <Download size={12} />
                      </button>
                      {!showExportMenu ? (
                        <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                          <div className={ACTION_TOOLTIP_CLASS}>Export</div>
                        </div>
                      ) : null}

                      {showExportMenu
                        ? createPortal(
                            <div
                              id={exportMenuId}
                              ref={exportMenuOverlayRef}
                              role="group"
                              aria-label="Export format"
                              className="deepspace-export-menu border-border bg-background text-foreground fixed z-[1000] max-h-[calc(100dvh-1rem)] w-36 max-w-[calc(100vw-1rem)] overflow-y-auto rounded-xl border p-1 shadow-2xl"
                              style={{
                                top: exportMenuPosition?.top ?? 0,
                                left: exportMenuPosition?.left ?? 0,
                                visibility: exportMenuPosition ? "visible" : "hidden",
                              }}
                            >
                              <button
                                type="button"
                                onClick={() => {
                                  exportToMarkdown(message.content);
                                  closeExportMenu();
                                }}
                                className="text-foreground/80 hover:bg-surface-1 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] transition"
                              >
                                <FileCode size={12} className="text-cyan-600 dark:text-cyan-400" />{" "}
                                Markdown
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  exportToPDF(message.content);
                                  closeExportMenu();
                                }}
                                className="text-foreground/80 hover:bg-surface-1 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] transition"
                              >
                                <FileType size={12} className="text-rose-600 dark:text-rose-400" />{" "}
                                PDF
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  exportToDocx(message.content);
                                  closeExportMenu();
                                }}
                                className="text-foreground/80 hover:bg-surface-1 flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] transition"
                              >
                                <FileText
                                  size={12}
                                  className="text-indigo-600 dark:text-indigo-400"
                                />{" "}
                                DOCX
                              </button>
                            </div>,
                            document.body,
                          )
                        : null}
                    </div>

                    {/* 4. Report */}
                    <div className="group relative">
                      <button
                        type="button"
                        onClick={() => submitFeedback(false)}
                        className="flex h-7 w-7 items-center justify-center rounded-full text-slate-600 transition-all duration-200 hover:bg-red-500/10 hover:text-red-700 dark:text-white/55 dark:hover:text-red-400"
                      >
                        <Flag size={12} />
                      </button>
                      <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                        <div className={ACTION_TOOLTIP_CLASS}>Report</div>
                      </div>
                    </div>

                    {conversationId && onFork ? (
                      <div className="group relative">
                        <button
                          type="button"
                          onClick={() => void onFork(message.id)}
                          aria-label="Fork conversation from this response"
                          className={ACTION_ICON_BUTTON_CLASS}
                        >
                          <GitBranch size={12} />
                        </button>
                        <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                          <div className={ACTION_TOOLTIP_CLASS}>Fork here</div>
                        </div>
                      </div>
                    ) : null}

                    {conversationId && onRevert ? (
                      <div className="group relative">
                        <button
                          type="button"
                          onClick={() => void onRevert(message.id)}
                          aria-label="Revert workspace to this response"
                          className={ACTION_ICON_BUTTON_CLASS}
                        >
                          <History size={12} />
                        </button>
                        <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                          <div className={ACTION_TOOLTIP_CLASS}>Time-machine revert</div>
                        </div>
                      </div>
                    ) : null}

                    {/* 5. Files */}
                    <div className="group relative">
                      <button
                        type="button"
                        onClick={() => onOpenWorkspaceFiles?.()}
                        aria-label="Show workspace file changes"
                        disabled={!conversationId}
                        className={`${ACTION_ICON_BUTTON_CLASS} ${!conversationId ? "cursor-not-allowed opacity-30" : ""}`}
                      >
                        <Folder size={12} />
                      </button>
                      <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                        <div className={ACTION_TOOLTIP_CLASS}>Files</div>
                      </div>
                    </div>

                    <span
                      className="mx-1 h-4 w-[1px] bg-slate-200 dark:bg-white/12"
                      aria-hidden="true"
                    />

                    {/* 6. Copy */}
                    <div className="group relative">
                      <button
                        type="button"
                        onClick={handleCopy}
                        aria-label={copied ? "Copied" : "Copy"}
                        className={ACTION_ICON_BUTTON_CLASS}
                      >
                        {copied ? (
                          <Check size={12} className="text-emerald-600 dark:text-emerald-400" />
                        ) : (
                          <Copy size={12} />
                        )}
                      </button>
                      <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                        <div className={ACTION_TOOLTIP_CLASS}>{copied ? "Copied" : "Copy"}</div>
                      </div>
                    </div>

                    {/* 7. Regenerate */}
                    {isLast && (
                      <div className="group relative">
                        <button
                          type="button"
                          onClick={() => onRegenerate(message.id)}
                          aria-label="Regenerate response"
                          className={ACTION_ICON_BUTTON_CLASS}
                        >
                          <RotateCw size={12} />
                        </button>
                        <div className={ACTION_TOOLTIP_WRAPPER_CLASS}>
                          <div className={ACTION_TOOLTIP_CLASS}>Regenerate</div>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      </article>
    );
  },
  (previous, next) =>
    previous.isLast === next.isLast &&
    previous.isQueued === next.isQueued &&
    previous.canRetryFailedPrompt === next.canRetryFailedPrompt &&
    previous.isRetryingFailedPrompt === next.isRetryingFailedPrompt &&
    previous.isRetryActionDisabled === next.isRetryActionDisabled &&
    previous.onRetryFailedTurn === next.onRetryFailedTurn &&
    previous.workspaceEntries === next.workspaceEntries &&
    previous.workspaceRoot === next.workspaceRoot &&
    areMessageBubblesEqual(previous.message, next.message),
);

function areMessageBubblesEqual(previous: DeepSpaceMessage, next: DeepSpaceMessage): boolean {
  return (
    previous.clientRequestId === next.clientRequestId &&
    previous.id === next.id &&
    previous.role === next.role &&
    previous.content === next.content &&
    previous.rawContent === next.rawContent &&
    previous.createdAt === next.createdAt &&
    previous.status === next.status &&
    previous.thinkingContent === next.thinkingContent &&
    previous.error?.code === next.error?.code &&
    previous.error?.message === next.error?.message &&
    previous.activeVersionId === next.activeVersionId &&
    previous.activeVersionIndex === next.activeVersionIndex &&
    previous.versionCount === next.versionCount &&
    previous.versions === next.versions &&
    previous.isEditing === next.isEditing &&
    previous.draftContent === next.draftContent &&
    previous.metrics === next.metrics &&
    previous.agentSteps === next.agentSteps &&
    previous.timeline === next.timeline &&
    previous.blocks === next.blocks &&
    previous.structured === next.structured &&
    previous.mission === next.mission &&
    previous.compaction === next.compaction &&
    previous.memoryUsed === next.memoryUsed &&
    previous.artifacts === next.artifacts &&
    previous.workspaceFiles === next.workspaceFiles &&
    previous.mediaStatus === next.mediaStatus
  );
}

function estimateMessageHeight(message: DeepSpaceMessage): number {
  // Initial height estimate before ResizeObserver measures the actual DOM row.
  const bodyLength =
    (message.content?.length ?? 0) +
    (message.thinkingContent?.length ?? 0) +
    (message.error ? 80 : 0);
  const baseHeight = message.role === "user" ? 100 : 160;
  const lineHeight = message.role === "user" ? 22 : 24;
  const estimatedLines = Math.max(1, Math.ceil(bodyLength / (message.role === "user" ? 95 : 75)));
  const responseMetricsHeight =
    message.metrics?.tokensPerSecond !== undefined ||
    message.metrics?.timeToFirstTokenMs !== undefined
      ? 24
      : 0;
  const agentChromeHeight =
    (message.agentSteps?.length ?? 0) * 44 +
    (message.timeline?.length ?? 0) * 36 +
    (message.blocks?.length ?? 0) * 140 +
    (message.artifacts?.length ?? 0) * 56;
  return baseHeight + estimatedLines * lineHeight + responseMetricsHeight + agentChromeHeight;
}

function buildMessageLayout(
  messages: DeepSpaceMessage[],
  measuredHeights?: ReadonlyMap<string, number>,
): MessageLayout {
  const heights = new Array<number>(messages.length);
  const offsets = new Array<number>(messages.length);
  let runningTop = 0;

  for (let index = 0; index < messages.length; index += 1) {
    const message = messages[index];
    const measured = measuredHeights?.get(message.id);
    const height =
      measured !== undefined && measured > 0 ? measured : estimateMessageHeight(message);
    heights[index] = height;
    offsets[index] = runningTop;
    runningTop += height;
  }

  return {
    heights,
    offsets,
    totalHeight: runningTop,
  };
}

function findFirstVisibleIndex(offsets: number[], heights: number[], visibleStart: number): number {
  let low = 0;
  let high = offsets.length - 1;
  let result = offsets.length;

  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    const messageBottom = offsets[mid] + heights[mid];
    if (messageBottom >= visibleStart) {
      result = mid;
      high = mid - 1;
    } else {
      low = mid + 1;
    }
  }

  return result;
}

function findFirstInvisibleIndex(
  offsets: number[],
  visibleEnd: number,
  startIndex: number,
): number {
  let low = startIndex;
  let high = offsets.length - 1;
  let result = offsets.length;

  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    if (offsets[mid] < visibleEnd) {
      low = mid + 1;
    } else {
      result = mid;
      high = mid - 1;
    }
  }

  return result;
}

function buildWindowedMessages(
  messages: DeepSpaceMessage[],
  scrollMetrics: { scrollTop: number; viewportHeight: number } | null | undefined,
  measuredHeights?: ReadonlyMap<string, number>,
): MessageWindow {
  if (messages.length === 0) {
    return {
      startIndex: 0,
      endIndex: 0,
      topSpacerHeight: 0,
      bottomSpacerHeight: 0,
      visibleMessages: [],
    };
  }

  if (!scrollMetrics || messages.length <= VIRTUAL_WINDOW_MIN_MESSAGES) {
    return {
      startIndex: 0,
      endIndex: messages.length,
      topSpacerHeight: 0,
      bottomSpacerHeight: 0,
      visibleMessages: messages,
    };
  }

  const { heights, offsets, totalHeight } = buildMessageLayout(messages, measuredHeights);
  const visibleStart = Math.max(0, scrollMetrics.scrollTop);
  const visibleEnd = Math.min(totalHeight, scrollMetrics.scrollTop + scrollMetrics.viewportHeight);

  const rawStart = findFirstVisibleIndex(offsets, heights, visibleStart);
  if (rawStart >= messages.length) {
    const startIndex = Math.max(0, messages.length - 1 - VIRTUAL_WINDOW_OVERSCAN_ROWS);
    return {
      startIndex,
      endIndex: messages.length,
      topSpacerHeight: offsets[startIndex] ?? 0,
      bottomSpacerHeight: 0,
      visibleMessages: messages.slice(startIndex),
    };
  }

  const rawEnd = findFirstInvisibleIndex(offsets, visibleEnd, rawStart);
  const startIndex = Math.max(0, rawStart - VIRTUAL_WINDOW_OVERSCAN_ROWS);
  const clampedRawEnd = Math.max(rawStart + 1, rawEnd);
  const endIndex = Math.min(messages.length, clampedRawEnd + VIRTUAL_WINDOW_OVERSCAN_ROWS);

  const lastVisibleIndex = Math.min(messages.length - 1, endIndex - 1);
  return {
    startIndex,
    endIndex,
    topSpacerHeight: offsets[startIndex] ?? 0,
    bottomSpacerHeight: Math.max(
      0,
      totalHeight - (offsets[lastVisibleIndex] ?? 0) - (heights[lastVisibleIndex] ?? 0),
    ),
    visibleMessages: messages.slice(startIndex, endIndex),
  };
}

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
