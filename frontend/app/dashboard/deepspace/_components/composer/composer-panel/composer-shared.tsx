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
} from "../../../_lib/api/voice-api";
import ProviderLogo from "@/app/components/providers/display/ProviderLogo";
import {
  formatReasoningEffortLabel,
  reasoningOptionsForModel,
} from "../../../_lib/streaming/reasoning-options";
import type { TaskProgress } from "../../../_lib/streaming/task-progress";
import type { AgentMode } from "../../../_lib/api/agent-mode-api";
import type { Workspace } from "../../../_lib/workspace/workspace-api";
import DeepSpaceAgentModeMenu from "../DeepSpaceAgentModeMenu";
import DeepSpaceWorkspaceMenu from "../DeepSpaceWorkspaceMenu";
import {
  formatLineRangeLabel,
  type LineReviewComment,
} from "../../../_lib/modules/review-comments";
import DeepSpaceTaskPlanDrawer from "../../panels/DeepSpaceTaskPlanDrawer";
import DeepSpaceSkillReference from "../DeepSpaceSkillReference";
import DeepSpaceFileMentions from "../DeepSpaceFileMentions";
import DeepSpaceSlashMenu from "../DeepSpaceSlashMenu";
import {
  ASK_DEEPSPACE_EVENT,
  insertSelectionIntoQuery,
  type AskDeepSeekDetail,
} from "../../../_lib/modules/ask-selection";

export type ReasoningEffort = string;

