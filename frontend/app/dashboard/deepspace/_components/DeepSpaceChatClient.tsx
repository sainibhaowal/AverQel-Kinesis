"use client";

import { AverQelLoader } from "@/app/components/ui/AverQelLoading";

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
import { hasAdminRole } from "@/lib/roles";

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
import DeepSpaceJobsPanel from "./DeepSpaceJobsPanel";
import DeepSpaceAgentTeamPanel from "./DeepSpaceAgentTeamPanel";
import DeepSpaceWorkflowEditor from "./DeepSpaceWorkflowEditor";
import { WorkflowsTab, TrajectoryTab, DeliverablesTab } from "./DeepSpaceSidePanel";
import { fetchWithAuth } from "@/lib/api";
import { connectMarketplaceEntry, getMCPServer } from "@/lib/mcp-api";
import { chooseModel, letDeepSpaceChoose, readConversationModel } from "../_lib/model-selection";
import { useRealtimeEvents } from "@/lib/realtime";
import { saveMCPActiveContext } from "@/lib/mcp-context";
import {
  listProviders,
  listProviderModels,
  refreshProviderModels,
  getModelReasoningCapabilities,
  listAssignments,
  createAssignment,
  updateAssignment,
} from "@/lib/providers-api";
import type { ProviderConfig, ModelReasoningCapabilities } from "@/lib/providers-api";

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
} from "../_lib/reasoning-options";
import { taskProgressFromTimeline } from "../_lib/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../_lib/queue-api";
import type { ReasoningEffort } from "../_lib/reasoning-options";
import type {
  AgentStep,
  DeepSpaceHistoryMessage,
  DeepSpaceHistoryVersion,
  DeepSpaceStreamEvent,
  StructuredBlock,
} from "../_lib/deepspace-stream";
import type { GalleryAssetRef, GalleryAssetRetention } from "../../query/_components/GalleryBlock";
import {
  calculateLiveTokensPerSecond,
  estimateLiveOutputTokens,
  mergeOutputTokenEstimate,
} from "../_lib/live-token-metrics";

import DeepSpaceComposer, { type DeepSpaceRuntimePhase } from "./DeepSpaceComposer";
import type { DeepSpaceAgentNotePreview } from "./DeepSpaceEditor";
import DeepSpaceThread from "./DeepSpaceThread";
import DeepSpaceApprovalCard from "./DeepSpaceApprovalCard";
import DeepSpaceQuestionCard, { type MCPConnectionPromptOption } from "./DeepSpaceQuestionCard";
import DeepSpaceAgentTree from "./DeepSpaceAgentTree";
import DeepSpaceSidePanel, { type DeepSpaceSidePanelTab } from "./DeepSpaceSidePanel";
import {
  listWorkspaceTree,
  type TerminalShell,
  type WorkspaceEntry,
} from "../_lib/workspace-panel-api";
import { normalizeWorkspaceFilePath } from "../_lib/workspace-wrap-files";
import {
  listAgentModes,
  readConversationAgentMode,
  writeConversationAgentMode,
  subscribeDefaultPresetChanged,
} from "../_lib/agent-mode-api";
import type { AgentMode } from "../_lib/agent-mode-api";
import {
  createWorkspace,
  deleteWorkspace,
  listWorkspaces,
  readConversationWorkspace,
  writeConversationWorkspace,
} from "../_lib/workspace-api";
import type { Workspace } from "../_lib/workspace-api";
import DeepSpaceScrollTracker from "./DeepSpaceScrollTracker";
import {
  DeepSpaceOperationalSummaryContent,
  type OperationalSummary,
} from "./DeepSpaceOperationalSummary";
import DeepSpaceGoalBar, {
  firstRealConversationId,
  isRealConversationId,
} from "./DeepSpaceGoalBar";
import { forkConversation } from "../_lib/conversation-api";
import DeepSpaceRevertModal from "./DeepSpaceRevertModal";
import DeepSpaceHandoffModal from "./DeepSpaceHandoffModal";
import { formatReviewCommentsPrompt, type LineReviewComment } from "../_lib/review-comments";
import {
  dismissRecoveryState,
  getRecoveryState,
  type ExecutionClaimCheckpoint,
} from "../_lib/recovery-api";

// Deep links name a conversation with this query parameter. The DeepSpace
// page reads the same name when it opens a conversation from a link.
const CONVERSATION_LINK_PARAM = "note";
const COPY_LINK_FEEDBACK_MS = 2_500;
const SCROLL_TO_LATEST_SHOW_THRESHOLD_PX = 240;
const SCROLL_TO_LATEST_HIDE_THRESHOLD_PX = 60;

type LinkCopyStatus = "idle" | "copied" | "selected";

function buildConversationLink(pathname: string, conversationId: string): string {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const params = new URLSearchParams();
  params.set(CONVERSATION_LINK_PARAM, conversationId);
  return `${origin}${pathname}?${params.toString()}`;
}

// `usePathname` returns null when the chat renders outside the App Router.
function resolveConversationPath(pathname: string | null): string {
  if (pathname) return pathname;
  return typeof window === "undefined" ? "" : window.location.pathname;
}

async function writeConversationLinkToClipboard(url: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(url);
      return true;
    }
  } catch {
    // The browser can refuse clipboard access. The selection fallback below
    // still leaves the user a copyable link.
  }
  return false;
}

// Selects the link in a temporary field so it can still be copied by hand
// when the clipboard is unavailable. The field stays in the document while
// the selection is active.
function selectConversationLinkForManualCopy(
  url: string,
  manualFieldRef: RefObject<HTMLTextAreaElement | null>,
): boolean {
  if (typeof document === "undefined") return false;
  manualFieldRef.current?.remove();
  const field = document.createElement("textarea");
  field.value = url;
  field.setAttribute("readonly", "");
  field.style.position = "fixed";
  field.style.top = "0";
  field.style.left = "-9999px";
  document.body.appendChild(field);
  field.focus();
  field.select();
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch {
    // `execCommand` is unavailable in some browsers. The selected field stays
    // in the document so the link can be copied with the keyboard.
  }
  if (copied) {
    field.remove();
    manualFieldRef.current = null;
    return true;
  }
  manualFieldRef.current = field;
  return false;
}

function customProviderReasoningOptions(provider: ProviderConfig | undefined) {
  if (provider?.provider_type !== "custom") {
    return {
      supportedReasoningEfforts: [] as string[],
      reasoningCapabilitiesKnown: false,
      reasoningToggleOnly: false,
      reasoningAlwaysOn: false,
    };
  }

  const metadata = provider.metadata_json;
  const compatible = metadata.openai_compatible;
  const endpointSettings =
    compatible && typeof compatible === "object" && !Array.isArray(compatible)
      ? (compatible as Record<string, unknown>)
      : {};
  const reasoning =
    endpointSettings.reasoning &&
    typeof endpointSettings.reasoning === "object" &&
    !Array.isArray(endpointSettings.reasoning)
      ? (endpointSettings.reasoning as Record<string, unknown>)
      : {};
  const rootEfforts = metadata.supported_reasoning_efforts;
  const nestedEfforts = reasoning.supported_efforts;
  const configuredEfforts =
    Array.isArray(rootEfforts) && rootEfforts.length > 0 ? rootEfforts : nestedEfforts;
  const supportedReasoningEfforts = Array.isArray(configuredEfforts)
    ? configuredEfforts.filter(isValidReasoningEffort)
    : [];

  return {
    supportsReasoning: supportedReasoningEfforts.length > 0 || Boolean(reasoning.toggle_parameter),
    supportedReasoningEfforts,
    // Custom endpoint capability is explicit. An empty list means the
    // endpoint has no advertised reasoning controls; it must not fall back to
    // generic-provider guesses in the composer.
    reasoningCapabilitiesKnown: true,
    reasoningToggleOnly:
      Boolean(reasoning.toggle_parameter) && supportedReasoningEfforts.length === 0,
    canDisableReasoning:
      Boolean(reasoning.toggle_parameter) || reasoning.effort_off_value !== undefined,
    reasoningAlwaysOn:
      supportedReasoningEfforts.length > 0 &&
      !Boolean(reasoning.toggle_parameter) &&
      reasoning.effort_off_value === undefined,
  };
}

