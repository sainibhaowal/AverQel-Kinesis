"use client";

import { AverQelLoader } from "@/app/components/ui/AverQelLoading";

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
} from "../_lib/voice-api";
import ProviderLogo from "@/app/components/providers/ProviderLogo";
import { formatReasoningEffortLabel, reasoningOptionsForModel } from "../_lib/reasoning-options";
import type { TaskProgress } from "../_lib/task-progress";
import type { AgentMode } from "../_lib/agent-mode-api";
import type { Workspace } from "../_lib/workspace-api";
import DeepSpaceAgentModeMenu from "./DeepSpaceAgentModeMenu";
import DeepSpaceWorkspaceMenu from "./DeepSpaceWorkspaceMenu";
import { formatLineRangeLabel, type LineReviewComment } from "../_lib/review-comments";
import DeepSpaceTaskPlanDrawer from "./DeepSpaceTaskPlanDrawer";
import DeepSpaceSkillReference from "./DeepSpaceSkillReference";
import DeepSpaceFileMentions from "./DeepSpaceFileMentions";
import DeepSpaceSlashMenu from "./DeepSpaceSlashMenu";
import {
  ASK_DEEPSPACE_EVENT,
  insertSelectionIntoQuery,
  type AskDeepSeekDetail,
} from "../_lib/ask-selection";

type ReasoningEffort = string;