export interface DeepSpaceComposerProps {
  showScrollToLatest?: boolean;
  onScrollToLatest?: () => void;
  conversationId?: string | null;
  promptHistory?: string[];
  query: string;
  isStreaming: boolean;
  showActiveResponseControls?: boolean;
  stopping?: boolean;
  taskProgress?: TaskProgress | null;
  onQueryChange: (value: string) => void;
  onSubmit: (attachmentFileIds?: string[]) => void;
  editingQueuedTurnId?: string | null;
  onEditQueuedTurn?: (clientRequestId: string) => void;
  onCancelQueueEdit?: () => void;
  onSaveQueueEdit?: (clientRequestId: string, message: string) => Promise<boolean>;
  onStop: () => void;
  onSteer?: () => void;
  queuedTurns?: Array<{
    clientRequestId: string;
    regenerateMessageId?: string | null;
    prompt: string;
    status: string;
  }>;
  queuePaused?: boolean;
  queueAction?: string | null;
  onCancelQueuedTurn?: (clientRequestId: string) => void;
  onSteerQueuedTurn?: (clientRequestId: string) => void;
  onResumeQueue?: () => void;
  onRetryFailedTurn?: (clientRequestId: string) => void;
  resumableCheckpoint?: {
    turnNumber: number;
    roundIndex: number;
    lastTool?: string | null;
    reason?: string | null;
  } | null;
  onResumeCheckpoint?: () => void;
  onDismissCheckpoint?: () => void;
  onOpenHandoff?: () => void;
  reviewComments?: LineReviewComment[];
  onRemoveReviewComment?: (id: string) => void;
  onClearReviewComments?: () => void;
  changedFiles?: Array<{ path: string; additions: number; deletions: number }>;
  onOpenFileDiff?: (path: string) => void;
  modelName?: string | null;
  selectedProviderId?: string | null;
  reasoningEffort?: ReasoningEffort | null;
  onReasoningEffortChange?: (value: ReasoningEffort | null) => void;
  availableModels?: Array<{
    providerId: string;
    providerName?: string;
    providerType?: string;
    modelName: string;
    displayName: string;
    quantization?: string | null;
    contextWindow?: number | null;
    contextWindowSource?: string | null;
    supportedReasoningEfforts?: string[];
    supportsReasoning?: boolean;
    reasoningCapabilitiesKnown?: boolean;
    reasoningToggleOnly?: boolean;
    reasoningAlwaysOn?: boolean;
    canDisableReasoning?: boolean;
  }>;
  onModelSelect?: (providerId: string, modelName: string) => void;
  contextUsedTokens?: number | null;
  contextLimit?: number | null;
  contextRemainingTokens?: number | null;
  safeRemainingTokens?: number | null;
  sessionInputTokens?: number | null;
  sessionOutputTokens?: number | null;
  sessionTotalTokens?: number | null;
  requestInputTokens?: number | null;
  requestOutputTokens?: number | null;
  requestInputTokensSource?: string | null;
  requestOutputTokensSource?: string | null;
  liveTokensPerSecond?: number | null;
  reservedOutputTokens?: number | null;
  maxOutputTokens?: number | null;
  contextStatus?: string | null;
  contextCompacted?: boolean;
  contextEpoch?: number | null;
  contextEpochReason?: string | null;
  contextSourceUpdates?: string[];
  userVisibleInputTokens?: number | null;
  userVisibleOutputTokens?: number | null;
  conversationVisibleTokens?: number | null;
  promptCacheMode?: string | null;
  promptCacheEligible?: boolean;
  promptCacheStatus?: string | null;
  systemContextTokens?: number | null;
  toolSchemaTokens?: number | null;
  toolResultTokens?: number | null;
  toolCallRequired?: boolean | null;
  toolCallingSupported?: boolean | null;
  toolRequirementSatisfied?: boolean | null;
  toolCallRecoveryRetries?: number | null;
  toolSchemaNames?: string[];
  toolChoiceHistory?: Array<{
    round: number;
    choice: string | null;
    tools: string[];
  }>;
  adaptiveHistoryBudgetTokens?: number | null;
  adaptiveToolResultBudgetTokens?: number | null;
  uncachedInputTokens?: number | null;
  providerUsage?: {
    input_tokens?: number | null;
    output_tokens?: number | null;
    reasoning_tokens?: number | null;
    cached_input_tokens?: number | null;
    cache_write_input_tokens?: number | null;
    cost_usd?: number | null;
    usage_source?: string;
  } | null;
  providerUsageScope?: string | null;
  providerUsageRoundCount?: number | null;
  providerTurnUsage?: {
    input_tokens?: number | null;
    output_tokens?: number | null;
    reasoning_tokens?: number | null;
    cached_input_tokens?: number | null;
    cache_write_input_tokens?: number | null;
    cost_usd?: number | null;
    usage_source?: string;
  } | null;
  sessionStats?: {
    providerName?: string | null;
    modelName?: string | null;
    messageCount: number;
    userMessageCount: number;
    assistantMessageCount: number;
    reasoningTokens: number;
    cacheReadTokens: number;
    cacheWriteTokens: number;
    totalCostUsd: number;
    sessionCreatedAt?: string | null;
    lastActivityAt?: string | null;
  } | null;
  tokenCategorySource?: string | null;
  runtimePhase?: DeepSpaceRuntimePhase;
  activeToolName?: string | null;
  hasRuntimeError?: boolean;
  planModeActive?: boolean;
  onPlanModeChange?: (active: boolean) => void;
  sandboxMode?: string | null;
  sandboxEffectiveMode?: string | null;
  sandboxModeLimited?: boolean;
  sandboxModeLimitReason?: string | null;
  onSandboxModeChange?: (mode: string) => void;
  /** The workspaces the user holds. */
  workspaces?: Workspace[];
  /** The workspace the conversation works in. */
  workspace?: Workspace | null;
  /** Called when the user picks another workspace. */
  onWorkspaceChange?: (workspace: string) => void;
  /** Called when the user asks for a new workspace. */
  onCreateWorkspace?: (name: string, path?: string) => void;
  /** Called when the user asks to remove a workspace. */
  onDeleteWorkspace?: (workspaceId: string) => void;
  /** Whether a new workspace is being created. */
  creatingWorkspace?: boolean;
  /** The agent modes the deployment offers. */
  agentModes?: AgentMode[];
  /** The agent mode the conversation runs in. */
  agentMode?: string | null;
  /** The default mode configured for new conversations. */
  defaultAgentMode?: string;
  /** Called when the user picks another agent mode. */
  onAgentModeChange?: (mode: string) => void;
  agentTreeOpen?: boolean;
  sidePanelOpen?: boolean;
  modelSelectionMode?: "auto" | "manual";
  onModelSelectionModeChange?: (mode: "auto" | "manual") => void;
  onAgentTreeToggle?: () => void;
  onSidePanelToggle?: () => void;
  /** Interactive pending approval or ask-user card docked right above the composer. */
  dockedPrompt?: ReactNode;
}

export type ComposerExtractionStatus = {
  state: "processing" | "extracted" | "no_text" | "unavailable" | "not_attempted";
  ocr_used: boolean;
};

export type ComposerAttachment = {
  id: string;
  name: string;
  type: string;
  size: number;
  previewUrl?: string;
  status: "uploading" | "processing" | "ready" | "error";
  error?: string;
  loaded?: number;
  file?: File;
  uploadId?: string;
  extractionStatus?: ComposerExtractionStatus | null;
  checksumSha256?: string | null;
  contentRef?: { sha256?: string; size_bytes?: number } | null;
};

export function attachmentExtractionLabel(
  status: ComposerExtractionStatus | null | undefined,
): string | null {
  if (!status || status.state === "not_attempted") return null;
  if (status.state === "processing") return "Uploaded · reading text";
  if (status.state === "extracted")
    return status.ocr_used ? "Text extracted · OCR used" : "Text extracted";
  if (status.state === "no_text") return "No readable text found";
  return "Text extraction unavailable";
}