// The worker normally emits a durable terminal event within a couple of
// seconds of a cancellation request. Do not leave the browser in a perpetual
// active state if that connection or worker has failed after accepting Stop.
const STOP_RECONCILIATION_GRACE_MS = 1_500;

function readPartialJsonStringValue(input: string, key: string): string | null {
  const keyStart = input.indexOf(`"${key}"`);
  if (keyStart < 0) return null;
  const colon = input.indexOf(":", keyStart + key.length + 2);
  if (colon < 0) return null;
  const openingQuote = input.indexOf('"', colon + 1);
  if (openingQuote < 0) return null;

  let value = "";
  for (let index = openingQuote + 1; index < input.length; index += 1) {
    const character = input[index]!;
    if (character === '"') return value;
    if (character !== "\\") {
      value += character;
      continue;
    }
    const escaped = input[index + 1];
    if (!escaped) break;
    if (escaped === "u") {
      const code = input.slice(index + 2, index + 6);
      if (code.length < 4 || !/^[0-9a-f]{4}$/i.test(code)) break;
      value += String.fromCharCode(Number.parseInt(code, 16));
      index += 5;
      continue;
    }
    const escapes: Record<string, string> = {
      '"': '"',
      "\\": "\\",
      "/": "/",
      b: "\b",
      f: "\f",
      n: "\n",
      r: "\r",
      t: "\t",
    };
    if (!(escaped in escapes)) break;
    value += escapes[escaped]!;
    index += 1;
  }
  return value;
}

function readWritePreview(input: string): { markdown: string; mode: "replace" | "append" } | null {
  const markdown = readPartialJsonStringValue(input, "markdown");
  if (markdown === null) return null;
  return {
    markdown,
    mode: readPartialJsonStringValue(input, "mode") === "append" ? "append" : "replace",
  };
}
interface DeepSpaceChatClientProps {
  onInsertLatestAnswer?: (content: string) => void;
  onAgentNotePreview?: (preview: DeepSpaceAgentNotePreview & { conversationId: string }) => void;
  onAgentNoteCommitted?: (update: { conversationId: string; contentHtml: string }) => void;
  onVisualBlockChange?: (messageId: string, block: StructuredBlock) => void | Promise<void>;
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  onSelectNote?: (noteId: string) => void;
  onNewNote?: () => Promise<unknown> | void;
  onConversationRenamed?: (note: {
    id: string;
    title: string;
    updated_at: string;
    content_html?: string | null;
  }) => void;
  onConversationForked?: (note: {
    id: string;
    title: string;
    content_html?: string | null;
    updated_at: string;
  }) => void;
  onConversationUnavailable?: (conversationId: string) => void;
  activeConversationId: string | null;
  currentContent?: string;
  isMobileStacked?: boolean;
  panelMode?: "split" | "notes" | "chat" | "memory";
  onSetPanelMode?: (mode: "split" | "notes" | "chat" | "memory") => void;
  isHistoryOpen?: boolean;
  onSetHistoryOpen?: (open: boolean) => void;
  isSidePanelOpen?: boolean;
  onSetSidePanelOpen?: (open: boolean) => void;
}

type QueuedTurn = {
  clientRequestId: string;
  regenerateMessageId?: string | null;
  prompt: string;
  priority: number;
  sequence: number;
  status: "queued" | "running" | "cancelling" | "awaiting_user" | "awaiting_approval" | "failed";
};

type EditingQueuedTurn = {
  clientRequestId: string;
  originalPrompt: string;
};

type QueueState = {
  paused: boolean;
  failedRequestId: string | null;
  activeRequestId: string | null;
  pausedAt: string | null;
};

type ProviderOperationalSummary = OperationalSummary["providers"][number];

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function isFailureRate(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1;
}

function isLatency(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value) && value >= 0);
}

function normalizedPercentiles(
  sampleSize: number,
  p50: number | null,
  p95: number | null,
): Pick<OperationalSummary, "p50_latency_ms" | "p95_latency_ms"> {
  if (sampleSize === 0 || p50 === null || p95 === null || p95 < p50) {
    return { p50_latency_ms: null, p95_latency_ms: null };
  }
  return { p50_latency_ms: p50, p95_latency_ms: p95 };
}

function isProviderOperationalSummary(value: unknown): value is ProviderOperationalSummary {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const metric = value as Record<string, unknown>;
  return (
    typeof metric.provider === "string" &&
    metric.provider.length > 0 &&
    isNonNegativeInteger(metric.sample_size) &&
    isFailureRate(metric.failure_rate) &&
    isLatency(metric.p50_latency_ms) &&
    isLatency(metric.p95_latency_ms)
  );
}

function parseOperationalSummary(value: unknown): OperationalSummary | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const summary = value as Record<string, unknown>;
  if (
    !isNonNegativeInteger(summary.sample_size) ||
    !isFailureRate(summary.failure_rate) ||
    !isLatency(summary.p50_latency_ms) ||
    !isLatency(summary.p95_latency_ms) ||
    !Array.isArray(summary.providers)
  ) {
    return null;
  }
  const providers = summary.providers;
  if (!providers.every(isProviderOperationalSummary)) return null;
  if (providers.reduce((total, metric) => total + metric.sample_size, 0) !== summary.sample_size) {
    return null;
  }
  return {
    sample_size: summary.sample_size,
    failure_rate: summary.failure_rate,
    ...normalizedPercentiles(summary.sample_size, summary.p50_latency_ms, summary.p95_latency_ms),
    providers: providers.map((metric) => ({
      ...metric,
      ...normalizedPercentiles(metric.sample_size, metric.p50_latency_ms, metric.p95_latency_ms),
    })),
  };
}