interface DeepSpaceComposerProps {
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

type ComposerExtractionStatus = {
  state: "processing" | "extracted" | "no_text" | "unavailable" | "not_attempted";
  ocr_used: boolean;
};

type ComposerAttachment = {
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

function attachmentExtractionLabel(
  status: ComposerExtractionStatus | null | undefined,
): string | null {
  if (!status || status.state === "not_attempted") return null;
  if (status.state === "processing") return "Uploaded · reading text";
  if (status.state === "extracted")
    return status.ocr_used ? "Text extracted · OCR used" : "Text extracted";
  if (status.state === "no_text") return "No readable text found";
  return "Text extraction unavailable";
}

function formatAttachmentBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${Math.round(kb)} KB`;
  const mb = kb / 1024;
  return `${mb >= 10 ? Math.round(mb) : mb.toFixed(1)} MB`;
}

function renderAttachmentFileIcon(item: ComposerAttachment): ReactNode {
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

type AttachmentTooltipKind =
  | "files"
  | "clipboard"
  | "camera"
  | "library"
  | "plan"
  | "agent-tree"
  | "workspace"
  | "agent-mode"
  | "sandbox";

type ActiveAttachmentTooltip = {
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

const attachmentTooltipClassName =
  "averqel-tooltip-surface pointer-events-none fixed z-[10000] max-w-[min(18rem,calc(100vw-1.5rem))] -translate-y-full rounded-xl border px-3 py-2 text-left text-[11px] leading-4 font-semibold whitespace-normal shadow-xl";

function getAttachmentTooltipPosition(anchor: HTMLButtonElement) {
  const bounds = anchor.getBoundingClientRect();
  const maxWidth = Math.min(288, Math.max(0, window.innerWidth - 24));
  const maxLeft = Math.max(12, window.innerWidth - maxWidth - 12);

  return {
    left: Math.min(Math.max(bounds.left, 12), maxLeft),
    top: Math.max(12, bounds.top - 8),
  };
}

function SendIcon() {
  return <ArrowUp className="h-[18px] w-[18px]" strokeWidth={2.5} />;
}

function resizeComposerTextarea(textarea: HTMLTextAreaElement) {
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

function StopIcon() {
  return <Square className="h-4 w-4 fill-current" strokeWidth={2.5} />;
}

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
  const shouldShowActiveResponseControls = showActiveResponseControls ?? isStreaming;
  const reduceMotion = useReducedMotion();
  const [modelDropdownOpen, setModelDropdownOpen] = useState(false);
  const [composerSelectionStart, setComposerSelectionStart] = useState<number | null>(null);
  const [modelSearch, setModelSearch] = useState("");
  const [modelGroupExpansion, setModelGroupExpansion] = useState<{
    search: string;
    providerId: string | null;
  } | null>(null);
  const [reasoningDropdownOpen, setReasoningDropdownOpen] = useState(false);
  const [sandboxDropdownOpen, setSandboxDropdownOpen] = useState(false);
  const [actionsMenuOpen, setActionsMenuOpen] = useState(false);
  const actionsMenuRef = useRef<HTMLDivElement | null>(null);
  const [queueSplitMenuOpen, setQueueSplitMenuOpen] = useState(false);
  const queueSplitMenuRef = useRef<HTMLDivElement | null>(null);
  const [runningAction, setRunningAction] = useState<string | null>(null);
  const [isRecordingVoice, setIsRecordingVoice] = useState(false);
  const [isTranscribingVoice, setIsTranscribingVoice] = useState(false);
  const [voiceLevels, setVoiceLevels] = useState<number[]>(() => Array(14).fill(0.18));
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [liveVoicePreview, setLiveVoicePreview] = useState("");
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const voiceChunksRef = useRef<Blob[]>([]);
  const voiceSocketRef = useRef<WebSocket | null>(null);
  const voiceProcessorRef = useRef<ScriptProcessorNode | null>(null);
  const voiceStreamRef = useRef<MediaStream | null>(null);
  const voiceBaseQueryRef = useRef("");
  const voiceCommittedRef = useRef("");
  const audioContextRef = useRef<AudioContext | null>(null);
  const voiceRafRef = useRef<number | null>(null);
  const voiceTimerRef = useRef<number | null>(null);
  const queryRef = useRef(query);
  queryRef.current = query;

  const stopVoiceMeters = useCallback(() => {
    if (voiceRafRef.current !== null) {
      window.cancelAnimationFrame(voiceRafRef.current);
      voiceRafRef.current = null;
    }
    if (voiceTimerRef.current !== null) {
      window.clearInterval(voiceTimerRef.current);
      voiceTimerRef.current = null;
    }
    if (voiceProcessorRef.current) {
      try {
        voiceProcessorRef.current.disconnect();
      } catch {
        // ignore
      }
      voiceProcessorRef.current = null;
    }
    if (audioContextRef.current) {
      void audioContextRef.current.close().catch(() => undefined);
      audioContextRef.current = null;
    }
    if (voiceStreamRef.current) {
      voiceStreamRef.current.getTracks().forEach((track) => track.stop());
      voiceStreamRef.current = null;
    }
    setVoiceLevels(Array(14).fill(0.18));
    setLiveVoicePreview("");
  }, []);

  useEffect(() => {
    return () => {
      stopVoiceMeters();
      if (voiceSocketRef.current) {
        try {
          voiceSocketRef.current.close();
        } catch {
          // ignore
        }
        voiceSocketRef.current = null;
      }
    };
  }, [stopVoiceMeters]);

  const toggleVoiceDictation = useCallback(async () => {
    if (isTranscribingVoice) return;
    if (isRecordingVoice) {
      stopVoiceMeters();
      setIsRecordingVoice(false);
      if (voiceSocketRef.current) {
        const ws = voiceSocketRef.current;
        if (ws.readyState === WebSocket.OPEN) {
          try {
            ws.send(JSON.stringify({ type: "stop" }));
          } catch {
            ws.close();
          }
        } else {
          ws.close();
        }
        voiceSocketRef.current = null;
        return;
      }
      if (mediaRecorderRef.current) {
        mediaRecorderRef.current.stop();
      }
      return;
    }
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      toast.error("Voice recording is not supported in this browser.");
      return;
    }
    try {
      const voiceStatus = await getVoiceStatus();
      if (!voiceStatus.available) {
        toast.error(
          "Voice dictation is not configured. Add a Google or OpenAI provider in settings.",
        );
        return;
      }

      if (voiceStatus.streaming) {
        if (!voiceStatus.model_ready) {
          setIsTranscribingVoice(true);
          try {
            await setupSherpaVoice();
          } finally {
            setIsTranscribingVoice(false);
          }
        }

        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        voiceStreamRef.current = stream;
        setRecordingSeconds(0);
        setLiveVoicePreview("");
        voiceBaseQueryRef.current = queryRef.current.trimEnd();
        voiceCommittedRef.current = "";

        const ws = new WebSocket(voiceStreamWebSocketUrl());
        ws.binaryType = "arraybuffer";
        voiceSocketRef.current = ws;

        const joinPrompt = (partial: string) => {
          const parts = [voiceBaseQueryRef.current, voiceCommittedRef.current, partial]
            .map((p) => p.trim())
            .filter(Boolean);
          onQueryChange(parts.join(" "));
        };

        ws.onmessage = (event) => {
          if (typeof event.data !== "string") return;
          try {
            const msg = JSON.parse(event.data) as {
              type?: string;
              text?: string;
              message?: string;
            };
            if (msg.type === "partial" && typeof msg.text === "string") {
              setLiveVoicePreview(msg.text);
              joinPrompt(msg.text);
            } else if (msg.type === "final" && typeof msg.text === "string") {
              voiceCommittedRef.current = [voiceCommittedRef.current, msg.text.trim()]
                .filter(Boolean)
                .join(" ");
              setLiveVoicePreview("");
              joinPrompt("");
            } else if (msg.type === "done") {
              ws.close();
            } else if (msg.type === "error") {
              toast.error(msg.message || "Voice streaming failed.");
              stopVoiceMeters();
              setIsRecordingVoice(false);
              ws.close();
            }
          } catch {
            // ignore malformed frame
          }
        };

        ws.onerror = () => {
          toast.error("Local voice stream connection failed.");
          stopVoiceMeters();
          setIsRecordingVoice(false);
        };

        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        const ctx = new AudioCtx();
        if (ctx.state === "suspended") {
          void ctx.resume().catch(() => undefined);
        }
        audioContextRef.current = ctx;
        const source = ctx.createMediaStreamSource(stream);

        // Waveform meter
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 64;
        analyser.smoothingTimeConstant = 0.7;
        source.connect(analyser);
        const bins = new Uint8Array(analyser.frequencyBinCount);
        const barCount = 14;
        const tick = () => {
          analyser.getByteFrequencyData(bins);
          const nextLevels: number[] = [];
          const step = Math.max(1, Math.floor(bins.length / barCount));
          for (let i = 0; i < barCount; i += 1) {
            const raw = bins[Math.min(bins.length - 1, i * step)] ?? 0;
            nextLevels.push(Math.max(0.18, Math.min(1, raw / 160)));
          }
          setVoiceLevels(nextLevels);
          voiceRafRef.current = window.requestAnimationFrame(tick);
        };
        voiceRafRef.current = window.requestAnimationFrame(tick);

        // 16 kHz mono PCM streamer
        const processor = ctx.createScriptProcessor(2048, 1, 1);
        voiceProcessorRef.current = processor;
        const inputRate = ctx.sampleRate || 48000;
        const targetRate = 16000;
        processor.onaudioprocess = (ev) => {
          if (ws.readyState !== WebSocket.OPEN) return;
          const input = ev.inputBuffer.getChannelData(0);
          if (inputRate === targetRate) {
            ws.send(new Float32Array(input).buffer);
            return;
          }
          const ratio = inputRate / targetRate;
          const outLen = Math.max(1, Math.floor(input.length / ratio));
          const resampled = new Float32Array(outLen);
          for (let i = 0; i < outLen; i += 1) {
            const idx = i * ratio;
            const lo = Math.floor(idx);
            const hi = Math.min(input.length - 1, lo + 1);
            const frac = idx - lo;
            resampled[i] = input[lo] * (1 - frac) + input[hi] * frac;
          }
          ws.send(resampled.buffer);
        };
        source.connect(processor);
        processor.connect(ctx.destination);

        voiceTimerRef.current = window.setInterval(() => {
          setRecordingSeconds((prev) => prev + 1);
        }, 1000);
        setIsRecordingVoice(true);
        return;
      }

      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      voiceChunksRef.current = [];
      setRecordingSeconds(0);

      try {
        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (AudioCtx) {
          const ctx = new AudioCtx();
          if (ctx.state === "suspended") {
            void ctx.resume().catch(() => undefined);
          }
          const source = ctx.createMediaStreamSource(stream);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 64;
          analyser.smoothingTimeConstant = 0.7;
          source.connect(analyser);
          audioContextRef.current = ctx;
          const bins = new Uint8Array(analyser.frequencyBinCount);
          const barCount = 14;
          const tick = () => {
            analyser.getByteFrequencyData(bins);
            const nextLevels: number[] = [];
            const step = Math.max(1, Math.floor(bins.length / barCount));
            for (let i = 0; i < barCount; i += 1) {
              const raw = bins[Math.min(bins.length - 1, i * step)] ?? 0;
              nextLevels.push(Math.max(0.18, Math.min(1, raw / 160)));
            }
            setVoiceLevels(nextLevels);
            voiceRafRef.current = window.requestAnimationFrame(tick);
          };
          voiceRafRef.current = window.requestAnimationFrame(tick);
        }
      } catch {
        // Fallback: keep baseline bars if Web Audio API is unavailable
      }

      voiceTimerRef.current = window.setInterval(() => {
        setRecordingSeconds((prev) => prev + 1);
      }, 1000);

      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          voiceChunksRef.current.push(event.data);
        }
      };
      recorder.onstop = async () => {
        stopVoiceMeters();
        stream.getTracks().forEach((track) => track.stop());
        const blob = new Blob(voiceChunksRef.current, {
          type: recorder.mimeType || "audio/webm",
        });
        voiceChunksRef.current = [];
        if (blob.size === 0) return;
        setIsTranscribingVoice(true);
        try {
          const result = await transcribeVoiceAudio(blob);
          const transcript = result.text.trim();
          if (transcript) {
            const current = queryRef.current;
            onQueryChange(current ? `${current.trimEnd()} ${transcript}` : transcript);
          }
        } catch (err) {
          toast.error(err instanceof Error ? err.message : "Voice transcription failed.");
        } finally {
          setIsTranscribingVoice(false);
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setIsRecordingVoice(true);
    } catch (err) {
      stopVoiceMeters();
      toast.error(err instanceof Error ? err.message : "Microphone access denied.");
    }
  }, [isRecordingVoice, isTranscribingVoice, onQueryChange, stopVoiceMeters]);

  useEffect(() => {
    if (!actionsMenuOpen && !queueSplitMenuOpen) return;
    const onMouseDown = (event: MouseEvent) => {
      if (
        actionsMenuOpen &&
        actionsMenuRef.current &&
        !actionsMenuRef.current.contains(event.target as Node)
      ) {
        setActionsMenuOpen(false);
      }
      if (
        queueSplitMenuOpen &&
        queueSplitMenuRef.current &&
        !queueSplitMenuRef.current.contains(event.target as Node)
      ) {
        setQueueSplitMenuOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setActionsMenuOpen(false);
        setQueueSplitMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [actionsMenuOpen, queueSplitMenuOpen]);
  const selectedSandboxMode = sandboxMode ?? "workspace-write";
  const activeSandboxMode = sandboxEffectiveMode ?? selectedSandboxMode;
  const sandboxModeTooltip = sandboxModeLimited
    ? `Selected ${selectedSandboxMode}; active mode is ${activeSandboxMode} because ${sandboxModeLimitReason === "agent_mode" ? "this agent mode narrows access" : "deployment policy caps access"}`
    : `Active sandbox mode: ${activeSandboxMode}`;
  const [runtimeLegendOpen, setRuntimeLegendOpen] = useState(false);
  const [contextDialogOpen, setContextDialogOpen] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);
  const composerQueuedTurns = queuedTurns;
  const [fileMentionsOpen, setFileMentionsOpen] = useState(false);
  const [slashMenuOpen, setSlashMenuOpen] = useState(false);
  const [dismissedSlashPrefix, setDismissedSlashPrefix] = useState<string | null>(null);
  const [attachments, setAttachments] = useState<ComposerAttachment[]>([]);
  const [activeAttachmentTooltip, setActiveAttachmentTooltip] =
    useState<ActiveAttachmentTooltip | null>(null);
  const priorQueueEditAttachmentsRef = useRef<ComposerAttachment[] | null>(null);
  const previousEditingQueueTurnRef = useRef<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const promptHistoryIndexRef = useRef<number | null>(null);
  const promptHistoryDraftRef = useRef<string | null>(null);
  const pendingHistoryCaretRef = useRef<number | null>(null);
  const [attachmentPreview, setAttachmentPreview] = useState<ComposerAttachment | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const uploadControllersRef = useRef<Record<string, AbortController>>({});
  const [libraryPickerOpen, setLibraryPickerOpen] = useState(false);
  const [libraryFiles, setLibraryFiles] = useState<
    Array<{
      id: string;
      name: string;
      content_type: string;
      size_bytes: number;
      extraction_status?: ComposerExtractionStatus | null;
    }>
  >([]);
  const [attachmentError, setAttachmentError] = useState<string | null>(null);

  const focusComposer = useCallback(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.focus({ preventScroll: true });
    const cursor = textarea.value.length;
    textarea.setSelectionRange(cursor, cursor);
  }, []);

  const applyPromptHistoryEntry = useCallback(
    (value: string) => {
      if (query === value) {
        focusComposer();
        return;
      }
      pendingHistoryCaretRef.current = value.length;
      onQueryChange(value);
    },
    [focusComposer, onQueryChange, query],
  );

  useLayoutEffect(() => {
    const pendingCaret = pendingHistoryCaretRef.current;
    const textarea = textareaRef.current;
    if (pendingCaret === null || !textarea) return;
    const cursor = Math.min(pendingCaret, textarea.value.length);
    textarea.focus({ preventScroll: true });
    textarea.setSelectionRange(cursor, cursor);
    pendingHistoryCaretRef.current = null;
  }, [query]);

  useEffect(() => {
    promptHistoryIndexRef.current = null;
    promptHistoryDraftRef.current = null;
    pendingHistoryCaretRef.current = null;
  }, [conversationId]);

  const handleComposerKeyDown = useCallback(
    (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
      const isHistoryKey = event.key === "ArrowUp" || event.key === "ArrowDown";
      if (!isHistoryKey) {
        if (promptHistoryIndexRef.current !== null) {
          promptHistoryIndexRef.current = null;
          promptHistoryDraftRef.current = null;
        }
      } else if (
        event.shiftKey ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.nativeEvent.isComposing
      ) {
        promptHistoryIndexRef.current = null;
        promptHistoryDraftRef.current = null;
      } else if (promptHistoryIndexRef.current !== null) {
        const hasSelection =
          event.currentTarget.selectionStart !== event.currentTarget.selectionEnd;
        if (
          event.key === "ArrowUp" &&
          !hasSelection &&
          !editingQueuedTurnId &&
          !slashMenuOpen &&
          !fileMentionsOpen
        ) {
          if (promptHistory.length > 0) {
            event.preventDefault();
            const index = Math.max(0, promptHistoryIndexRef.current - 1);
            promptHistoryIndexRef.current = index;
            applyPromptHistoryEntry(promptHistory[index]);
            return true;
          }
        } else if (
          event.key === "ArrowDown" &&
          !hasSelection &&
          !slashMenuOpen &&
          !fileMentionsOpen
        ) {
          event.preventDefault();
          const index = promptHistoryIndexRef.current + 1;
          if (index >= promptHistory.length) {
            promptHistoryIndexRef.current = null;
            const draft = promptHistoryDraftRef.current ?? "";
            promptHistoryDraftRef.current = null;
            applyPromptHistoryEntry(draft);
          } else {
            promptHistoryIndexRef.current = index;
            applyPromptHistoryEntry(promptHistory[index]);
          }
          return true;
        }
      } else if (
        !editingQueuedTurnId &&
        !slashMenuOpen &&
        !fileMentionsOpen &&
        promptHistory.length > 0 &&
        event.key === "ArrowUp" &&
        event.currentTarget.selectionStart === event.currentTarget.selectionEnd &&
        (query.trim() === "" || event.currentTarget.selectionStart === 0)
      ) {
        event.preventDefault();
        promptHistoryDraftRef.current = query;
        const index = promptHistory.length - 1;
        promptHistoryIndexRef.current = index;
        applyPromptHistoryEntry(promptHistory[index]);
        return true;
      }

      return false;
    },
    [
      applyPromptHistoryEntry,
      editingQueuedTurnId,
      fileMentionsOpen,
      promptHistory,
      query,
      slashMenuOpen,
    ],
  );

  const anyComposerPopoverOpen =
    actionsMenuOpen ||
    sandboxDropdownOpen ||
    modelDropdownOpen ||
    reasoningDropdownOpen ||
    runtimeLegendOpen ||
    contextDialogOpen ||
    queueSplitMenuOpen ||
    slashMenuOpen ||
    fileMentionsOpen;

  const showAttachmentTooltip = (
    kind: AttachmentTooltipKind,
    id: string,
    label: string,
    anchor: HTMLButtonElement,
  ) => {
    const hasOpenOverlay =
      anyComposerPopoverOpen ||
      anchor.getAttribute("aria-expanded") === "true" ||
      (typeof document !== "undefined" &&
        Boolean(document.querySelector('[role="menu"], [role="dialog"]')));
    if (hasOpenOverlay) {
      setActiveAttachmentTooltip(null);
      return;
    }
    setActiveAttachmentTooltip({
      kind,
      id,
      label,
      anchor,
      ...getAttachmentTooltipPosition(anchor),
    });
  };

  useEffect(() => {
    const anchor = activeAttachmentTooltip?.anchor;
    if (!anchor) return;

    const reposition = () => {
      setActiveAttachmentTooltip((current) =>
        current?.anchor === anchor
          ? { ...current, ...getAttachmentTooltipPosition(anchor) }
          : current,
      );
    };
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [activeAttachmentTooltip?.anchor]);

  useEffect(() => {
    const previousId = previousEditingQueueTurnRef.current;
    if (editingQueuedTurnId && !previousId) {
      // Preserve any unrelated composer attachments while the queued prompt
      // is in the editor. Attachments already on the queued turn stay in place.
      priorQueueEditAttachmentsRef.current = attachments;
      setAttachments([]);
    } else if (!editingQueuedTurnId && previousId) {
      setAttachments(priorQueueEditAttachmentsRef.current ?? []);
      priorQueueEditAttachmentsRef.current = null;
    }
    previousEditingQueueTurnRef.current = editingQueuedTurnId ?? null;
  }, [attachments, editingQueuedTurnId]);

  useLayoutEffect(() => {
    const textarea = textareaRef.current;
    if (textarea) resizeComposerTextarea(textarea);
  }, [query]);

  // "Ask DeepSeek" adds the selected passage as a quote. It never submits.
  useEffect(() => {
    const handleAskDeepSeek = (event: Event) => {
      const detail = (event as CustomEvent<AskDeepSeekDetail>).detail;
      if (!detail?.text) return;

      const textarea = textareaRef.current;
      const focused = typeof document !== "undefined" && document.activeElement === textarea;
      const result = insertSelectionIntoQuery(query, detail.text, {
        start: focused ? (textarea?.selectionStart ?? null) : null,
        end: focused ? (textarea?.selectionEnd ?? null) : null,
      });

      if (!result.inserted) {
        textarea?.focus();
        return;
      }

      onQueryChange(result.query);
      setComposerSelectionStart(result.cursor);
      requestAnimationFrame(() => {
        const target = textareaRef.current;
        if (!target) return;
        target.focus();
        target.setSelectionRange(result.cursor, result.cursor);
        resizeComposerTextarea(target);
      });
    };

    window.addEventListener(ASK_DEEPSPACE_EVENT, handleAskDeepSeek);
    return () => window.removeEventListener(ASK_DEEPSPACE_EVENT, handleAskDeepSeek);
  }, [onQueryChange, query]);

  // The native Ask DeepSeek item is offered only while a composer exists to
  // receive the quoted passage.
  useEffect(() => {
    const bridge = window.electron?.contextMenu;
    if (!bridge?.setAskDeepSeekAvailable) return;
    bridge.setAskDeepSeekAvailable(true);
    return () => bridge.setAskDeepSeekAvailable?.(false);
  }, []);

  // Handle @file mentions - detect @ trigger and manage popup
  useEffect(() => {
    const textBeforeCursor = query.slice(0, composerSelectionStart ?? query.length);
    const atMatch = textBeforeCursor.match(/@([^\s@]*)$/);
    const hasAtTrigger = atMatch !== null;

    if (hasAtTrigger && conversationId && !editingQueuedTurnId) {
      setFileMentionsOpen(true);
    } else {
      setFileMentionsOpen(false);
    }

    const slashMatch = textBeforeCursor.match(/^\/([^\s]*)$/);
    if (slashMatch && !editingQueuedTurnId && textBeforeCursor !== dismissedSlashPrefix) {
      setSlashMenuOpen(true);
    } else {
      setSlashMenuOpen(false);
      if (!slashMatch) {
        setDismissedSlashPrefix(null);
      }
    }
  }, [query, composerSelectionStart, conversationId, editingQueuedTurnId, dismissedSlashPrefix]);

  useEffect(() => {
    if (!editingQueuedTurnId) return;
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.focus();
    textarea.setSelectionRange(textarea.value.length, textarea.value.length);
  }, [editingQueuedTurnId]);

  const pasteFromClipboard = async () => {
    if (!conversationId || editingQueuedTurnId) return;
    const clipboard = navigator.clipboard;
    if (!clipboard?.read) {
      setAttachmentError(
        "This browser does not let the page read the clipboard. Press Ctrl+V instead.",
      );
      return;
    }
    try {
      const items = await clipboard.read();
      for (const item of items) {
        const type = item.types.find((entry) => entry.startsWith("image/"));
        if (!type) continue;
        const blob = await item.getType(type);
        const name = type === "image/png" ? "clipboard.png" : `clipboard.${type.split("/")[1]}`;
        await importAttachments([new File([blob], name, { type })]);
        setAttachmentError(null);
        return;
      }
      const text = await clipboard.readText();
      if (text) {
        onQueryChange(`${query}${query ? "\n" : ""}${text}`.slice(0, 4000));
        setAttachmentError(null);
        return;
      }
      setAttachmentError("The clipboard holds nothing to paste.");
    } catch {
      setAttachmentError(
        "The clipboard could not be read. Press Ctrl+V to paste into the message.",
      );
    }
  };

  const importAttachments = async (input: FileList | File[]) => {
    if (!conversationId || editingQueuedTurnId) return;
    const allFiles = Array.from(input);
    const invalid = allFiles.filter(
      (file) => !file.name || file.size <= 0 || file.size > 25 * 1024 * 1024,
    );
    if (invalid.length)
      setAttachmentError(
        "Files must have content and be 25 MB or smaller. Unsupported types are safely rejected by Library.",
      );
    const files = allFiles
      .filter((file) => file.name && file.size > 0 && file.size <= 25 * 1024 * 1024)
      .slice(0, Math.max(0, 10 - attachments.length));
    for (const file of files) {
      const localId = crypto.randomUUID();
      const previewUrl = file.type.startsWith("image/") ? URL.createObjectURL(file) : undefined;
      const controller = new AbortController();
      uploadControllersRef.current[localId] = controller;
      setAttachments((current) => [
        ...current,
        {
          id: localId,
          name: file.name,
          type: file.type,
          size: file.size,
          previewUrl,
          status: "uploading",
          loaded: 0,
          file,
        },
      ]);
      try {
        let targetName = file.name;
        let created = (await fetchWithAuth(`/deepspace/library/${conversationId}/uploads`, {
          method: "POST",
          body: JSON.stringify({
            name: targetName,
            size_bytes: file.size,
            content_type: file.type || "application/octet-stream",
          }),
          timeoutMs: 30_000,
          _suppressGlobalErrorToast: true,
        })) as Response;
        if (created.status === 409) {
          const dotIdx = targetName.lastIndexOf(".");
          const stem = dotIdx > 0 ? targetName.slice(0, dotIdx) : targetName;
          const ext = dotIdx > 0 ? targetName.slice(dotIdx) : "";
          targetName = `${stem}-${Date.now().toString(36)}${ext}`;
          created = (await fetchWithAuth(`/deepspace/library/${conversationId}/uploads`, {
            method: "POST",
            body: JSON.stringify({
              name: targetName,
              size_bytes: file.size,
              content_type: file.type || "application/octet-stream",
            }),
            timeoutMs: 30_000,
            _suppressGlobalErrorToast: true,
          })) as Response;
        }
        if (!created.ok) throw new Error("Library could not accept this file.");
        let upload = (await created.json()) as {
          id: string;
          chunk_size: number;
          total_chunks: number;
          received_chunks: number[];
          status: string;
          file_id?: string | null;
          extraction_status?: ComposerExtractionStatus | null;
          checksum_sha256?: string | null;
          content_ref?: { sha256?: string; size_bytes?: number } | null;
          error?: string | null;
        };
        for (let index = 0; index < upload.total_chunks; index += 1) {
          if (upload.received_chunks.includes(index)) continue;
          const chunk = file.slice(
            index * upload.chunk_size,
            Math.min(file.size, (index + 1) * upload.chunk_size),
          );
          const response = (await fetchWithAuth(
            `/deepspace/library/${conversationId}/uploads/${upload.id}/chunks/${index}`,
            { method: "PUT", body: chunk, signal: controller.signal, timeoutMs: 120_000 },
          )) as Response;
          if (!response.ok) throw new Error("A secure upload chunk was rejected.");
          upload = await response.json();
          setAttachments((current) =>
            current.map((item) =>
              item.id === localId
                ? {
                    ...item,
                    uploadId: upload.id,
                    loaded: Math.min(file.size, (index + 1) * upload.chunk_size),
                  }
                : item,
            ),
          );
        }
        const complete = (await fetchWithAuth(
          `/deepspace/library/${conversationId}/uploads/${upload.id}/complete`,
          { method: "POST", timeoutMs: 15_000 },
        )) as Response;
        if (!complete.ok) throw new Error("Library could not process this file.");
        upload = await complete.json();
        setAttachments((current) =>
          current.map((item) => (item.id === localId ? { ...item, status: "processing" } : item)),
        );
        for (let attempt = 0; attempt < 180 && upload.status !== "completed"; attempt += 1) {
          if (upload.status === "failed" || upload.status === "cancelled")
            throw new Error(upload.error || "Library processing failed.");
          await new Promise((resolve) => window.setTimeout(resolve, 1000));
          const status = (await fetchWithAuth(
            `/deepspace/library/${conversationId}/uploads/${upload.id}`,
            { timeoutMs: 8_000 },
          )) as Response;
          if (!status.ok) throw new Error("Library upload status is unavailable.");
          upload = await status.json();
        }
        if (upload.status !== "completed" || !upload.file_id)
          throw new Error("The file is still processing. Please try again shortly.");
        setAttachments((current) =>
          current.map((item) =>
            item.id === localId
              ? {
                  ...item,
                  id: upload.file_id!,
                  status: "ready",
                  extractionStatus: upload.extraction_status ?? null,
                  checksumSha256: upload.checksum_sha256 ?? null,
                  contentRef: upload.content_ref ?? null,
                }
              : item,
          ),
        );
        if (upload.extraction_status?.state === "processing" && upload.file_id) {
          const uploadId = upload.id;
          const fileId = upload.file_id;
          // Keep the attachment sendable as soon as the private file exists.
          // Track optional OCR in the background so the composer never waits
          // for a parser to finish before allowing a vision/file request.
          void (async () => {
            for (let attempt = 0; attempt < 90; attempt += 1) {
              await new Promise((resolve) => window.setTimeout(resolve, 2_000));
              try {
                const response = (await fetchWithAuth(
                  `/deepspace/library/${conversationId}/uploads/${uploadId}`,
                  { timeoutMs: 8_000 },
                )) as Response;
                if (!response.ok) break;
                const latest = (await response.json()) as {
                  extraction_status?: ComposerExtractionStatus | null;
                };
                const extractionStatus = latest.extraction_status ?? null;
                setAttachments((current) =>
                  current.map((item) =>
                    item.id === fileId ? { ...item, extractionStatus } : item,
                  ),
                );
                if (extractionStatus?.state !== "processing") break;
              } catch {
                break;
              }
            }
          })();
        }
        window.dispatchEvent(
          new CustomEvent("deepspace-library-updated", { detail: { conversationId } }),
        );
      } catch (error) {
        const cancelled = controller.signal.aborted;
        setAttachments((current) =>
          current.map((item) =>
            item.id === localId
              ? {
                  ...item,
                  status: "error",
                  error: cancelled
                    ? "Upload cancelled."
                    : error instanceof Error
                      ? error.message
                      : "Upload failed.",
                }
              : item,
          ),
        );
      } finally {
        delete uploadControllersRef.current[localId];
      }
    }
  };
  const cancelAttachment = async (item: ComposerAttachment) => {
    uploadControllersRef.current[item.id]?.abort();
    if (item.uploadId && conversationId)
      await fetchWithAuth(`/deepspace/library/${conversationId}/uploads/${item.uploadId}/cancel`, {
        method: "POST",
        timeoutMs: 15_000,
      });
  };
  const retryAttachment = (item: ComposerAttachment) => {
    removeAttachment(item.id);
    if (item.file) void importAttachments([item.file]);
  };
  const openLibraryPicker = async () => {
    if (!conversationId || editingQueuedTurnId) return;
    const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/entries`, {
      timeoutMs: 8_000,
    })) as Response;
    if (response.ok)
      setLibraryFiles(((await response.json()) as { files: typeof libraryFiles }).files ?? []);
    setLibraryPickerOpen(true);
  };
  const attachLibraryFile = (file: {
    id: string;
    name: string;
    content_type: string;
    size_bytes: number;
    extraction_status?: ComposerExtractionStatus | null;
  }) => {
    setAttachments((current) =>
      current.some((item) => item.id === file.id) || current.length >= 10
        ? current
        : [
            ...current,
            {
              ...file,
              type: file.content_type,
              size: file.size_bytes,
              status: "ready",
              extractionStatus: file.extraction_status ?? null,
            },
          ],
    );
    setLibraryPickerOpen(false);
  };

  const handleFileMentionSelect = (path: string) => {
    // Replace the @... part with the selected path
    const cursorPos = composerSelectionStart ?? query.length;
    const textBeforeCursor = query.slice(0, cursorPos);
    const atMatch = textBeforeCursor.match(/@([^\s@]*)$/);
    if (atMatch) {
      const atIndex = textBeforeCursor.lastIndexOf("@");
      const newQuery = query.slice(0, atIndex) + path + " " + query.slice(cursorPos);
      onQueryChange(newQuery);
      // Move cursor to after the inserted path
      setTimeout(() => {
        const textarea = textareaRef.current;
        if (textarea) {
          const newCursorPos = atIndex + path.length + 1;
          textarea.setSelectionRange(newCursorPos, newCursorPos);
          textarea.focus();
        }
      }, 0);
    }
    setFileMentionsOpen(false);
    setComposerSelectionStart(null);
  };

  const removeAttachment = (id: string) =>
    setAttachments((current) => {
      const removed = current.find((item) => item.id === id);
      if (removed?.previewUrl) URL.revokeObjectURL(removed.previewUrl);
      return current.filter((item) => item.id !== id);
    });
  const submitWithAttachments = async () => {
    const ready = attachments.filter((item) => item.status === "ready");
    if (attachments.some((item) => item.status === "uploading" || item.status === "processing"))
      return;
    if (editingQueuedTurnId) {
      await onSaveQueueEdit?.(editingQueuedTurnId, query);
      focusComposer();
      return;
    }
    const trimmed = query.trim();
    if (ready.length === 0 && /^\/btw(?:\s|$)/i.test(trimmed)) {
      window.dispatchEvent(
        new CustomEvent("deepspace:btw-open", {
          detail: { question: trimmed.slice(4).trim() },
        }),
      );
      onQueryChange("");
      focusComposer();
      return;
    }
    if (
      conversationId &&
      ready.length === 0 &&
      /^\/(compact|help|permission|perm|goal|plan|persona|skills|export|feedback)(?:\s|$)/i.test(
        trimmed,
      )
    ) {
      const res = await fetchWithAuth(
        `/host/chats/${encodeURIComponent(conversationId)}/slash-command`,
        {
          method: "POST",
          body: JSON.stringify({ input: trimmed }),
        },
      );
      const data = (await res.json().catch(() => null)) as {
        success?: boolean;
        message?: string;
        continue_conversation?: boolean;
      } | null;
      if (res.ok && data?.success) {
        toast.success(data.message || "Command executed.");
      } else {
        toast.error(data?.message || "Slash command failed.");
      }
      if (!data?.continue_conversation) {
        onQueryChange("");
        focusComposer();
        return;
      }
    }
    promptHistoryIndexRef.current = null;
    promptHistoryDraftRef.current = null;
    pendingHistoryCaretRef.current = null;
    onSubmit(ready.map((item) => item.id));
    setAttachments([]);
    focusComposer();
  };
  const dropdownRef = useRef<HTMLDivElement | null>(null);
  const sandboxRef = useRef<HTMLDivElement | null>(null);
  const reasoningDropdownRef = useRef<HTMLDivElement | null>(null);
  const runtimeLegendRef = useRef<HTMLDivElement | null>(null);
  const contextDialogRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handleOutsideClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (dropdownRef.current && !dropdownRef.current.contains(target)) {
        setModelDropdownOpen(false);
        setModelSearch("");
      }
      if (sandboxRef.current && !sandboxRef.current.contains(target)) {
        setSandboxDropdownOpen(false);
      }
      if (reasoningDropdownRef.current && !reasoningDropdownRef.current.contains(target)) {
        setReasoningDropdownOpen(false);
      }
      if (runtimeLegendRef.current && !runtimeLegendRef.current.contains(target)) {
        setRuntimeLegendOpen(false);
      }
      if (contextDialogRef.current && !contextDialogRef.current.contains(target)) {
        setContextDialogOpen(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setModelDropdownOpen(false);
      setSandboxDropdownOpen(false);
      setReasoningDropdownOpen(false);
      setRuntimeLegendOpen(false);
      setContextDialogOpen(false);
    };
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  const visualPhase: DeepSpaceRuntimePhase = hasRuntimeError
    ? "error"
    : runtimePhase === "idle" && query.trim()
      ? "typing"
      : runtimePhase;
  const toolKind = /search|web|searx|browse/i.test(activeToolName ?? "")
    ? "web"
    : /note[_-]?read|read|fetch|load|inspect/i.test(activeToolName ?? "")
      ? "read"
      : /note[_-]?write|write|insert|update|append/i.test(activeToolName ?? "")
        ? "write"
        : "default";
  const contextRatio =
    contextLimit && contextLimit > 0
      ? Math.min(1, Math.max(0, (contextUsedTokens ?? 0) / contextLimit))
      : 0;
  const hasContextLimit = Boolean(contextLimit && contextLimit > 0);
  const providerUsageAvailable = providerUsage?.usage_source === "provider";
  const providerTurnUsageAvailable = providerTurnUsage?.usage_source === "provider";
  const providerUsageScopeLabel =
    providerUsageScope === "latest_reported_round"
      ? "latest reported model round"
      : providerUsageScope === "turn_total"
        ? "whole turn"
        : "not reported";
  const tokenCategorySourceLabel =
    tokenCategorySource === "serialized_request_estimate"
      ? "local serialized estimate"
      : tokenCategorySource || "unavailable";
  const adaptiveBudgetLabel = (value: number | null | undefined) =>
    typeof value === "number" && Number.isFinite(value) ? value.toLocaleString() : "not allocated";
  const runtimeStyle = {
    "--deepspace-context-ratio": contextRatio,
    "--deepspace-context-hue": Math.round(155 - contextRatio * 155),
    // Keep animation timing stable while tokens arrive. Changing duration on
    // every streamed token restarts the compositor timeline and appears as
    // border jitter/blinking on slower devices.
    "--deepspace-receive-duration": "1.2s",
  } as CSSProperties;

  const borderHighlight = "border-transparent shadow-[0_0_15px_rgba(16,185,129,0.18)]";

  const shellPadding = "p-2.5 sm:p-3";
  const composerShell = `bg-surface-1/35 backdrop-blur-md border transition-[box-shadow,background-color,border-color] duration-300 ${
    visualPhase === "idle" || visualPhase === "typing"
      ? borderHighlight
      : visualPhase === "error"
        ? "border-red-400/55 shadow-[0_0_24px_rgba(248,113,113,0.16)]"
        : "border-transparent shadow-[0_0_24px_rgba(34,211,238,0.12)]"
  }`;
  const textareaClass =
    "min-h-[52px] rounded-[1rem] bg-transparent px-3 py-2 text-[14px] leading-6";
  const pillClass =
    "theme-pill !rounded-[0.5rem] h-8 border-primary/15 bg-primary/5 px-2.5 text-[10px] font-semibold tracking-wide";
  const normalizedModelSearch = modelSearch.trim().toLocaleLowerCase();
  const selectedModelMetadata = selectedProviderId
    ? availableModels.find(
        (model) => model.modelName === modelName && model.providerId === selectedProviderId,
      )
    : availableModels.find((model) => model.modelName === modelName);
  const filteredModels = useMemo(
    () =>
      availableModels.filter((model) => {
        if (!normalizedModelSearch) return true;
        return [
          model.displayName,
          model.modelName,
          model.providerName,
          model.providerType,
          model.providerId,
          model.quantization,
        ]
          .filter(Boolean)
          .some((value) => String(value).toLocaleLowerCase().includes(normalizedModelSearch));
      }),
    [availableModels, normalizedModelSearch],
  );
  const providerGroups = useMemo(() => {
    const groups = new Map<
      string,
      {
        providerId: string;
        providerName: string;
        providerType?: string;
        models: typeof filteredModels;
      }
    >();

    for (const model of filteredModels) {
      const group = groups.get(model.providerId);
      if (group) {
        group.models.push(model);
      } else {
        groups.set(model.providerId, {
          providerId: model.providerId,
          providerName:
            model.providerName?.trim() || model.providerType?.trim() || model.providerId,
          providerType: model.providerType,
          models: [model],
        });
      }
    }

    const collator = new Intl.Collator("en", { sensitivity: "base", numeric: true });
    return Array.from(groups.values())
      .map((group) => ({
        ...group,
        models: [...group.models].sort(
          (left, right) =>
            collator.compare(left.displayName, right.displayName) ||
            collator.compare(left.modelName, right.modelName),
        ),
      }))
      .sort(
        (left, right) =>
          collator.compare(left.providerName, right.providerName) ||
          collator.compare(left.providerId, right.providerId),
      );
  }, [filteredModels]);
  const defaultExpandedProviderId = providerGroups[0]?.providerId ?? null;
  const expandedProviderId =
    modelGroupExpansion?.search === normalizedModelSearch &&
    (modelGroupExpansion.providerId === null ||
      providerGroups.some((group) => group.providerId === modelGroupExpansion.providerId))
      ? modelGroupExpansion.providerId
      : defaultExpandedProviderId;
  const reasoningOptions = reasoningOptionsForModel(selectedModelMetadata);
  const formatReasoningEffort = formatReasoningEffortLabel;
  const effortColor = (effort: ReasoningEffort | null) =>
    effort === "low"
      ? "bg-emerald-400"
      : effort === "medium"
        ? "bg-cyan-400"
        : effort === "high"
          ? "bg-fuchsia-400"
          : effort
            ? "bg-amber-400"
            : "bg-white/30";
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
              <div className="deepspace-attachment-actions flex shrink-0 gap-1.5">
                <div ref={actionsMenuRef} className="relative">
                  <button
                    type="button"
                    onClick={() => setActionsMenuOpen((open) => !open)}
                    disabled={editingQueuedTurnId !== null}
                    aria-haspopup="menu"
                    aria-expanded={actionsMenuOpen}
                    aria-label="DeepSpace actions"
                    title="DeepSpace actions (Goal, Plan, Skills, Compact, Export, and more)"
                    className={`deepspace-attachment-action ${
                      actionsMenuOpen ? "deepspace-attachment-action--active" : ""
                    }`}
                  >
                    <Plus size={16} />
                  </button>
                  {actionsMenuOpen ? (
                    <div
                      role="menu"
                      aria-label="DeepSpace actions"
                      className="border-border bg-card text-card-foreground absolute bottom-full left-0 z-[110] mb-2 max-h-[min(26rem,calc(100dvh-2rem))] w-[min(22rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border p-1.5 shadow-xl"
                    >
                      <div className="text-muted-foreground px-2.5 py-1 text-[10px] font-semibold tracking-wider uppercase">
                        Add &amp; Modes
                      </div>
                      <button
                        type="button"
                        role="menuitem"
                        disabled={!conversationId}
                        onClick={() => {
                          setActionsMenuOpen(false);
                          fileInputRef.current?.click();
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <Paperclip size={14} /> File
                        </span>
                        <span className="text-muted-foreground text-[11px]">
                          Attach from device
                        </span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        disabled={!conversationId}
                        onClick={() => {
                          setActionsMenuOpen(false);
                          setLibraryPickerOpen(true);
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <FolderOpen size={14} /> Library
                        </span>
                        <span className="text-muted-foreground text-[11px]">
                          Attach Library files
                        </span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setActionsMenuOpen(false);
                          onQueryChange("/goal ");
                          textareaRef.current?.focus();
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px]"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <Target size={14} /> Goal
                        </span>
                        <span className="text-muted-foreground text-[11px]">Set or view goal</span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setActionsMenuOpen(false);
                          onPlanModeChange?.(!planModeActive);
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px]"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <ClipboardList size={14} /> Plan
                        </span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            planModeActive
                              ? "bg-primary/15 text-primary"
                              : "bg-muted text-muted-foreground"
                          }`}
                        >
                          {planModeActive ? "On" : "Off"}
                        </span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setActionsMenuOpen(false);
                          const next = query ? `${query.trimEnd()} /` : "/";
                          onQueryChange(next);
                          setComposerSelectionStart(next.length);
                          textareaRef.current?.focus();
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px]"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <Sparkles size={14} /> Skills
                        </span>
                        <span className="text-muted-foreground text-[11px]">
                          Insert workspace skill
                        </span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        disabled={!conversationId || runningAction === "feedback"}
                        onClick={() => {
                          setActionsMenuOpen(false);
                          if (!conversationId) return;
                          setRunningAction("feedback");
                          void fetchWithAuth(
                            `/deepspace/chats/${encodeURIComponent(conversationId)}/feedback`,
                            {
                              method: "POST",
                              body: JSON.stringify({ rating: "positive" }),
                            },
                          ).finally(() => setRunningAction(null));
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <MessageSquare size={14} /> Feedback
                        </span>
                        <span className="text-muted-foreground text-[11px]">
                          Record positive feedback
                        </span>
                      </button>

                      <div className="border-border text-muted-foreground mt-1 border-t px-2.5 pt-1.5 pb-1 text-[10px] font-semibold tracking-wider uppercase">
                        Commands &amp; Panels
                      </div>
                      <button
                        type="button"
                        role="menuitem"
                        disabled={!conversationId || runningAction === "compact"}
                        onClick={() => {
                          setActionsMenuOpen(false);
                          if (!conversationId) return;
                          setRunningAction("compact");
                          void fetchWithAuth(
                            `/host/chats/${encodeURIComponent(conversationId)}/slash-command`,
                            {
                              method: "POST",
                              body: JSON.stringify({ input: "/compact" }),
                            },
                          ).finally(() => setRunningAction(null));
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <Gauge size={14} /> Compact
                        </span>
                        <span className="text-muted-foreground text-[11px]">
                          Compact older history
                        </span>
                      </button>
                      {onSandboxModeChange ? (
                        <button
                          type="button"
                          role="menuitem"
                          disabled={!conversationId}
                          onClick={() => {
                            setActionsMenuOpen(false);
                            setSandboxDropdownOpen(true);
                          }}
                          className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                        >
                          <span className="flex items-center gap-2 font-medium">
                            <ShieldCheck size={14} /> Permission
                          </span>
                          <span className="text-muted-foreground text-[11px]">
                            {activeSandboxMode}
                          </span>
                        </button>
                      ) : null}
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setActionsMenuOpen(false);
                          setModelDropdownOpen(true);
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px]"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <Bot size={14} /> Model
                        </span>
                        <span className="text-muted-foreground max-w-[9rem] truncate text-[11px]">
                          {modelName ?? "Select model"}
                        </span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        disabled={!conversationId}
                        onClick={() => {
                          setActionsMenuOpen(false);
                          onAgentTreeToggle?.();
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <GitBranch size={14} /> Agent tree
                        </span>
                        <span className="text-muted-foreground text-[11px]">
                          {agentTreeOpen ? "Open" : "Closed"}
                        </span>
                      </button>
                      {onSidePanelToggle ? (
                        <button
                          type="button"
                          role="menuitem"
                          disabled={!conversationId}
                          onClick={() => {
                            setActionsMenuOpen(false);
                            onSidePanelToggle();
                          }}
                          className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                        >
                          <span className="flex items-center gap-2 font-medium">
                            <PanelRight size={14} /> Workspace panel
                          </span>
                          <span className="text-muted-foreground text-[11px]">
                            {sidePanelOpen ? "Open" : "Closed"}
                          </span>
                        </button>
                      ) : null}
                      <button
                        type="button"
                        role="menuitem"
                        disabled={!conversationId || runningAction === "export"}
                        onClick={() => {
                          setActionsMenuOpen(false);
                          if (!conversationId) return;
                          setRunningAction("export");
                          void fetchWithAuth(
                            `/deepspace/export/${encodeURIComponent(conversationId)}?format=zip`,
                          )
                            .then(async (res) => {
                              if (!res.ok) return;
                              const blob = await res.blob();
                              const url = URL.createObjectURL(blob);
                              const a = document.createElement("a");
                              a.href = url;
                              a.download = `deepspace-session-${conversationId.slice(0, 8)}.zip`;
                              a.click();
                              URL.revokeObjectURL(url);
                            })
                            .finally(() => setRunningAction(null));
                        }}
                        className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                      >
                        <span className="flex items-center gap-2 font-medium">
                          <Download size={14} /> Export
                        </span>
                        <span className="text-muted-foreground text-[11px]">Download ZIP log</span>
                      </button>
                    </div>
                  ) : null}
                </div>
                <button
                  type="button"
                  onClick={() => onPlanModeChange?.(!planModeActive)}
                  onMouseEnter={(event) =>
                    showAttachmentTooltip(
                      "plan",
                      "deepspace-plan-mode-tooltip",
                      planModeActive
                        ? "Plan mode is on. DeepSpace designs the work before it acts."
                        : "Plan mode. DeepSpace designs the work and you approve the plan first.",
                      event.currentTarget,
                    )
                  }
                  onMouseLeave={() => setActiveAttachmentTooltip(null)}
                  onFocus={(event) =>
                    showAttachmentTooltip(
                      "plan",
                      "deepspace-plan-mode-tooltip",
                      planModeActive
                        ? "Plan mode is on. DeepSpace designs the work before it acts."
                        : "Plan mode. DeepSpace designs the work and you approve the plan first.",
                      event.currentTarget,
                    )
                  }
                  onBlur={() => setActiveAttachmentTooltip(null)}
                  disabled={editingQueuedTurnId !== null}
                  aria-pressed={planModeActive}
                  aria-label={planModeActive ? "Leave plan mode" : "Enter plan mode"}
                  aria-describedby={
                    activeAttachmentTooltip?.kind === "plan"
                      ? "deepspace-plan-mode-tooltip"
                      : undefined
                  }
                  className={`deepspace-attachment-action ${
                    planModeActive ? "deepspace-attachment-action--active" : ""
                  }`}
                >
                  <ClipboardList size={16} />
                </button>
                <button
                  type="button"
                  onClick={() => onAgentTreeToggle?.()}
                  onMouseEnter={(event) =>
                    showAttachmentTooltip(
                      "agent-tree",
                      "deepspace-agent-tree-tooltip",
                      "Show the child agents of this conversation",
                      event.currentTarget,
                    )
                  }
                  onMouseLeave={() => setActiveAttachmentTooltip(null)}
                  onFocus={(event) =>
                    showAttachmentTooltip(
                      "agent-tree",
                      "deepspace-agent-tree-tooltip",
                      "Show the child agents of this conversation",
                      event.currentTarget,
                    )
                  }
                  onBlur={() => setActiveAttachmentTooltip(null)}
                  disabled={!conversationId}
                  aria-pressed={agentTreeOpen}
                  aria-label={agentTreeOpen ? "Hide the agent tree" : "Show the agent tree"}
                  aria-describedby={
                    activeAttachmentTooltip?.kind === "agent-tree"
                      ? "deepspace-agent-tree-tooltip"
                      : undefined
                  }
                  className={`deepspace-attachment-action ${
                    agentTreeOpen ? "deepspace-attachment-action--active" : ""
                  }`}
                >
                  <GitBranch size={16} />
                </button>
                {onSidePanelToggle ? (
                  <button
                    type="button"
                    onClick={() => onSidePanelToggle()}
                    disabled={!conversationId}
                    aria-pressed={sidePanelOpen}
                    aria-label={
                      sidePanelOpen ? "Hide the workspace panel" : "Show the workspace panel"
                    }
                    title="Show the workspace files, a terminal, and the in-app browser"
                    className={`deepspace-attachment-action ${
                      sidePanelOpen ? "deepspace-attachment-action--active" : ""
                    }`}
                  >
                    <PanelRight size={16} />
                  </button>
                ) : null}
                {onWorkspaceChange ? (
                  <DeepSpaceWorkspaceMenu
                    workspaces={workspaces}
                    workspace={workspace}
                    onWorkspaceChange={onWorkspaceChange}
                    onCreateWorkspace={onCreateWorkspace ?? (() => undefined)}
                    onDeleteWorkspace={onDeleteWorkspace}
                    onOpenHandoff={onOpenHandoff}
                    creating={creatingWorkspace}
                    disabled={!conversationId || editingQueuedTurnId !== null}
                    triggerClassName="deepspace-attachment-action deepspace-workspace-trigger"
                    onMouseEnter={(event) =>
                      showAttachmentTooltip(
                        "workspace",
                        "deepspace-workspace-tooltip",
                        workspace?.name ? `Workspace: ${workspace.name}` : "Workspace",
                        event.currentTarget,
                      )
                    }
                    onMouseLeave={() => setActiveAttachmentTooltip(null)}
                    onFocus={(event) =>
                      showAttachmentTooltip(
                        "workspace",
                        "deepspace-workspace-tooltip",
                        workspace?.name ? `Workspace: ${workspace.name}` : "Workspace",
                        event.currentTarget,
                      )
                    }
                    onBlur={() => setActiveAttachmentTooltip(null)}
                    aria-describedby={
                      activeAttachmentTooltip?.kind === "workspace"
                        ? "deepspace-workspace-tooltip"
                        : undefined
                    }
                  />
                ) : null}
                {onAgentModeChange ? (
                  <DeepSpaceAgentModeMenu
                    modes={agentModes}
                    mode={agentMode ?? ""}
                    defaultMode={defaultAgentMode}
                    onModeChange={onAgentModeChange}
                    disabled={editingQueuedTurnId !== null}
                    triggerClassName="deepspace-attachment-action deepspace-agent-mode-trigger"
                    onMouseEnter={(event) =>
                      showAttachmentTooltip(
                        "agent-mode",
                        "deepspace-agent-mode-tooltip",
                        `Agent mode: ${agentModes.find((m) => m.id === agentMode)?.name ?? agentMode ?? "Default"}`,
                        event.currentTarget,
                      )
                    }
                    onMouseLeave={() => setActiveAttachmentTooltip(null)}
                    onFocus={(event) =>
                      showAttachmentTooltip(
                        "agent-mode",
                        "deepspace-agent-mode-tooltip",
                        `Agent mode: ${agentModes.find((m) => m.id === agentMode)?.name ?? agentMode ?? "Default"}`,
                        event.currentTarget,
                      )
                    }
                    onBlur={() => setActiveAttachmentTooltip(null)}
                    aria-describedby={
                      activeAttachmentTooltip?.kind === "agent-mode"
                        ? "deepspace-agent-mode-tooltip"
                        : undefined
                    }
                  />
                ) : null}
                {onSandboxModeChange ? (
                  <div ref={sandboxRef} className="relative flex-shrink-0">
                    <button
                      type="button"
                      aria-label={sandboxModeTooltip}
                      aria-haspopup="menu"
                      aria-expanded={sandboxDropdownOpen}
                      disabled={!conversationId || editingQueuedTurnId !== null}
                      onClick={() => {
                        setActiveAttachmentTooltip(null);
                        setSandboxDropdownOpen((open) => !open);
                      }}
                      onMouseEnter={(event) => {
                        if (!sandboxDropdownOpen) {
                          showAttachmentTooltip(
                            "sandbox",
                            "deepspace-sandbox-mode-tooltip",
                            sandboxModeTooltip,
                            event.currentTarget,
                          );
                        }
                      }}
                      onMouseLeave={() => setActiveAttachmentTooltip(null)}
                      onFocus={(event) => {
                        if (!sandboxDropdownOpen) {
                          showAttachmentTooltip(
                            "sandbox",
                            "deepspace-sandbox-mode-tooltip",
                            sandboxModeTooltip,
                            event.currentTarget,
                          );
                        }
                      }}
                      onBlur={() => setActiveAttachmentTooltip(null)}
                      aria-describedby={
                        activeAttachmentTooltip?.kind === "sandbox"
                          ? "deepspace-sandbox-mode-tooltip"
                          : undefined
                      }
                      className={`deepspace-attachment-action ${
                        sandboxDropdownOpen ? "deepspace-attachment-action--active" : ""
                      }`}
                    >
                      <ShieldCheck size={16} />
                    </button>

                    <select
                      value={sandboxMode ?? "workspace-write"}
                      disabled={!conversationId || editingQueuedTurnId !== null}
                      onChange={(event) => onSandboxModeChange(event.target.value)}
                      aria-label="Sandbox mode"
                      className="pointer-events-none sr-only"
                      tabIndex={-1}
                    >
                      <option value="read-only">Read-only</option>
                      <option value="workspace-write">Workspace</option>
                      <option value="danger-full-access">Full access</option>
                    </select>

                    <AnimatePresence>
                      {sandboxDropdownOpen && (
                        <motion.div
                          initial={{ opacity: 0, y: 6, scale: 0.98 }}
                          animate={{ opacity: 1, y: 0, scale: 1 }}
                          exit={{ opacity: 0, y: 4, scale: 0.98 }}
                          transition={{ duration: 0.14, ease: "easeOut" }}
                          role="menu"
                          aria-label="Sandbox mode"
                          className="border-border bg-card text-card-foreground absolute bottom-full left-0 z-[100] mb-2 min-w-[220px] overflow-hidden rounded-xl border p-1 shadow-xl"
                        >
                          {[
                            {
                              value: "read-only",
                              label: "Read-only",
                              desc: "Read in this workspace; edits and writes are blocked",
                            },
                            {
                              value: "workspace-write",
                              label: "Workspace",
                              desc: "Read and write only inside this workspace",
                            },
                            {
                              value: "danger-full-access",
                              label: "Full access",
                              desc: "Host paths available; risky shell actions need approval",
                            },
                          ].map((option) => {
                            const isSelected = (sandboxMode ?? "workspace-write") === option.value;
                            return (
                              <button
                                key={option.value}
                                type="button"
                                role="menuitemradio"
                                aria-checked={isSelected}
                                onClick={() => {
                                  onSandboxModeChange(option.value);
                                  setSandboxDropdownOpen(false);
                                }}
                                className={`flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors ${
                                  isSelected
                                    ? "bg-primary/10 text-foreground"
                                    : "text-foreground hover:bg-muted/80"
                                }`}
                              >
                                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">
                                  {isSelected ? (
                                    <Check size={14} className="text-primary" />
                                  ) : (
                                    <span className="bg-muted-foreground/45 h-1.5 w-1.5 rounded-full" />
                                  )}
                                </span>
                                <span className="flex min-w-0 flex-col">
                                  <span className="text-[13px] font-semibold">{option.label}</span>
                                  <span className="text-muted-foreground text-[11px] leading-4">
                                    {option.desc}
                                  </span>
                                </span>
                              </button>
                            );
                          })}
                          <div className="border-border mt-1 border-t px-2.5 py-2 text-[11px] leading-4">
                            {sandboxModeLimited ? (
                              <p className="text-amber-700 dark:text-amber-300">
                                Selected {sandboxMode}; active mode is{" "}
                                {sandboxEffectiveMode ?? "unknown"}
                                {sandboxModeLimitReason === "agent_mode"
                                  ? " because this agent mode narrows access."
                                  : " because deployment policy caps access."}
                              </p>
                            ) : (
                              <p className="text-muted-foreground">
                                Active mode:{" "}
                                {sandboxEffectiveMode ?? sandboxMode ?? "workspace-write"}.
                              </p>
                            )}
                          </div>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                ) : null}
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  onMouseEnter={(event) =>
                    showAttachmentTooltip(
                      "files",
                      "deepspace-attach-files-tooltip",
                      "Attach files or paste a screenshot",
                      event.currentTarget,
                    )
                  }
                  onMouseLeave={() => setActiveAttachmentTooltip(null)}
                  onFocus={(event) =>
                    showAttachmentTooltip(
                      "files",
                      "deepspace-attach-files-tooltip",
                      "Attach files or paste a screenshot",
                      event.currentTarget,
                    )
                  }
                  onBlur={() => setActiveAttachmentTooltip(null)}
                  disabled={!conversationId || editingQueuedTurnId !== null}
                  className="deepspace-attachment-action"
                  aria-label="Attach files from your device"
                  aria-describedby={
                    activeAttachmentTooltip?.kind === "files"
                      ? "deepspace-attach-files-tooltip"
                      : undefined
                  }
                >
                  <Paperclip size={16} />
                </button>
                <button
                  type="button"
                  onClick={() => void pasteFromClipboard()}
                  onMouseEnter={(event) =>
                    showAttachmentTooltip(
                      "clipboard",
                      "deepspace-paste-clipboard-tooltip",
                      "Paste from the clipboard",
                      event.currentTarget,
                    )
                  }
                  onMouseLeave={() => setActiveAttachmentTooltip(null)}
                  onFocus={(event) =>
                    showAttachmentTooltip(
                      "clipboard",
                      "deepspace-paste-clipboard-tooltip",
                      "Paste from the clipboard",
                      event.currentTarget,
                    )
                  }
                  onBlur={() => setActiveAttachmentTooltip(null)}
                  disabled={!conversationId || editingQueuedTurnId !== null}
                  className="deepspace-attachment-action"
                  aria-label="Paste from the clipboard"
                  aria-describedby={
                    activeAttachmentTooltip?.kind === "clipboard"
                      ? "deepspace-paste-clipboard-tooltip"
                      : undefined
                  }
                >
                  <ClipboardPaste size={16} />
                </button>
                <button
                  type="button"
                  onClick={() => void openLibraryPicker()}
                  onMouseEnter={(event) =>
                    showAttachmentTooltip(
                      "library",
                      "deepspace-attach-library-tooltip",
                      "Attach from Library",
                      event.currentTarget,
                    )
                  }
                  onMouseLeave={() => setActiveAttachmentTooltip(null)}
                  onFocus={(event) =>
                    showAttachmentTooltip(
                      "library",
                      "deepspace-attach-library-tooltip",
                      "Attach from Library",
                      event.currentTarget,
                    )
                  }
                  onBlur={() => setActiveAttachmentTooltip(null)}
                  disabled={!conversationId || editingQueuedTurnId !== null}
                  className="deepspace-attachment-action"
                  aria-label="Attach an existing Library file"
                  aria-describedby={
                    activeAttachmentTooltip?.kind === "library"
                      ? "deepspace-attach-library-tooltip"
                      : undefined
                  }
                >
                  <FolderOpen size={16} />
                </button>
              </div>
              {/* Functional Model Dropdown */}
              <div ref={dropdownRef} className="relative flex-shrink-0">
                <button
                  type="button"
                  onClick={() => {
                    setModelDropdownOpen((open) => {
                      if (open) setModelSearch("");
                      return !open;
                    });
                  }}
                  disabled={isStreaming}
                  className={`${pillClass} border-glass-border bg-surface-2 text-foreground/60 hover:text-foreground flex items-center gap-1.5 transition-all hover:bg-white/5 active:scale-95`}
                >
                  {isStreaming ? (
                    <motion.span
                      aria-hidden="true"
                      className="inline-flex text-cyan-300"
                      animate={{
                        rotate: [0, -8, 8, -4, 0],
                        scale: [1, 1.12, 1],
                        filter: [
                          "drop-shadow(0 0 0 rgba(103,232,249,0))",
                          "drop-shadow(0 0 5px rgba(103,232,249,.9))",
                          "drop-shadow(0 0 0 rgba(103,232,249,0))",
                        ],
                      }}
                      transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut" }}
                    >
                      <Bot size={11} />
                    </motion.span>
                  ) : (
                    <Bot size={11} />
                  )}
                  <span className="max-w-[11rem] truncate">{modelName || "Select Model"}</span>
                  <ChevronDown
                    size={11}
                    className={`transition-transform duration-200 ${modelDropdownOpen ? "rotate-180" : ""}`}
                  />
                </button>

                <AnimatePresence>
                  {modelDropdownOpen && (
                    <motion.div
                      initial={{ opacity: 0, y: 8, scale: 0.98 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={{ opacity: 0, y: 6, scale: 0.98 }}
                      transition={{ duration: 0.16, ease: "easeOut" }}
                      className="deepspace-model-menu absolute bottom-full left-0 z-[100] mb-2 flex h-[min(22rem,calc(100dvh-2rem))] w-[min(31rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-xl border p-1"
                    >
                      {onModelSelectionModeChange ? (
                        <div className="deepspace-model-menu-auto border-b border-white/8 p-1">
                          <button
                            type="button"
                            role="switch"
                            aria-checked={modelSelectionMode === "auto"}
                            aria-label="Let DeepSpace choose the model"
                            onClick={() =>
                              onModelSelectionModeChange(
                                modelSelectionMode === "auto" ? "manual" : "auto",
                              )
                            }
                            className="flex w-full items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-left text-xs transition-all hover:bg-white/[0.06]"
                          >
                            <span className="flex min-w-0 flex-col">
                              <span className="font-medium text-white/90">
                                Let DeepSpace choose
                              </span>
                              <span className="text-[10px] text-white/50">
                                {modelSelectionMode === "auto"
                                  ? "The model is picked for each turn."
                                  : "This conversation uses the model you pick."}
                              </span>
                            </span>
                            <span
                              aria-hidden="true"
                              className={`relative h-4 w-7 shrink-0 rounded-full transition-colors ${
                                modelSelectionMode === "auto" ? "bg-emerald-400/70" : "bg-white/15"
                              }`}
                            >
                              <span
                                className={`absolute top-0.5 h-3 w-3 rounded-full bg-white transition-transform ${
                                  modelSelectionMode === "auto"
                                    ? "translate-x-3.5"
                                    : "translate-x-0.5"
                                }`}
                              />
                            </span>
                          </button>
                        </div>
                      ) : null}
                      <div className="deepspace-model-menu-search-shell sticky top-0 z-10 p-1">
                        <input
                          type="search"
                          value={modelSearch}
                          onChange={(event) => setModelSearch(event.target.value)}
                          onKeyDown={(event) => {
                            if (event.key === "Escape") {
                              setModelSearch("");
                              setModelDropdownOpen(false);
                            }
                          }}
                          autoFocus
                          placeholder="Search models..."
                          aria-label="Search models"
                          className="deepspace-model-menu-search h-8 w-full rounded-md border px-2.5 text-xs outline-none"
                        />
                      </div>
                      {providerGroups.length > 0 ? (
                        <div className="deepspace-model-menu-list min-h-0 flex-1 overflow-y-auto p-1">
                          {providerGroups.map((group) => {
                            const expanded = expandedProviderId === group.providerId;
                            const groupId = `deepspace-model-group-${group.providerId}`;
                            return (
                              <section
                                key={group.providerId}
                                className="deepspace-model-provider-group"
                              >
                                <button
                                  type="button"
                                  aria-expanded={expanded}
                                  aria-controls={groupId}
                                  onClick={() =>
                                    setModelGroupExpansion({
                                      search: normalizedModelSearch,
                                      providerId: expanded ? null : group.providerId,
                                    })
                                  }
                                  className="deepspace-model-provider-heading flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left transition-colors"
                                >
                                  <span
                                    aria-hidden="true"
                                    className="deepspace-model-provider-mark flex h-7 w-7 shrink-0 items-center justify-center"
                                  >
                                    <ProviderLogo providerType={group.providerType} size={22} />
                                  </span>
                                  <span className="flex min-w-0 flex-1 flex-col">
                                    <span
                                      role="heading"
                                      aria-level={3}
                                      className="deepspace-model-provider-name truncate text-xs font-semibold"
                                    >
                                      {group.providerName}
                                    </span>
                                    {group.providerType && (
                                      <span className="deepspace-model-provider-type truncate text-[9px] tracking-wide uppercase">
                                        {group.providerType.replaceAll("_", " ")}
                                      </span>
                                    )}
                                  </span>
                                  <span className="deepspace-model-provider-count shrink-0 text-[10px] tabular-nums">
                                    {group.models.length}
                                  </span>
                                  <ChevronDown
                                    size={12}
                                    aria-hidden="true"
                                    className={`deepspace-model-provider-chevron shrink-0 transition-transform duration-150 ${expanded ? "rotate-180" : ""}`}
                                  />
                                </button>
                                {expanded && (
                                  <div
                                    id={groupId}
                                    role="group"
                                    aria-label={`${group.providerName} models`}
                                    className="deepspace-model-provider-models space-y-0.5 pb-1 pl-2"
                                  >
                                    {group.models.map((m) => {
                                      const selected =
                                        m.modelName === modelName &&
                                        (!selectedProviderId ||
                                          m.providerId === selectedProviderId);
                                      return (
                                        <button
                                          key={`${m.providerId}-${m.modelName}`}
                                          type="button"
                                          onClick={() => {
                                            onModelSelect?.(m.providerId, m.modelName);
                                            setModelDropdownOpen(false);
                                            setModelSearch("");
                                          }}
                                          className={`deepspace-model-menu-option flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition-all ${
                                            selected
                                              ? "deepspace-model-menu-option--selected font-medium"
                                              : ""
                                          }`}
                                        >
                                          <span className="flex min-w-0 items-center gap-1.5 truncate">
                                            <span className="deepspace-model-menu-name truncate">
                                              {m.displayName}
                                            </span>
                                            {m.quantization && (
                                              <span className="deepspace-model-menu-quantization shrink-0 text-[9px] font-semibold tracking-wide uppercase">
                                                {m.quantization}
                                              </span>
                                            )}
                                          </span>
                                          {selected && (
                                            <Check
                                              size={11}
                                              className="deepspace-model-menu-check ml-2 flex-shrink-0"
                                            />
                                          )}
                                        </button>
                                      );
                                    })}
                                  </div>
                                )}
                              </section>
                            );
                          })}
                        </div>
                      ) : (
                        <div className="deepspace-model-menu-empty px-2.5 py-3 text-xs italic">
                          {availableModels.length ? "No matching models" : "No models found"}
                        </div>
                      )}
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>

              <div ref={reasoningDropdownRef} className="relative flex-shrink-0">
                {(() => {
                  const effortLabel =
                    reasoningEffort === "off"
                      ? "Off"
                      : !reasoningEffort
                        ? selectedModelMetadata?.reasoningAlwaysOn
                          ? "On · Default"
                          : selectedModelMetadata?.reasoningCapabilitiesKnown
                            ? "Provider default"
                            : "Auto"
                        : selectedModelMetadata?.reasoningToggleOnly && reasoningEffort === "on"
                          ? "On"
                          : formatReasoningEffort(reasoningEffort);
                  const activeBars =
                    reasoningEffort === "off"
                      ? 0
                      : reasoningEffort === "low" || reasoningEffort === "minimal"
                        ? 1
                        : reasoningEffort === "medium"
                          ? 2
                          : reasoningEffort === "high" ||
                              reasoningEffort === "xhigh" ||
                              reasoningEffort === "very_high" ||
                              reasoningEffort === "max" ||
                              reasoningEffort === "on"
                            ? 3
                            : 2;
                  return (
                    <button
                      type="button"
                      disabled={isStreaming}
                      onClick={() => setReasoningDropdownOpen((open) => !open)}
                      aria-label={`Reasoning effort: ${effortLabel}`}
                      title={`Reasoning effort: ${effortLabel}`}
                      aria-expanded={reasoningDropdownOpen}
                      className={`${pillClass} bg-surface-2 text-foreground/75 hover:text-foreground flex items-center gap-1.5 border-white/10 px-2 transition-all hover:border-cyan-300/40`}
                    >
                      <Gauge size={13} className="shrink-0" />
                      <span className="flex items-end gap-[1.5px]" aria-hidden="true">
                        {[1, 2, 3].map((bar) => (
                          <span
                            key={bar}
                            className={`w-[2px] rounded-full transition-colors ${
                              bar <= activeBars
                                ? effortColor(reasoningEffort ?? null)
                                : "bg-foreground/20"
                            }`}
                            style={{ height: `${4 + bar * 2.5}px` }}
                          />
                        ))}
                      </span>
                      <ChevronDown
                        size={10}
                        className={reasoningDropdownOpen ? "rotate-180" : ""}
                      />
                    </button>
                  );
                })()}
                <AnimatePresence>
                  {reasoningDropdownOpen && (
                    <motion.div
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: 4 }}
                      className="deepspace-reasoning-menu border-glass-border text-foreground absolute bottom-full left-0 isolate z-[70] mb-2 min-w-[150px] rounded-xl border bg-[#f4fbf7] p-1 shadow-[0_16px_40px_rgba(0,0,0,0.45)] dark:bg-[#101612]"
                    >
                      {reasoningOptions.map((effort) => (
                        <button
                          key={effort === null ? "auto" : effort}
                          type="button"
                          onClick={() => {
                            onReasoningEffortChange?.(effort);
                            setReasoningDropdownOpen(false);
                          }}
                          className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs ${reasoningEffort === effort ? "bg-cyan-400/15 text-cyan-200" : "text-foreground/75 hover:bg-foreground/[0.05]"}`}
                        >
                          <span className={`h-2 w-2 rounded-full ${effortColor(effort)}`} />
                          {!effort
                            ? selectedModelMetadata?.reasoningAlwaysOn
                              ? "Provider default (always on)"
                              : "Provider default"
                            : effort === "off"
                              ? "Off"
                              : selectedModelMetadata?.reasoningToggleOnly && effort === "on"
                                ? "On"
                                : formatReasoningEffort(effort)}
                        </button>
                      ))}
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            </div>

            <div ref={runtimeLegendRef} className="relative flex-shrink-0">
              <button
                type="button"
                onClick={() => setRuntimeLegendOpen((open) => !open)}
                aria-label="Show DeepSpace status legend"
                aria-expanded={runtimeLegendOpen}
                title="DeepSpace status legend"
                className={`deepspace-composer-control flex h-8 w-8 items-center justify-center rounded-lg border transition-all duration-200 ${
                  runtimeLegendOpen
                    ? "border-cyan-600/40 bg-cyan-100 text-cyan-800 dark:border-cyan-400/45 dark:bg-cyan-400/15 dark:text-cyan-200"
                    : "border-slate-300 bg-white/80 text-slate-500 hover:border-cyan-500/40 hover:text-cyan-700 dark:border-white/10 dark:bg-black/30 dark:text-white/45 dark:hover:border-cyan-400/30 dark:hover:text-cyan-200"
                }`}
              >
                <CircleHelp size={14} />
              </button>
              <AnimatePresence>
                {runtimeLegendOpen && (
                  <motion.div
                    initial={{ opacity: 0, y: 6, scale: 0.98 }}
                    animate={{ opacity: 1, y: 0, scale: 1 }}
                    exit={{ opacity: 0, y: 4, scale: 0.98 }}
                    transition={{ duration: 0.14, ease: "easeOut" }}
                    role="dialog"
                    aria-label="DeepSpace status legend"
                    className="absolute right-0 bottom-full isolate z-[70] mb-2 w-[min(19rem,calc(100vw-2rem))] rounded-xl border border-slate-200 bg-white/95 p-3 text-[10px] leading-4 text-slate-600 shadow-2xl ring-1 ring-slate-900/10 backdrop-blur-xl dark:border-white/10 dark:bg-[#0b1411]/95 dark:text-white/65 dark:ring-black/50"
                  >
                    <div className="mb-2 flex items-center justify-between gap-3 text-[11px] font-semibold tracking-wide text-slate-900 dark:text-white/90">
                      <span>DeepSpace status</span>
                      <button
                        type="button"
                        onClick={() => setRuntimeLegendOpen(false)}
                        className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-slate-300/80 bg-slate-100 text-slate-700 transition-colors hover:bg-slate-200 hover:text-slate-950 dark:border-white/15 dark:bg-white/10 dark:text-white/80 dark:hover:bg-white/20 dark:hover:text-white"
                        aria-label="Close status legend"
                        title="Close"
                      >
                        <X size={13} />
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-x-3 gap-y-1.5">
                      {[
                        ["bg-emerald-400", "Ready / typing"],
                        ["bg-amber-300", "Submitting"],
                        ["bg-cyan-300", "Thinking / receiving"],
                        ["bg-blue-400", "Web/search tool"],
                        ["bg-violet-300", "Reading data"],
                        ["bg-fuchsia-300", "Writing data"],
                        ["bg-slate-500 dark:bg-white", "Completed"],
                        ["bg-red-400", "Error"],
                      ].map(([color, label]) => (
                        <span key={label} className="flex items-center gap-1.5">
                          <span
                            className={`h-1.5 w-1.5 rounded-full ${color}`}
                            aria-hidden="true"
                          />
                          {label}
                        </span>
                      ))}
                    </div>
                    <p className="mt-2 border-t border-slate-200 pt-2 text-slate-500 dark:border-white/10 dark:text-white/45">
                      The square button stops a running response; the send button sends your
                      message. Context glow shifts from cyan to amber/red as the model window fills.
                    </p>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>

            {(() => {
              const hasContent = Boolean(
                query.trim() ||
                attachments.some((item) => item.status === "ready") ||
                reviewComments.length > 0,
              );
              return (
                <div className="flex flex-shrink-0 items-center gap-2 sm:gap-3">
                  <button
                    type="button"
                    onClick={() => void toggleVoiceDictation()}
                    disabled={isTranscribingVoice}
                    aria-label={isRecordingVoice ? "Stop voice dictation" : "Voice dictation"}
                    title={
                      isTranscribingVoice
                        ? "Transcribing audio..."
                        : isRecordingVoice
                          ? "Stop recording"
                          : "Dictate prompt"
                    }
                    className={`deepspace-composer-control relative flex h-10 w-10 items-center justify-center rounded-xl border transition-colors disabled:opacity-50 ${
                      isRecordingVoice
                        ? "border-red-500/50 bg-red-500/15 text-red-500"
                        : "border-border-subtle bg-surface-1 text-text-muted hover:text-text-primary hover:bg-surface-2"
                    }`}
                  >
                    {isTranscribingVoice ? (
                      <AverQelLoader size={16} className="animate-spin" />
                    ) : isRecordingVoice ? (
                      <Square size={14} className="fill-current" />
                    ) : (
                      <Mic size={16} />
                    )}
                  </button>
                  {editingQueuedTurnId ? (
                    <motion.button
                      type="button"
                      onClick={submitWithAttachments}
                      disabled={!query.trim() || queueAction !== null}
                      aria-label="Save queued prompt"
                      title="Save this prompt and keep its queue position"
                      className="deepspace-composer-control deepspace-composer-send border-primary/45 from-primary/95 to-primary text-primary-foreground hover:border-primary/70 disabled:border-border-subtle disabled:bg-surface-2 disabled:text-muted-foreground relative flex h-10 w-10 items-center justify-center rounded-xl border bg-gradient-to-br shadow-[0_8px_20px_rgba(var(--primary),0.25)] transition-[border-color,background-color,box-shadow,filter] hover:brightness-110 active:brightness-95 disabled:cursor-not-allowed disabled:shadow-none"
                      whileHover={{ scale: 1.06 }}
                      whileTap={{ scale: 0.94 }}
                    >
                      <Check className="h-[18px] w-[18px]" strokeWidth={2.5} />
                    </motion.button>
                  ) : isStreaming ? (
                    hasContent ? (
                      <>
                        {shouldShowActiveResponseControls ? (
                          <motion.button
                            type="button"
                            onClick={onStop}
                            disabled={stopping}
                            aria-label={stopping ? "Stopping response" : "Stop response"}
                            title={
                              stopping
                                ? "Waiting for the server to stop this response"
                                : "Stop response"
                            }
                            className="deepspace-composer-control deepspace-composer-stop flex h-10 w-10 items-center justify-center rounded-xl border border-red-300/45 bg-red-400/10 text-red-100 transition hover:bg-red-400/20 active:scale-95 disabled:cursor-wait disabled:opacity-55"
                            whileTap={{ scale: 0.94 }}
                          >
                            {stopping ? (
                              <AverQelLoader size={16} aria-hidden="true" />
                            ) : (
                              <StopIcon />
                            )}
                          </motion.button>
                        ) : null}
                        <div ref={queueSplitMenuRef} className="relative flex items-center">
                          <div className="border-primary/45 from-primary/95 to-primary text-primary-foreground flex h-10 items-stretch overflow-hidden rounded-xl border bg-gradient-to-br shadow-[0_8px_20px_rgba(var(--primary),0.25)]">
                            <button
                              type="button"
                              onClick={() => {
                                setQueueSplitMenuOpen(false);
                                submitWithAttachments();
                              }}
                              disabled={attachments.some(
                                (item) =>
                                  item.status === "uploading" || item.status === "processing",
                              )}
                              aria-label="Queue message"
                              title="Add to queue (will run after current response finishes)"
                              className="deepspace-composer-control deepspace-composer-send inline-flex cursor-pointer items-center gap-1.5 px-3 text-xs font-semibold transition hover:brightness-110 active:brightness-95 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              <ArrowUp className="h-3.5 w-3.5" strokeWidth={2.4} />
                              <span>Queue</span>
                            </button>
                            {shouldShowActiveResponseControls ? (
                              <button
                                type="button"
                                onClick={() => setQueueSplitMenuOpen((prev) => !prev)}
                                aria-label="More queue options"
                                aria-haspopup="menu"
                                aria-expanded={queueSplitMenuOpen}
                                title="Steer or queue options"
                                className="deepspace-composer-control deepspace-composer-send flex cursor-pointer items-center justify-center border-l border-white/25 px-2 transition hover:brightness-110 active:brightness-95"
                              >
                                <ChevronDown
                                  className={`h-3.5 w-3.5 transition-transform duration-150 ${
                                    queueSplitMenuOpen ? "rotate-180" : ""
                                  }`}
                                />
                              </button>
                            ) : null}
                          </div>
                          {queueSplitMenuOpen && shouldShowActiveResponseControls ? (
                            <div
                              role="menu"
                              aria-label="Queue send options"
                              className="absolute right-0 bottom-12 z-[120] w-56 rounded-xl border border-teal-700/20 bg-[#f6fbf9] p-1 text-xs shadow-xl dark:border-white/15 dark:bg-[#101612]"
                            >
                              <button
                                type="button"
                                role="menuitem"
                                aria-label="Steer now"
                                onClick={() => {
                                  setQueueSplitMenuOpen(false);
                                  onSteer?.();
                                }}
                                className="flex w-full cursor-pointer items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-amber-500/12 dark:hover:bg-amber-300/10"
                              >
                                <span className="mt-0.5 font-mono text-xs font-bold text-amber-700 dark:text-amber-300">
                                  ↳
                                </span>
                                <span className="min-w-0">
                                  <span className="block font-semibold text-slate-900 dark:text-amber-100">
                                    Steer now
                                  </span>
                                  <span className="block text-[11px] text-slate-600 dark:text-slate-400">
                                    Stop active turn &amp; run next
                                  </span>
                                </span>
                              </button>
                            </div>
                          ) : null}
                        </div>
                      </>
                    ) : shouldShowActiveResponseControls ? (
                      <motion.button
                        type="button"
                        onClick={onStop}
                        disabled={stopping}
                        aria-label={stopping ? "Stopping response" : "Stop response"}
                        title={
                          stopping
                            ? "Waiting for the server to stop this response"
                            : "Stop response"
                        }
                        className="deepspace-composer-control deepspace-composer-stop flex h-10 w-10 items-center justify-center rounded-xl border border-red-300/45 bg-red-400/10 text-red-100 transition hover:bg-red-400/20 active:scale-95 disabled:cursor-wait disabled:opacity-55"
                        whileTap={{ scale: 0.94 }}
                      >
                        {stopping ? <AverQelLoader size={16} aria-hidden="true" /> : <StopIcon />}
                      </motion.button>
                    ) : (
                      <motion.button
                        type="button"
                        onClick={submitWithAttachments}
                        disabled={
                          !hasContent ||
                          attachments.some(
                            (item) => item.status === "uploading" || item.status === "processing",
                          )
                        }
                        aria-label="Queue message"
                        title="Add to queue (will run after current response finishes)"
                        className="deepspace-composer-control deepspace-composer-send border-primary/45 from-primary/95 to-primary text-primary-foreground hover:border-primary/70 disabled:border-border-subtle disabled:bg-surface-2 disabled:text-muted-foreground relative flex h-10 w-10 items-center justify-center rounded-xl border bg-gradient-to-br shadow-[0_8px_20px_rgba(var(--primary),0.25)] transition-[border-color,background-color,box-shadow,filter] hover:brightness-110 active:brightness-95 disabled:cursor-not-allowed disabled:shadow-none"
                        whileHover={{ scale: 1.06 }}
                        whileTap={{ scale: 0.94 }}
                      >
                        <SendIcon />
                      </motion.button>
                    )
                  ) : resumableCheckpoint && onResumeCheckpoint && !hasContent ? (
                    <motion.button
                      type="button"
                      onClick={onResumeCheckpoint}
                      aria-label="Resume from checkpoint"
                      title="Resume interrupted turn from saved checkpoint on this same conversation"
                      className="deepspace-composer-control deepspace-composer-send inline-flex h-10 items-center gap-1.5 rounded-xl border border-emerald-400/50 bg-emerald-500 px-3.5 text-xs font-semibold text-white shadow-[0_8px_20px_rgba(16,185,129,0.28)] transition hover:brightness-110 active:brightness-95"
                      whileHover={{ scale: 1.04 }}
                      whileTap={{ scale: 0.96 }}
                    >
                      <Play className="h-3.5 w-3.5 fill-current" />
                      <span>Resume</span>
                    </motion.button>
                  ) : (
                    <motion.button
                      type="button"
                      onClick={submitWithAttachments}
                      disabled={
                        !hasContent ||
                        attachments.some(
                          (item) => item.status === "uploading" || item.status === "processing",
                        )
                      }
                      aria-label="Send message"
                      title="Send message"
                      className="deepspace-composer-control deepspace-composer-send border-primary/45 from-primary/95 to-primary text-primary-foreground hover:border-primary/70 disabled:border-border-subtle disabled:bg-surface-2 disabled:text-muted-foreground relative flex h-10 w-10 items-center justify-center rounded-xl border bg-gradient-to-br shadow-[0_8px_20px_rgba(var(--primary),0.25)] transition-[border-color,background-color,box-shadow,filter] hover:brightness-110 active:brightness-95 disabled:cursor-not-allowed disabled:shadow-none"
                      whileHover={{ scale: 1.06 }}
                      whileTap={{ scale: 0.94 }}
                    >
                      <SendIcon />
                    </motion.button>
                  )}
                </div>
              );
            })()}
          </div>
        </div>
      </div>
      {activeAttachmentTooltip && !anyComposerPopoverOpen
        ? createPortal(
            <span
              id={activeAttachmentTooltip.id}
              role="tooltip"
              className={attachmentTooltipClassName}
              style={{ left: activeAttachmentTooltip.left, top: activeAttachmentTooltip.top }}
            >
              {activeAttachmentTooltip.label}
            </span>,
            document.body,
          )
        : null}
      {attachmentPreview && typeof document !== "undefined"
        ? createPortal(
            <div
              className="fixed inset-0 z-[200] flex items-center justify-center overflow-auto bg-slate-950/45 p-4 backdrop-blur-md"
              role="dialog"
              aria-modal="true"
              aria-label={`Preview ${attachmentPreview.name}`}
              onClick={() => setAttachmentPreview(null)}
            >
              <div
                className="w-full max-w-2xl rounded-2xl border border-emerald-300/40 bg-white p-4 shadow-2xl dark:bg-slate-950"
                onClick={(event) => event.stopPropagation()}
              >
                <div className="mb-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{attachmentPreview.name}</p>
                    <p className="text-xs text-emerald-700">
                      Shared from this composer ·{" "}
                      {attachmentPreview.status === "ready"
                        ? "saved to Library"
                        : attachmentPreview.status}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setAttachmentPreview(null)}
                    aria-label="Close preview"
                  >
                    <X size={18} />
                  </button>
                </div>
                {attachmentPreview.previewUrl ? (
                  <img
                    src={attachmentPreview.previewUrl}
                    alt={attachmentPreview.name}
                    className="max-h-[65vh] w-full rounded-xl object-contain"
                  />
                ) : (
                  <div className="flex h-48 flex-col items-center justify-center rounded-xl bg-emerald-50 text-emerald-900">
                    <FileText size={34} />
                    <span className="mt-2 text-sm">Secure Library file preview</span>
                    <button
                      type="button"
                      onClick={() => {
                        window.dispatchEvent(
                          new CustomEvent("deepspace-library-open", {
                            detail: { fileId: attachmentPreview.id },
                          }),
                        );
                        setAttachmentPreview(null);
                      }}
                      className="mt-3 rounded-lg border border-emerald-500/40 px-3 py-1 text-xs font-semibold"
                    >
                      Open in Library
                    </button>
                  </div>
                )}
              </div>
            </div>,
            document.body,
          )
        : null}
      {libraryPickerOpen && typeof document !== "undefined"
        ? createPortal(
            <div
              className="fixed inset-0 z-[210] flex items-center justify-center overflow-auto bg-slate-950/45 p-4 backdrop-blur-md"
              onClick={() => setLibraryPickerOpen(false)}
            >
              <div
                className="w-full max-w-lg rounded-2xl bg-white p-4 shadow-2xl dark:bg-slate-950"
                onClick={(event) => event.stopPropagation()}
              >
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="font-semibold">Attach from Library</h2>
                  <button
                    type="button"
                    onClick={() => setLibraryPickerOpen(false)}
                    aria-label="Close library picker"
                  >
                    <X size={18} />
                  </button>
                </div>
                <div className="max-h-80 space-y-1 overflow-auto">
                  {libraryFiles.length ? (
                    libraryFiles.map((file) => (
                      <button
                        key={file.id}
                        type="button"
                        onClick={() => attachLibraryFile(file)}
                        className="flex w-full items-center gap-2 rounded-lg p-2 text-left text-sm hover:bg-emerald-50 dark:hover:bg-emerald-950/30"
                      >
                        <FileText size={16} className="text-emerald-600" />
                        <span className="truncate">{file.name}</span>
                      </button>
                    ))
                  ) : (
                    <p className="text-muted-foreground p-3 text-sm">
                      No files in this Library folder yet.
                    </p>
                  )}
                </div>
              </div>
            </div>,
            document.body,
          )
        : null}
      <DeepSpaceFileMentions
        isOpen={fileMentionsOpen}
        onClose={() => setFileMentionsOpen(false)}
        onSelect={handleFileMentionSelect}
        conversationId={conversationId}
        inputValue={query}
        cursorPosition={composerSelectionStart ?? query.length}
        textareaRef={textareaRef}
      />
      <DeepSpaceSlashMenu
        isOpen={slashMenuOpen}
        onClose={() => {
          setDismissedSlashPrefix(query.slice(0, composerSelectionStart ?? query.length));
          setSlashMenuOpen(false);
        }}
        onExecute={async (command) => {
          setSlashMenuOpen(false);
          if (command === "btw") {
            onQueryChange("");
            window.dispatchEvent(
              new CustomEvent("deepspace:btw-open", { detail: { question: "" } }),
            );
            return;
          }
          if (command === "plan") {
            onQueryChange("");
            onPlanModeChange?.(!planModeActive);
            return;
          }
          if (
            conversationId &&
            (command === "compact" || command === "help" || command === "export")
          ) {
            onQueryChange("");
            if (command === "export") {
              const res = await fetchWithAuth(
                `/deepspace/export/${encodeURIComponent(conversationId)}?format=zip`,
              );
              if (res.ok) {
                const blob = await res.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = `deepspace-session-${conversationId.slice(0, 8)}.zip`;
                a.click();
                URL.revokeObjectURL(url);
              }
              return;
            }
            await fetchWithAuth(`/host/chats/${encodeURIComponent(conversationId)}/slash-command`, {
              method: "POST",
              body: JSON.stringify({ input: `/${command}` }),
            });
            return;
          }
          onQueryChange(`/${command} `);
          textareaRef.current?.focus();
        }}
        conversationId={conversationId}
        inputValue={query}
        cursorPosition={composerSelectionStart ?? query.length}
        textareaRef={textareaRef}
      />
    </div>
  );
}