export function formatAttachmentBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${Math.round(kb)} KB`;
  const mb = kb / 1024;
  return `${mb >= 10 ? Math.round(mb) : mb.toFixed(1)} MB`;
}

export function renderAttachmentFileIcon(item: ComposerAttachment): ReactNode {
  const mime = (item.type || "").toLowerCase();
  const ext = item.name.split(".").pop()?.toLowerCase() ?? "";

  if (
    mime.startsWith("image/") ||
    ["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "ico", "heic", "avif"].includes(ext)
  ) {
    return <FileImage className="h-[18px] w-[18px] text-sky-500 dark:text-sky-400" />;
  }
  if (mime.startsWith("video/") || ["mp4", "mov", "webm", "mkv", "avi", "m4v"].includes(ext)) {
    return <FileVideo className="h-[18px] w-[18px] text-purple-500 dark:text-purple-400" />;
  }
  if (mime.startsWith("audio/") || ["mp3", "wav", "ogg", "flac", "m4a", "aac"].includes(ext)) {
    return <FileAudio className="h-[18px] w-[18px] text-pink-500 dark:text-pink-400" />;
  }
  if (
    ["csv", "xls", "xlsx", "tsv", "ods"].includes(ext) ||
    mime.includes("spreadsheet") ||
    mime === "text/csv"
  ) {
    return <FileSpreadsheet className="h-[18px] w-[18px] text-emerald-500 dark:text-emerald-400" />;
  }
  if (
    ["zip", "tar", "gz", "tgz", "7z", "rar", "bz2", "xz"].includes(ext) ||
    mime.includes("zip") ||
    mime.includes("compressed") ||
    mime.includes("archive")
  ) {
    return <FileArchive className="h-[18px] w-[18px] text-amber-500 dark:text-amber-400" />;
  }
  if (
    [
      "ts",
      "tsx",
      "js",
      "jsx",
      "mjs",
      "cjs",
      "py",
      "rs",
      "go",
      "java",
      "c",
      "cpp",
      "h",
      "hpp",
      "cs",
      "rb",
      "php",
      "swift",
      "kt",
      "css",
      "scss",
      "html",
      "json",
      "yaml",
      "yml",
      "toml",
      "xml",
      "sql",
      "sh",
      "bash",
      "zsh",
    ].includes(ext)
  ) {
    return <FileCode2 className="h-[18px] w-[18px] text-violet-500 dark:text-violet-400" />;
  }
  if (
    mime === "application/pdf" ||
    mime.startsWith("text/") ||
    ["pdf", "txt", "log", "md", "markdown", "doc", "docx", "rtf"].includes(ext)
  ) {
    return <FileText className="h-[18px] w-[18px] text-zinc-600 dark:text-zinc-300" />;
  }
  return <FileIcon className="h-[18px] w-[18px] text-zinc-500 dark:text-zinc-400" />;
}

export type AttachmentTooltipKind =
  | "files"
  | "clipboard"
  | "camera"
  | "library"
  | "plan"
  | "agent-tree"
  | "workspace"
  | "agent-mode"
  | "sandbox";

export type ActiveAttachmentTooltip = {
  kind: AttachmentTooltipKind;
  id: string;
  label: string;
  anchor: HTMLButtonElement;
  left: number;
  top: number;
};

export type DeepSpaceRuntimePhase =
  | "idle"
  | "typing"
  | "submitting"
  | "thinking"
  | "tool_calling"
  | "receiving"
  | "completed"
  | "error";

export const attachmentTooltipClassName =
  "averqel-tooltip-surface pointer-events-none fixed z-[10000] max-w-[min(18rem,calc(100vw-1.5rem))] -translate-y-full rounded-xl border px-3 py-2 text-left text-[11px] leading-4 font-semibold whitespace-normal shadow-xl";

export function getAttachmentTooltipPosition(anchor: HTMLButtonElement) {
  const bounds = anchor.getBoundingClientRect();
  const maxWidth = Math.min(288, Math.max(0, window.innerWidth - 24));
  const maxLeft = Math.max(12, window.innerWidth - maxWidth - 12);

  return {
    left: Math.min(Math.max(bounds.left, 12), maxLeft),
    top: Math.max(12, bounds.top - 8),
  };
}

export function SendIcon() {
  return <ArrowUp className="h-[18px] w-[18px]" strokeWidth={2.5} />;
}

export function resizeComposerTextarea(textarea: HTMLTextAreaElement) {
  const computedStyle = window.getComputedStyle(textarea);
  const px = (value: string) => Number.parseFloat(value) || 0;
  const lineHeight = px(computedStyle.lineHeight) || 24;
  const verticalPadding = px(computedStyle.paddingTop) + px(computedStyle.paddingBottom);
  const verticalBorder = px(computedStyle.borderTopWidth) + px(computedStyle.borderBottomWidth);
  const maxHeight = lineHeight * 5 + verticalPadding + verticalBorder;

  textarea.style.height = "auto";
  const contentHeight = textarea.scrollHeight + verticalBorder;
  textarea.style.height = `${Math.min(contentHeight, maxHeight)}px`;
  textarea.style.overflowY = contentHeight > maxHeight ? "auto" : "hidden";
}

export function StopIcon() {
  return <Square className="h-4 w-4 fill-current" strokeWidth={2.5} />;
}