const EMPTY_PROMPTS = [
  "Help me think through this idea clearly.",
  "Draft a concise message I can send to my team.",
  "Turn these rough thoughts into a cleaner note.",
  "Explain this topic simply, then improve the wording.",
];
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
  const selectedConversationIdRef = useRef(activeConversationId ?? state.currentConversationId);
  const draftAgentModeRef = useRef<string | null>(null);
  const draftPlanModeRef = useRef(false);
  const currentConversationIdRef = useRef(state.currentConversationId);
  const conversationSelectionVersionRef = useRef(0);
  const activeConversationSelectionRef = useRef(activeConversationId);

  // The selected conversation follows the prop as soon as it changes.
  // Otherwise the guard that decides which conversation may load
  // still names the previous one, and the newly selected
  // conversation is never fetched.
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

  const handleVisualBlockChange = useCallback(
    async (messageId: string, block: StructuredBlock) => {
      const conversationId = activeConversationId ?? state.currentConversationId;
      if (!conversationId) return;
      const expectedRevision =
        typeof (block as StructuredBlock & { revision?: number }).revision === "number"
          ? Math.max(0, Number((block as StructuredBlock & { revision?: number }).revision) - 1)
          : undefined;
      const response = (await fetchWithAuth(
        `/deepspace/chats/${conversationId}/messages/${messageId}/visual-block`,
        {
          method: "PATCH",
          body: JSON.stringify({
            block_id: block.id,
            block,
            ...(expectedRevision === undefined ? {} : { expected_revision: expectedRevision }),
          }),
        },
      )) as Response;
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        toast.error(String(payload?.detail?.message ?? "Visual edit could not be saved."));
        return false;
      }
      const savedMessage = (await response.json()) as {
        content?: string;
        metadata_json?: {
          visual_blocks?: Record<string, { block?: StructuredBlock }>;
        };
      };
      const persistedBlock = savedMessage.metadata_json?.visual_blocks?.[block.id]?.block ?? block;
      const current = messagesRef.current.find((message) => message.id === messageId);
      const nextBlocks = (current?.blocks ?? []).map((item) =>
        item.id === block.id ? persistedBlock : item,
      );
      dispatch({
        type: "update_message",
        messageId,
        data: {
          blocks: nextBlocks,
          ...(typeof savedMessage.content === "string"
            ? { content: savedMessage.content, rawContent: savedMessage.content }
            : {}),
        },
      });
      try {
        await onVisualBlockChange?.(messageId, persistedBlock);
      } catch (error) {
        toast.error(
          error instanceof Error
            ? error.message
            : "The visual edit could not be saved to the note.",
        );
      }
      return true;
    },
    [activeConversationId, onVisualBlockChange, state.currentConversationId],
  );

  const handleImportGalleryAsset = useCallback(
    async (
      _messageId: string,
      url: string,
      retention: GalleryAssetRetention,
    ): Promise<GalleryAssetRef> => {
      const conversationId = activeConversationId ?? state.currentConversationId;
      if (!conversationId)
        throw new Error("Open a DeepSpace conversation before importing images.");
      const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/assets/import`, {
        method: "POST",
        body: JSON.stringify({ url, retention }),
        timeoutMs: 30_000,
      })) as Response;
      const result = (await response.json().catch(() => null)) as {
        id?: string;
        content_type?: string;
        source?: string;
        download_url?: string | null;
        detail?: { message?: string };
      } | null;
      if (!response.ok || !result?.id || !result.download_url) {
        throw new Error(result?.detail?.message ?? "The image could not be cached in this chat.");
      }
      return {
        url,
        owned_url: result.download_url,
        mime_type: result.content_type ?? null,
        status: "owned",
        file_id: result.id,
        retention: result.source === "temporary_asset" ? "temporary" : "library",
      };
    },
    [activeConversationId, state.currentConversationId],
  );

  const handleRetainGalleryAsset = useCallback(
    async (_messageId: string, fileId: string): Promise<GalleryAssetRef> => {
      const conversationId = activeConversationId ?? state.currentConversationId;
      if (!conversationId) throw new Error("Open a DeepSpace conversation before saving images.");
      const response = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/assets/${encodeURIComponent(fileId)}/retain`,
        { method: "POST", body: JSON.stringify({}) },
      )) as Response;
      const result = (await response.json().catch(() => null)) as {
        id?: string;
        content_type?: string;
        download_url?: string | null;
        detail?: { message?: string };
      } | null;
      if (!response.ok || !result?.id || !result.download_url) {
        throw new Error(result?.detail?.message ?? "The image could not be saved to Library.");
      }
      return {
        url: "",
        owned_url: result.download_url,
        mime_type: result.content_type ?? null,
        status: "owned",
        file_id: result.id,
        retention: "library",
      };
    },
    [activeConversationId, state.currentConversationId],
  );

  useEffect(() => {
    noteArgumentBuffersRef.current.clear();
    resumedRunRef.current = null;
    queueReconnectRef.current = null;
  }, [activeConversationId]);

  useEffect(() => {
    notePreviewCallbackRef.current = onAgentNotePreview;
    noteCommitCallbackRef.current = onAgentNoteCommitted;
  }, [onAgentNoteCommitted, onAgentNotePreview]);

  useEffect(() => {
    return () => {
      if (completionPulseTimeoutRef.current !== null) {
        window.clearTimeout(completionPulseTimeoutRef.current);
        completionPulseTimeoutRef.current = null;
      }
      if (linkCopyTimerRef.current !== null) {
        window.clearTimeout(linkCopyTimerRef.current);
        linkCopyTimerRef.current = null;
      }
      manualCopyFieldRef.current?.remove();
      manualCopyFieldRef.current = null;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const fetchModelsAndAssignments = async () => {
      try {
        const [providersResult, assignmentsList] = await Promise.all([
          listProviders().then(
            (providersList) => ({ providersList, providerError: null as unknown }),
            (providerError: unknown) => ({
              providersList: [] as ProviderConfig[],
              providerError,
            }),
          ),
          listAssignments().catch(() => []),
        ]);
        if (!active) return;
        const { providersList, providerError } = providersResult;
        if (providerError) {
          console.error("Failed to load providers for the model picker", providerError);
        }

        const chatAssignment = assignmentsList.find(
          (assignment) => assignment.feature_scope === "chat" && assignment.enabled,
        );
        const chatProviders = providersList.filter((p) => p.enabled && p.supports_chat);
        const allChatModels: Array<{
          providerId: string;
          providerName: string;
          providerType: string;
          supportsModelListing?: boolean;
          modelName: string;
          displayName: string;
          contextWindow?: number | null;
          contextWindowSource?: string | null;
          lastSeenAt?: string | null;
          supportedReasoningEfforts?: string[];
          reasoningCapabilitiesKnown?: boolean;
          reasoningToggleOnly?: boolean;
          reasoningAlwaysOn?: boolean;
        }> = [];

        await Promise.all(
          chatProviders.map(async (provider) => {
            try {
              const models = await listProviderModels(provider.id);
              const chatOnly = models.filter(
                (m) => m.model_kind === "chat" && m.is_available !== false,
              );
              if (active) {
                allChatModels.push(
                  ...chatOnly.map((m) =>
                    modelFromProvider(
                      provider.id,
                      m,
                      provider.display_name,
                      provider.provider_type,
                      provider.supports_model_listing,
                    ),
                  ),
                );
              }
            } catch (err) {
              console.error(`Failed to list models for provider ${provider.id}`, err);
            }
          }),
        );

        if (active) {
          const fallbackModels = chatProviders.flatMap((provider) => {
            const modelName = provider.default_chat_model?.trim();
            return modelName
              ? [
                  {
                    providerId: provider.id,
                    providerName: provider.display_name,
                    providerType: provider.provider_type,
                    supportsModelListing: provider.supports_model_listing,
                    modelName,
                    displayName: modelName,
                    contextWindow: null,
                    contextWindowSource: "provider_default",
                    lastSeenAt: null,
                    ...customProviderReasoningOptions(provider),
                  },
                ]
              : [];
          });
          if (chatAssignment?.model_name && chatAssignment.provider_config_id) {
            const assignedProvider = chatProviders.find(
              (provider) => provider.id === chatAssignment.provider_config_id,
            );
            fallbackModels.push({
              providerId: chatAssignment.provider_config_id,
              providerName: assignedProvider?.display_name ?? chatAssignment.provider_config_id,
              providerType: assignedProvider?.provider_type ?? "unknown",
              supportsModelListing: assignedProvider?.supports_model_listing ?? false,
              modelName: chatAssignment.model_name,
              displayName: chatAssignment.model_name,
              contextWindow: null,
              contextWindowSource: "assignment",
              lastSeenAt: null,
              ...customProviderReasoningOptions(assignedProvider),
            });
          }
          // Keep authoritative model discovery metadata (especially the
          // context window) when a provider default describes the same model.
          // The previous spread order let a null-metadata fallback overwrite
          // the discovered row and forced the composer to guess its limit.
          const merged = new Map<string, (typeof allChatModels)[number]>(
            fallbackModels.map((model) => [`${model.providerId}:${model.modelName}`, model]),
          );
          for (const model of allChatModels) {
            merged.set(`${model.providerId}:${model.modelName}`, model);
          }
          setAvailableModels([...merged.values()]);

          // A provider-level default is a real chat selection even when the
          // operator has not created a separate feature assignment. Previously
          // it appeared in the picker but was never selected, leaving a new
          // conversation without a model name or context-window denominator
          // until the user selected that same model again. Do not overwrite a
          // manual selection that happened while this async load was in flight.
          const preferredModel =
            chatAssignment?.model_name && chatAssignment.provider_config_id
              ? {
                  providerId: chatAssignment.provider_config_id,
                  modelName: chatAssignment.model_name,
                }
              : fallbackModels[0]
                ? {
                    providerId: fallbackModels[0].providerId,
                    modelName: fallbackModels[0].modelName,
                  }
                : null;
          if (preferredModel && modelSelectionVersionRef.current === 0) {
            setSelectedModelOverride((current) => current ?? preferredModel.modelName);
            setSelectedProviderOverride((current) => current ?? preferredModel.providerId);
          }

          // Render cached models immediately, then refresh incomplete metadata
          // for the active model in the background. This keeps slow provider
          // catalogs from delaying the composer or the rest of the model list.
          const preferredProvider = preferredModel
            ? chatProviders.find((provider) => provider.id === preferredModel.providerId)
            : undefined;
          const cachedPreferredModel = preferredModel
            ? allChatModels.find(
                (model) =>
                  model.providerId === preferredModel.providerId &&
                  model.modelName === preferredModel.modelName,
              )
            : undefined;
          if (
            preferredProvider?.supports_model_listing &&
            shouldRefreshModelMetadata(cachedPreferredModel)
          ) {
            void refreshProviderModels(preferredProvider.id)
              .then((refreshedModels) => {
                if (!active) return;
                const refreshedChatModels = refreshedModels
                  .filter((model) => model.model_kind === "chat" && model.is_available !== false)
                  .map((model) =>
                    modelFromProvider(
                      preferredProvider.id,
                      model,
                      preferredProvider.display_name,
                      preferredProvider.provider_type,
                      preferredProvider.supports_model_listing,
                    ),
                  );
                if (!refreshedChatModels.length) return;
                setAvailableModels((current) => {
                  const merged = new Map(
                    current.map((model) => [`${model.providerId}:${model.modelName}`, model]),
                  );
                  for (const model of refreshedChatModels) {
                    merged.set(`${model.providerId}:${model.modelName}`, model);
                  }
                  return [...merged.values()];
                });
              })
              .catch((refreshError) => {
                console.warn("Failed to refresh active model metadata", refreshError);
              });
          }
        }
      } catch (err) {
        console.error("Failed to load models", err);
      }
    };

    void fetchModelsAndAssignments();
    return () => {
      active = false;
    };
  }, [modelFromProvider]);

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

  const enqueueTurn = useCallback(
    async (
      nextQuery: string,
      steer = false,
      attachmentFileIds: string[] = [],
      regenerateMessageId?: string,
      clientRequestId?: string,
    ): Promise<boolean> => {
      const prompt = nextQuery.trim();
      const conversationId = getReadyConversationId();
      if ((!prompt && !attachmentFileIds.length && !regenerateMessageId) || !conversationId) {
        return false;
      }
      const requestId = clientRequestId ?? crypto.randomUUID();
      try {
        const response = await fetchWithSingle503Retry(`/deepspace/chats/${conversationId}/queue`, {
          method: "POST",
          body: JSON.stringify({
            message: prompt,
            client_request_id: requestId,
            regenerate_message_id: regenerateMessageId,
            thinking_enabled: thinkingEnabled,
            reasoning_effort: requestReasoningEffort,
            steer,
            attachment_file_ids: attachmentFileIds,
          }),
        });
        if (!response.ok) {
          throw new Error(
            `${await apiResponseError(response, "DeepSpace could not queue this message.")} Your draft is still available.`,
          );
        }
        const turn = (await response.json()) as {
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
        };
        const isStillSelected = getReadyConversationId() === conversationId;
        if (isStillSelected && activeConversationIdRef.current === conversationId) {
          setQueuedTurns((current) =>
            [
              ...current.filter((item) => item.clientRequestId !== turn.client_request_id),
              {
                clientRequestId: turn.client_request_id,
                regenerateMessageId: turn.regenerate_message_id ?? null,
                prompt: turn.prompt,
                priority: turn.priority,
                sequence: turn.sequence,
                status: turn.status,
              },
            ].sort(
              (left, right) =>
                Number(left.status === "failed") - Number(right.status === "failed") ||
                right.priority - left.priority ||
                left.sequence - right.sequence,
            ),
          );
        }
        if (isStillSelected && !regenerateMessageId) setQuery("");
        if (steer && isStillSelected) {
          void requestServerCancellation().catch(() => {
            toast.error(
              "The steering request was saved, but cancelling the active response failed.",
            );
          });
          cancelStream();
          reconnectToQueuedRun(conversationId, requestId);
        }
        return true;
      } catch (error) {
        toast.error(
          error instanceof Error
            ? error.message
            : "Unable to queue this message. Your draft is still available.",
        );
        return false;
      }
    },
    [
      cancelStream,
      getReadyConversationId,
      reconnectToQueuedRun,
      requestServerCancellation,
      thinkingEnabled,
      requestReasoningEffort,
    ],
  );

  useEffect(() => {
    const conversationId = getReadyConversationId();
    const requestId = queueState.activeRequestId;
    if (!conversationId || !requestId || state.isStreaming) return;
    if (
      resumedRunRef.current?.conversationId === conversationId &&
      resumedRunRef.current.requestId === requestId
    ) {
      return;
    }
    reconnectToQueuedRun(conversationId, requestId);
  }, [
    activeConversationId,
    queueState.activeRequestId,
    reconnectToQueuedRun,
    getReadyConversationId,
    state.currentConversationId,
    state.isStreaming,
  ]);

  useEffect(() => {
    const conversationId = getReadyConversationId();
    const hasWaitingTurn = queuedTurns.some((turn) => turn.status === "queued");
    if (
      !conversationId ||
      !hasWaitingTurn ||
      queueState.paused ||
      queueState.activeRequestId ||
      state.isStreaming
    ) {
      return;
    }

    // A queued turn has no worker behind it yet, so the browser only
    // watches the queue state. The claim is picked up by the effect above,
    // which attaches to a turn a worker has actually started.
    let cancelled = false;
    let timer: number | undefined;
    const refreshQueueState = async () => {
      await loadQueueState(conversationId);
      if (!cancelled) timer = window.setTimeout(refreshQueueState, 4_000);
    };
    timer = window.setTimeout(refreshQueueState, 2_000);

    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [
    activeConversationId,
    getReadyConversationId,
    loadQueueState,
    queueState.activeRequestId,
    queueState.paused,
    queuedTurns,
    state.currentConversationId,
    state.isStreaming,
  ]);

  const startQueuedTurnEdit = useCallback(
    (clientRequestId: string) => {
      if (editingQueuedTurn || queueAction) return;
      const turn = queuedTurns.find((item) => item.clientRequestId === clientRequestId);
      if (!turn || turn.status !== "queued") return;
      queueEditDraftRef.current = query;
      setQuery(turn.prompt);
      const edit = {
        clientRequestId: turn.clientRequestId,
        originalPrompt: turn.prompt,
      };
      editingQueuedTurnRef.current = edit;
      setEditingQueuedTurn(edit);
    },
    [editingQueuedTurn, query, queueAction, queuedTurns],
  );

  const cancelQueuedTurnEdit = useCallback(() => {
    if (queueAction) return;
    editingQueuedTurnRef.current = null;
    setEditingQueuedTurn(null);
    setQuery(queueEditDraftRef.current ?? "");
    queueEditDraftRef.current = null;
  }, [queueAction]);

  const saveQueuedTurnEdit = useCallback(
    async (clientRequestId: string, message: string): Promise<boolean> => {
      const conversationId = getReadyConversationId();
      const edit = editingQueuedTurn;
      const prompt = message.trim();
      if (
        !conversationId ||
        !edit ||
        edit.clientRequestId !== clientRequestId ||
        !prompt ||
        queueAction
      ) {
        return false;
      }

      queueEditSaveInProgressRef.current = true;
      setQueueAction(`edit:${clientRequestId}`);
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/queue/${encodeURIComponent(clientRequestId)}`,
          {
            method: "PATCH",
            body: JSON.stringify({ message: prompt, expected_prompt: edit.originalPrompt }),
          },
        )) as Response;
        if (!response.ok) {
          let messageFromServer = "Unable to update this queued prompt.";
          let errorCode: string | undefined;
          try {
            const payload = (await response.json()) as {
              error?: { code?: string; message?: string };
              detail?: { code?: string; message?: string } | string;
              code?: string;
              message?: string;
            };
            const detail = payload.detail;
            errorCode =
              (typeof detail === "object" ? detail.code : undefined) ??
              payload.error?.code ??
              payload.code;
            messageFromServer =
              (typeof detail === "string" ? detail : detail?.message) ??
              payload.error?.message ??
              payload.message ??
              messageFromServer;
          } catch {
            // Keep the actionable fallback when the server did not return JSON.
          }

          if (response.status === 409 || response.status === 404) {
            await loadQueuedTurns(conversationId);
            editingQueuedTurnRef.current = null;
            setEditingQueuedTurn(null);
            queueEditDraftRef.current = null;
            toast.error(
              errorCode === "QUEUE_TURN_EDIT_CONFLICT"
                ? "This prompt changed in another tab. Your text is still in the composer; reopen the latest queue item to apply it."
                : "This prompt already started or was removed. Your edited text is still in the composer.",
            );
            return false;
          }
          throw new Error(messageFromServer);
        }
        if (getReadyConversationId() !== conversationId) return true;

        const updated = (await response.json()) as {
          client_request_id: string;
          prompt: string;
        };
        if (activeConversationIdRef.current === conversationId) {
          setQueuedTurns((current) =>
            current.map((turn) =>
              turn.clientRequestId === updated.client_request_id
                ? { ...turn, prompt: updated.prompt }
                : turn,
            ),
          );
        }
        editingQueuedTurnRef.current = null;
        setEditingQueuedTurn(null);
        setQuery(queueEditDraftRef.current ?? "");
        queueEditDraftRef.current = null;
        toast.success("Queued prompt updated in the same position.");
        return true;
      } catch (error) {
        toast.error(
          error instanceof Error ? error.message : "Unable to update this queued prompt.",
        );
        return false;
      } finally {
        queueEditSaveInProgressRef.current = false;
        setQueueAction(null);
      }
    },
    [editingQueuedTurn, getReadyConversationId, loadQueuedTurns, queueAction],
  );

  const cancelQueuedTurn = useCallback(
    async (clientRequestId: string) => {
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/queued/${encodeURIComponent(clientRequestId)}/cancel`,
          { method: "POST" },
        )) as Response;
        if (!response.ok) throw new Error("Unable to cancel queued message");
        if (editingQueuedTurn?.clientRequestId === clientRequestId) {
          editingQueuedTurnRef.current = null;
          setEditingQueuedTurn(null);
          queueEditDraftRef.current = null;
        }
        setQueuedTurns((current) =>
          current.filter((turn) => turn.clientRequestId !== clientRequestId),
        );
      } catch {
        toast.error("Unable to remove the queued message.");
      }
    },
    [editingQueuedTurn],
  );

  const retryFailedTurn = useCallback(
    async (clientRequestId: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId || queueAction) return;
      const retryRequestId = crypto.randomUUID();
      setQueueAction(clientRequestId);
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/queue/${encodeURIComponent(clientRequestId)}/retry`,
          {
            method: "POST",
            body: JSON.stringify({ client_request_id: retryRequestId }),
          },
        )) as Response;
        if (!response.ok) {
          let message = "Unable to retry this prompt.";
          try {
            const payload = (await response.json()) as {
              detail?: { message?: string } | string;
              message?: string;
            };
            message =
              (typeof payload.detail === "string" ? payload.detail : payload.detail?.message) ??
              payload.message ??
              message;
          } catch {
            // Keep the actionable fallback if the server did not return JSON.
          }
          throw new Error(message);
        }
        if (getReadyConversationId() !== conversationId) return;
        const retry = (await response.json()) as {
          client_request_id?: string | null;
          status?: string;
        };
        const nextState = await loadQueueState(conversationId);
        await loadQueuedTurns(conversationId);
        const requestId = retry.client_request_id;
        if (
          requestId &&
          !nextState?.paused &&
          nextState?.activeRequestId === requestId &&
          !state.isStreaming
        ) {
          reconnectToQueuedRun(conversationId, requestId);
        } else if (requestId) {
          toast.success(
            nextState?.paused
              ? "Retry added. Resume the queue when you are ready."
              : nextState?.activeRequestId
                ? "Retry added to the queue. It will start when the active turn clears."
                : "Retry added to the queue. It will connect when a worker starts it.",
          );
        }
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "Unable to retry this prompt.");
      } finally {
        setQueueAction(null);
      }
    },
    [
      loadQueueState,
      loadQueuedTurns,
      getReadyConversationId,
      queueAction,
      reconnectToQueuedRun,
      state.isStreaming,
    ],
  );

  const resumeQueue = useCallback(async () => {
    const conversationId = getReadyConversationId();
    if (!conversationId || queueAction) return;
    setQueueAction("resume");
    try {
      const response = (await fetchWithAuth(`/deepspace/chats/${conversationId}/queue/resume`, {
        method: "POST",
      })) as Response;
      if (!response.ok) throw new Error("Unable to resume the queue.");
      const payload = (await response.json().catch(() => null)) as {
        paused?: boolean;
        active_request_id?: string | null;
        paused_at?: string | null;
      } | null;
      if (activeConversationIdRef.current === conversationId) {
        setQueueState({
          paused: Boolean(payload?.paused),
          failedRequestId: null,
          activeRequestId: payload?.active_request_id ?? null,
          pausedAt: payload?.paused_at ?? null,
        });
      }
      await loadQueueState(conversationId);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to resume the queue.");
    } finally {
      setQueueAction(null);
    }
  }, [getReadyConversationId, loadQueueState, queueAction]);

  const steerQueuedTurn = useCallback(
    async (clientRequestId: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId || queueAction) return;
      const activeRequestId = activeRequestIdRef.current;
      setQueueAction(clientRequestId);
      try {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/queue/${encodeURIComponent(clientRequestId)}/steer`,
          { method: "POST" },
        )) as Response;
        if (!response.ok) {
          throw new Error(await apiResponseError(response, "Unable to steer queued message."));
        }
        if (getReadyConversationId() !== conversationId) return;
        const turn = (await response.json()) as QueuedTurn & { client_request_id?: string };
        if (activeConversationIdRef.current === conversationId) {
          setQueuedTurns((current) =>
            current
              .map((item) =>
                item.clientRequestId === clientRequestId
                  ? { ...item, priority: turn.priority, status: turn.status }
                  : item,
              )
              .sort(
                (left, right) =>
                  Number(left.status === "failed") - Number(right.status === "failed") ||
                  right.priority - left.priority ||
                  left.sequence - right.sequence,
              ),
          );
        }
        const cancellation = activeRequestId
          ? await requestServerCancellation(activeRequestId)
          : null;
        if (cancellation && !cancellation.ok) {
          toast.error(
            "Moved this prompt to the front, but could not stop the current response. It will run when that response finishes.",
          );
        } else {
          cancelStream();
        }
        const [nextState] = await Promise.all([
          loadQueueState(conversationId),
          loadQueuedTurns(conversationId),
        ]);
        // Only a turn a worker has claimed is attached to. The steered turn
        // is still queued at this point, and connecting to it would show a
        // stream that never produces an answer. The claim is picked up by
        // the queue-state effect above.
        const nextActiveId = nextState?.activeRequestId;
        if (nextActiveId) {
          queueReconnectRef.current = null;
          reconnectToQueuedRun(conversationId, nextActiveId);
        }
      } catch (error) {
        if (getReadyConversationId() === conversationId) {
          await Promise.all([loadQueueState(conversationId), loadQueuedTurns(conversationId)]);
        }
        toast.error(error instanceof Error ? error.message : "Unable to steer the queued message.");
      } finally {
        setQueueAction(null);
      }
    },
    [
      cancelStream,
      loadQueueState,
      loadQueuedTurns,
      getReadyConversationId,
      queueAction,
      reconnectToQueuedRun,
      requestServerCancellation,
    ],
  );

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

  const startNewChat = useCallback(async () => {
    queueReconnectRef.current = null;
    detachStream();
    streamConversationIdRef.current = null;
    activeRequestIdRef.current = null;
    setActiveRequestId(null);
    editingQueuedTurnRef.current = null;
    setEditingQueuedTurn(null);
    queueEditDraftRef.current = null;
    setQuery("");
    pendingHistorySyncRef.current = false;
    dispatch({ type: "reset_thread" });
    if (!onNewNote) return;
    setCreatingNewChat(true);
    try {
      await onNewNote();
    } finally {
      setCreatingNewChat(false);
    }
  }, [detachStream, onNewNote]);

  const stopStreaming = useCallback(() => {
    if (stopRequestInFlightRef.current || isStopping) return;
    stopRequestInFlightRef.current = true;
    setIsStopping(true);
    void (async () => {
      try {
        const response = await requestServerCancellation();
        if (!response) {
          throw new Error("DeepSpace could not identify the active run to stop.");
        }
        if (!response.ok) {
          throw new Error(await apiResponseError(response, "DeepSpace could not stop this run."));
        }
        // Keep the reader briefly so a normal worker can publish its durable
        // terminal event. If the worker or SSE connection has failed after
        // acknowledging Stop, finish the local activity and reconcile history
        // instead of leaving the browser in a permanent "Working" state.
        clearStopReconciliationTimer();
        stopReconciliationTimerRef.current = window.setTimeout(() => {
          stopReconciliationTimerRef.current = null;
          pendingHistorySyncRef.current = true;
          cancelStream();
        }, STOP_RECONCILIATION_GRACE_MS);
      } catch (error) {
        setIsStopping(false);
        toast.error(
          error instanceof Error
            ? error.message
            : "DeepSpace could not confirm that this run stopped.",
        );
      } finally {
        stopRequestInFlightRef.current = false;
      }
    })();
  }, [cancelStream, clearStopReconciliationTimer, isStopping, requestServerCancellation]);

  const handleRegenerate = useCallback(
    async (messageId: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) return;

      const requestId = crypto.randomUUID();
      const queued = await enqueueTurn("", false, [], messageId, requestId);
      if (!queued || getReadyConversationId() !== conversationId) return;
      await Promise.all([loadQueueState(conversationId), loadQueuedTurns(conversationId)]);
    },
    [getReadyConversationId, enqueueTurn, loadQueueState, loadQueuedTurns],
  );

  const handleSaveEdit = useCallback(
    async (messageId: string, content: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) {
        toast.error("This conversation is not ready yet.");
        return;
      }
      if (state.isStreaming) {
        toast.error("Stop the current response before editing and resubmitting.");
        return;
      }
      const trimmed = content.trim();
      if (!trimmed) {
        toast.error("Message cannot be empty.");
        return;
      }

      dispatch({ type: "cancel_edit", messageId });
      // Keep the edited prompt in its original timeline position immediately.
      // The API still validates that this is the latest editable user turn;
      // using the clicked id prevents an edit from silently jumping to a
      // different turn when history contains multiple message versions.
      dispatch({
        type: "update_message",
        messageId,
        data: {
          content: trimmed,
          rawContent: trimmed,
          draftContent: null,
          isEditing: false,
        },
      });
      const currentMessages = messagesRef.current;
      const userIdx = currentMessages.findIndex((item) => item.id === messageId);
      const pairedAssistant =
        userIdx >= 0
          ? currentMessages.slice(userIdx + 1).find((item) => item.role === "assistant")
          : undefined;
      if (pairedAssistant) {
        dispatch({
          type: "update_message",
          messageId: pairedAssistant.id,
          data: {
            status: "streaming",
            content: "",
            rawContent: "",
            thinkingContent: "",
            timeline: [],
          },
        });
      }
      pendingHistorySyncRef.current = true;

      try {
        await startScopedStream({
          endpoint: `/deepspace/chats/${conversationId}/messages/${messageId}/edit-and-regenerate/stream`,
          body: {
            client_request_id: crypto.randomUUID(),
            content: trimmed,
            thinking_enabled: thinkingEnabled,
            reasoning_effort: requestReasoningEffort,
          },
        });
      } catch (error) {
        toast.error(
          error instanceof Error ? error.message : "Could not save and regenerate this message.",
        );
      }
    },
    [
      getReadyConversationId,
      state.isStreaming,
      startScopedStream,
      thinkingEnabled,
      requestReasoningEffort,
    ],
  );

  const handleActivateVersion = useCallback(async (messageId: string, versionId: string) => {
    const conversationId = selectedConversationIdRef.current;
    if (!conversationId || currentConversationIdRef.current !== conversationId) {
      return;
    }
    const message = messagesRef.current.find((item) => item.id === messageId);
    const version = message?.versions?.find((item) => item.id === versionId);
    if (!message || message.status === "streaming" || !version) return;
    if (message.activeVersionId === versionId) return;

    // Render from the immutable version already in history immediately. Keep
    // the ref in sync before the next click can arrive so rapid arrow presses
    // resolve from the latest optimistic selection rather than stale React
    // state. The serialized PATCHes below persist each press in its order.
    const optimisticState = deepSpaceThreadReducer(
      { ...initialDeepSpaceThreadState, messages: messagesRef.current },
      { type: "activate_version", messageId, version },
    );
    messagesRef.current = optimisticState.messages;
    dispatch({ type: "activate_version", messageId, version });

    const queueKey = JSON.stringify([conversationId, messageId]);
    const sequence = (versionActivationSequenceRef.current.get(queueKey) ?? 0) + 1;
    versionActivationSequenceRef.current.set(queueKey, sequence);
    const previousOperation = versionActivationQueuesRef.current.get(queueKey);
    const operation = (previousOperation ?? Promise.resolve())
      .catch(() => undefined)
      .then(async () => {
        const response = (await fetchWithAuth(
          `/deepspace/chats/${conversationId}/messages/${messageId}/versions/${versionId}/activate`,
          { method: "PATCH" },
        )) as Response;
        if (!response.ok) throw new Error("Version activation failed");
        const updatedMessage = (await response.json()) as {
          versions?: DeepSpaceHistoryMessage["versions"];
        };
        const savedVersion = updatedMessage.versions?.find((item) => item.id === versionId);
        if (!savedVersion) throw new Error("The selected version was not returned");
        return savedVersion;
      });
    versionActivationQueuesRef.current.set(queueKey, operation);

    try {
      const savedVersion = await operation;
      if (
        versionActivationSequenceRef.current.get(queueKey) === sequence &&
        selectedConversationIdRef.current === conversationId &&
        currentConversationIdRef.current === conversationId
      ) {
        dispatch({ type: "activate_version", messageId, version: savedVersion });
      }
    } catch {
      if (
        versionActivationSequenceRef.current.get(queueKey) === sequence &&
        selectedConversationIdRef.current === conversationId &&
        currentConversationIdRef.current === conversationId
      ) {
        toast.error("Could not save that response version. Restoring the saved version.");
        void loadConversationRef.current(conversationId);
      }
    } finally {
      if (versionActivationQueuesRef.current.get(queueKey) === operation) {
        versionActivationQueuesRef.current.delete(queueKey);
      }
      if (versionActivationSequenceRef.current.get(queueKey) === sequence) {
        versionActivationSequenceRef.current.delete(queueKey);
      }
    }
  }, []);

  const [revertTargetMessageId, setRevertTargetMessageId] = useState<string | null>(null);
  const [handoffModalOpen, setHandoffModalOpen] = useState(false);
  const [reviewComments, setReviewComments] = useState<LineReviewComment[]>([]);

  const handleAddReviewComment = useCallback((comment: Omit<LineReviewComment, "id">) => {
    setReviewComments((prev) => [
      ...prev,
      {
        ...comment,
        id:
          typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
            ? crypto.randomUUID()
            : `${Date.now()}-${prev.length}`,
      },
    ]);
  }, []);
  const [recoveryClaim, setRecoveryClaim] = useState<ExecutionClaimCheckpoint | null>(null);

  useEffect(() => {
    const convId = state.currentConversationId;
    if (!convId || (activeConversationId && convId !== activeConversationId) || state.isStreaming) {
      return;
    }
    let active = true;
    void getRecoveryState(convId)
      .then((res) => {
        if (!active) return;
        setRecoveryClaim(res.resumable ? res.claim : null);
      })
      .catch(() => {
        if (!active) return;
        setRecoveryClaim(null);
      });
    return () => {
      active = false;
    };
  }, [activeConversationId, state.currentConversationId, state.isStreaming]);

  const handleResumeCheckpoint = useCallback(() => {
    const convId = getReadyConversationId() ?? activeConversationId ?? state.currentConversationId;
    if (!convId || state.isStreaming) return;
    setRecoveryClaim(null);
    pendingHistorySyncRef.current = true;
    void startScopedStream({
      endpoint: "/deepspace/chats/stream",
      body: {
        message: "",
        conversation_id: convId,
        resume_from_checkpoint: true,
        thinking_enabled: thinkingEnabled,
        reasoning_effort: requestReasoningEffort,
      },
    });
  }, [
    activeConversationId,
    getReadyConversationId,
    requestReasoningEffort,
    startScopedStream,
    state.currentConversationId,
    state.isStreaming,
    thinkingEnabled,
  ]);

  const handleDismissCheckpoint = useCallback(() => {
    const convId = activeConversationId ?? state.currentConversationId;
    setRecoveryClaim(null);
    if (convId) {
      void dismissRecoveryState(convId);
    }
  }, [activeConversationId, state.currentConversationId]);

  const handleFork = useCallback(
    async (messageId: string) => {
      const conversationId = getReadyConversationId();
      if (!conversationId) return;
      try {
        const forked = await forkConversation(conversationId, {
          messageId,
          copyFiles: true,
        });
        onConversationForked?.(forked);
        toast.success("Fork created from this response.");
      } catch (error) {
        toast.error(error instanceof Error ? error.message : "The conversation fork failed.");
      }
    },
    [getReadyConversationId, onConversationForked],
  );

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
    import("../_lib/deepspace-stream").DeepSpacePreviewRequest | null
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
    (preview: Omit<import("../_lib/deepspace-stream").DeepSpacePreviewRequest, "seq">) => {
      setSidePanelOpen(true);
      setRequestedPreview({ ...preview, seq: Date.now() });
    },
    [setSidePanelOpen],
  );

  const openArtifactFromChip = useCallback(
    async (artifact: import("../_lib/deepspace-stream").DeepSpaceMediaArtifact) => {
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
  const latestMetricsAssistant = [...state.messages]
    .reverse()
    .find(
      (msg) =>
        msg.role === "assistant" &&
        (msg.metrics?.contextUsedTokens != null ||
          msg.metrics?.requestInputTokens != null ||
          msg.metrics?.sessionTotalTokens != null ||
          msg.metrics?.providerUsage?.usage_source === "provider"),
    );
  const metricsSource =
    latestAssistant?.metrics?.contextUsedTokens != null ||
    latestAssistant?.metrics?.requestInputTokens != null ||
    latestAssistant?.metrics?.providerUsage?.usage_source === "provider"
      ? latestAssistant
      : (latestMetricsAssistant ?? latestAssistant);
  const rawContextUsed = metricsSource?.metrics?.contextUsedTokens ?? null;
  const fallbackRequestInput = metricsSource?.metrics?.requestInputTokens ?? null;
  const contextUsedTokens =
    rawContextUsed !== null && rawContextUsed > 0
      ? rawContextUsed
      : fallbackRequestInput !== null && fallbackRequestInput > 0
        ? fallbackRequestInput
        : rawContextUsed;
  // Show the request budget live: while typing, include the unsent prompt; while
  // streaming, include the assistant tokens arriving in the current turn. The
  // persisted backend metric remains the exact serialized request estimate.
  const draftTokens = query.trim() ? query.trim().split(/\s+/).length : 0;
  // The provider tokenizer and exact usage are not available in the browser
  // until generation finishes. During streaming, count both answer and
  // reasoning chunks with the same conservative character estimate family as
  // the server. Keep the larger cumulative value once server metrics arrive
  // so intermediate rounds cannot regress or double-count the display.
  const streamedOutputTokens = estimateLiveOutputTokens({
    rawContent: latestAssistant?.rawContent,
    content: latestAssistant?.content,
    thinkingContent: latestAssistant?.thinkingContent,
    toolInputStreams: latestAssistant?.timeline
      ?.map((step) => step.toolInputStream)
      .filter((chunk): chunk is string => Boolean(chunk)),
  });
  const requestOutputTokens = mergeOutputTokenEstimate(
    latestAssistant?.metrics?.requestOutputTokens,
    streamedOutputTokens,
  );
  const visibleOutputTokens = latestAssistant?.content
    ? Math.ceil(latestAssistant.content.length / 4)
    : 0;
  const firstGeneratedActivity = latestAssistant?.timeline?.find(
    (step) => step.type === "thinking" || Boolean(step.toolInputStream),
  );
  const startedAtMs = firstGeneratedActivity?.startedAt
    ? parseTimestampMs(firstGeneratedActivity.startedAt)
    : latestAssistant?.createdAt
      ? parseTimestampMs(latestAssistant.createdAt)
      : NaN;
  const liveTokensPerSecond = state.isStreaming
    ? calculateLiveTokensPerSecond(
        streamedOutputTokens,
        Number.isFinite(startedAtMs) ? startedAtMs : null,
        liveMetricsNow,
      )
    : null;
  const liveContextUsedTokens =
    contextUsedTokens === null
      ? draftTokens || null
      : contextUsedTokens + (state.isStreaming ? 0 : draftTokens);
  const userVisibleInputTokens = latestAssistant?.metrics?.userVisibleInputTokens ?? 0;
  const userVisibleOutputTokens = latestAssistant?.metrics?.userVisibleOutputTokens ?? 0;
  const conversationVisibleTokens = latestAssistant?.metrics?.conversationVisibleTokens ?? 0;
  const verifiedClientContextLimit = (modelName: string | null): number | null => {
    const raw = (modelName ?? "").trim();
    const stripped = raw.includes("/") ? raw.split("/", 2)[1] : raw;
    const normalized = stripped.toLowerCase().replace(/[^a-z0-9]/g, "");
    if (!normalized) return null;
    if (
      normalized.includes("nemotron3ultra") ||
      normalized.includes("nemotron3super") ||
      normalized.includes("nemotron35super") ||
      normalized.startsWith("nemotron4")
    ) {
      return 1_048_576;
    }
    if (normalized.includes("nemotron35lightning")) {
      return 262_144;
    }
    if (
      normalized.includes("nemotron3nano") ||
      normalized.includes("nemotronnano") ||
      normalized.includes("nemotron")
    ) {
      return 256_000;
    }
    if (normalized.startsWith("minimaxm3")) return 262_144;
    if (normalized.startsWith("minimaxm2")) return 204_800;
    if (normalized.startsWith("qwen3coder480b") || normalized.startsWith("qwen25coder")) {
      return 256_000;
    }
    if (normalized.startsWith("qwen3") || normalized.startsWith("qwen25")) return 128_000;
    if (normalized.startsWith("deepseekflash") || normalized.startsWith("deepseekv4")) {
      return 1_048_576;
    }
    if (normalized.startsWith("deepseekr1") || normalized.startsWith("deepseekv3")) {
      return 64_000;
    }
    if (
      normalized.startsWith("gemini25") ||
      normalized.startsWith("gemini3") ||
      normalized.startsWith("gemini4")
    ) {
      return 1_048_576;
    }
    if (normalized.startsWith("gemma3") || normalized.startsWith("gemma4")) return 128_000;
    if (normalized.startsWith("claude")) return 200_000;
    if (normalized.startsWith("gpt5") || normalized.startsWith("gpt6")) return 256_000;
    if (normalized.startsWith("gpt4")) return 128_000;
    if (normalized.startsWith("o1") || normalized.startsWith("o3") || normalized.startsWith("o4")) {
      return 200_000;
    }
    if (normalized.startsWith("llama4")) return 256_000;
    if (normalized.startsWith("llama3")) return 128_000;
    if (normalized.startsWith("kimik2")) return 256_000;
    return null;
  };
  const contextLimit =
    selectedModel?.contextWindow ??
    latestAssistant?.metrics?.contextLimit ??
    state.lastContextLimit ??
    verifiedClientContextLimit(effectiveModelName);
  const contextRemainingTokens = metricsSource?.metrics?.contextRemainingTokens ?? null;
  const safeRemainingTokens = metricsSource?.metrics?.safeRemainingTokens ?? null;
  const sessionInputTokens = metricsSource?.metrics?.sessionInputTokens ?? null;
  const sessionOutputTokens = metricsSource?.metrics?.sessionOutputTokens ?? null;
  const sessionTotalTokens = metricsSource?.metrics?.sessionTotalTokens ?? null;
  const requestInputTokens = metricsSource?.metrics?.requestInputTokens ?? contextUsedTokens;
  const reservedOutputTokens = metricsSource?.metrics?.reservedOutputTokens ?? null;
  const maxOutputTokens = metricsSource?.metrics?.maxOutputTokens ?? null;
  const sessionOutputBaseline = Math.max(
    0,
    (sessionOutputTokens ?? 0) - (latestAssistant?.metrics?.requestOutputTokens ?? 0),
  );
  const liveSessionOutputTokens =
    sessionOutputTokens === null
      ? null
      : Math.max(sessionOutputTokens, sessionOutputBaseline + requestOutputTokens);
  const liveSessionTotalTokens =
    sessionTotalTokens === null
      ? null
      : Math.max(sessionTotalTokens, (sessionInputTokens ?? 0) + (liveSessionOutputTokens ?? 0));
  const liveSafeRemainingTokens =
    contextLimit && liveContextUsedTokens !== null
      ? Math.max(
          0,
          contextLimit - liveContextUsedTokens - (reservedOutputTokens ?? maxOutputTokens ?? 0),
        )
      : safeRemainingTokens;
  const rawContextStatus = latestAssistant?.metrics?.contextStatus ?? null;
  const contextCompacted = latestAssistant?.metrics?.contextCompacted ?? false;
  const contextStatus = (() => {
    if (contextLimit && contextLimit > 0 && (!rawContextStatus || rawContextStatus === "unknown")) {
      if (contextCompacted) return "compacted";
      const ratio = (liveContextUsedTokens ?? 0) / contextLimit;
      if (ratio >= 0.95) return "emergency";
      if (ratio >= 0.85) return "auto_compact";
      if (ratio >= 0.75) return "compact_soon";
      if (ratio >= 0.6) return "watch";
      return "normal";
    }
    return rawContextStatus;
  })();
  const contextEpoch = latestAssistant?.metrics?.contextEpoch ?? null;
  const contextEpochReason = latestAssistant?.metrics?.contextEpochReason ?? null;
  const contextSourceUpdates = latestAssistant?.metrics?.contextSourceUpdates ?? [];
  const promptCacheStatus = latestAssistant?.metrics?.promptCacheStatus ?? null;
  const systemContextTokens = latestAssistant?.metrics?.systemContextTokens ?? null;
  const toolSchemaTokens = latestAssistant?.metrics?.toolSchemaTokens ?? null;
  const toolResultTokens = latestAssistant?.metrics?.toolResultTokens ?? null;
  const toolCallRequired = latestAssistant?.metrics?.toolCallRequired ?? null;
  const toolCallingSupported = latestAssistant?.metrics?.toolCallingSupported ?? null;
  const toolRequirementSatisfied = latestAssistant?.metrics?.toolRequirementSatisfied ?? null;
  const toolCallRecoveryRetries = latestAssistant?.metrics?.toolCallRecoveryRetries ?? null;
  const toolSchemaNames = latestAssistant?.metrics?.toolSchemaNames ?? [];
  const toolChoiceHistory = latestAssistant?.metrics?.toolChoiceHistory ?? [];
  const adaptiveHistoryBudgetTokens = latestAssistant?.metrics?.adaptiveHistoryBudgetTokens ?? null;
  const adaptiveToolResultBudgetTokens =
    latestAssistant?.metrics?.adaptiveToolResultBudgetTokens ?? null;
  const uncachedInputTokens = latestAssistant?.metrics?.uncachedInputTokens ?? null;
  const providerUsage = latestAssistant?.metrics?.providerUsage ?? null;
  const providerUsageScope = latestAssistant?.metrics?.providerUsageScope ?? null;
  const providerUsageRoundCount = latestAssistant?.metrics?.providerUsageRoundCount ?? null;
  const providerTurnUsage = latestAssistant?.metrics?.providerTurnUsage ?? null;
  const sessionStats = useMemo(() => {
    let userMessageCount = 0;
    let assistantMessageCount = 0;
    let reasoningTokens = 0;
    let cacheReadTokens = 0;
    let cacheWriteTokens = 0;
    let totalCostUsd = 0;
    for (const msg of state.messages) {
      if (msg.role === "user") userMessageCount += 1;
      if (msg.role === "assistant") {
        assistantMessageCount += 1;
        const turn = msg.metrics?.providerTurnUsage;
        const round = msg.metrics?.providerUsage;
        reasoningTokens += Number(turn?.reasoning_tokens ?? round?.reasoning_tokens ?? 0) || 0;
        cacheReadTokens +=
          Number(turn?.cached_input_tokens ?? round?.cached_input_tokens ?? 0) || 0;
        cacheWriteTokens +=
          Number(turn?.cache_write_input_tokens ?? round?.cache_write_input_tokens ?? 0) || 0;
        totalCostUsd += Number(turn?.cost_usd ?? round?.cost_usd ?? 0) || 0;
      }
    }
    const firstMsg = state.messages[0];
    const lastMsg = state.messages[state.messages.length - 1];
    return {
      providerName: selectedModel?.providerName ?? latestAssistant?.metrics?.providerType ?? null,
      modelName: effectiveModelName ?? selectedModel?.modelName ?? null,
      messageCount: state.messages.length,
      userMessageCount,
      assistantMessageCount,
      reasoningTokens,
      cacheReadTokens,
      cacheWriteTokens,
      totalCostUsd,
      sessionCreatedAt: firstMsg?.createdAt ?? null,
      lastActivityAt: lastMsg?.createdAt ?? null,
    };
  }, [
    effectiveModelName,
    latestAssistant?.metrics?.providerType,
    selectedModel?.modelName,
    selectedModel?.providerName,
    state.messages,
  ]);
  const requestInputTokensSource = latestAssistant?.metrics?.requestInputTokensSource ?? null;
  const requestOutputTokensSource = latestAssistant?.metrics?.requestOutputTokensSource ?? null;
  const tokenCategorySource = latestAssistant?.metrics?.tokenCategorySource ?? null;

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
