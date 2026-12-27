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

import DeepSpaceThinkingPanel from "../DeepSpaceThinkingPanel";
import DeepSpacePlanReviewCard from "../cards/DeepSpacePlanReviewCard";
import DeepSpaceQuestionCard, {
  type MCPConnectionPromptOption,
} from "../cards/DeepSpaceQuestionCard";
import DeepSpaceMarkdownRenderer from "../visuals/DeepSpaceMarkdownRenderer";
import DeepSpaceSourcesPanel, { extractDeepSpaceSources } from "../panels/DeepSpaceSourcesPanel";
import DeepSpaceMediaArtifacts from "../library/DeepSpaceMediaArtifacts";
import DeepSpaceRichContent from "../visuals/DeepSpaceRichContent";
import DeepSpaceStartCards from "../cards/DeepSpaceStartCards";
import DeepSpaceApprovalCard from "../cards/DeepSpaceApprovalCard";
import type {
  GalleryAssetRef,
  GalleryAssetRetention,
} from "../../../query/_components/blocks/GalleryBlock";

import { extractStructuredQuestions } from "../../_lib/deepspace-thread";
import type {
  DeepSpaceMediaArtifact,
  DeepSpaceMessage,
  StructuredBlock,
} from "../../_lib/streaming/deepspace-stream";
import type { TerminalShell, WorkspaceEntry } from "../../_lib/workspace/workspace-panel-api";
import { collectMessageWrapFiles } from "../../_lib/workspace/workspace-wrap-files";
import { formatWorkspaceBytes, workspaceFileBadge } from "../library/DeepSpaceLibraryFormats";

export const LARGE_THREAD_THRESHOLD = 28;
export const RECENT_MESSAGE_WINDOW = 14;
export const HISTORY_REVEAL_BATCH = 20;
export const HISTORY_SCROLL_THRESHOLD = 200;
export const VIRTUAL_WINDOW_MIN_MESSAGES = 6;
export const VIRTUAL_WINDOW_OVERSCAN_ROWS = 2;
export const EMPTY_RETRYABLE_REQUEST_IDS: ReadonlySet<string> = new Set();
export const THREAD_METRIC_PILL_CLASS =
  "inline-flex items-center gap-1.5 rounded-full border border-slate-200/90 bg-white/95 px-2.5 py-1 font-medium text-slate-700 shadow-2xs outline-none focus-visible:ring-2 focus-visible:ring-teal-500/50 dark:border-white/10 dark:bg-white/[0.06] dark:text-slate-300 dark:shadow-none dark:focus-visible:ring-cyan-300/50";
export const ACTION_ICON_BUTTON_CLASS =
  "flex h-7 w-7 items-center justify-center rounded-full text-slate-600 transition-all duration-200 hover:bg-teal-50 hover:text-teal-900 dark:text-white/55 dark:hover:bg-white/10 dark:hover:text-white";
export const ACTION_TOOLTIP_WRAPPER_CLASS =
  "pointer-events-none absolute bottom-full left-1/2 z-50 mb-2 -translate-x-1/2 opacity-0 transition-all duration-200 group-hover:pointer-events-auto group-hover:mb-3 group-hover:opacity-100";
export const ACTION_TOOLTIP_CLASS =
  "rounded-md border border-slate-200 bg-white/95 px-2 py-1 text-[9px] font-bold tracking-wider whitespace-nowrap text-slate-900 uppercase shadow-xl backdrop-blur-sm dark:border-white/10 dark:bg-slate-950/95 dark:text-white";
export const ROTATING_PROMPT_BANK = [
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
export const ROTATING_WELCOME_STATUSES = [
  "READY TO WORK",
  "READY TO STREAM IDEAS",
  "READY TO FIND CLARITY",
  "READY TO SEARCH",
  "READY TO OBSERVE DETAILS",
  "READY TO EXPLORE",
] as const;
export const PROMPT_MOTION_EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];
export const PROMPT_MOTION_VARIANTS = [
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

export function getPromptMotionVariant(prompt: string, index: number, rotation: number) {
  let hash = Math.imul(rotation + 1, 0x45d9f3b) ^ Math.imul(index + 1, 0x27d4eb2d);
  for (let offset = 0; offset < prompt.length; offset += 1) {
    hash = Math.imul(hash ^ prompt.charCodeAt(offset), 16777619);
  }
  return PROMPT_MOTION_VARIANTS[(hash >>> 0) % PROMPT_MOTION_VARIANTS.length];
}

export function getExecutionErrorHeading(error: NonNullable<DeepSpaceMessage["error"]>): string {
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

export function formatUserName(value?: string | null): string {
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

export interface DeepSpaceThreadProps {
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
    preview: Omit<import("../../_lib/streaming/deepspace-stream").DeepSpacePreviewRequest, "seq">,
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

export type MessageWindow = {
  startIndex: number;
  endIndex: number;
  topSpacerHeight: number;
  bottomSpacerHeight: number;
  visibleMessages: DeepSpaceMessage[];
};

export type MessageLayout = {
  heights: number[];
  offsets: number[];
  totalHeight: number;
};

export const QuestionCard = DeepSpaceQuestionCard;

export function ResponseLoadingIndicator() {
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
