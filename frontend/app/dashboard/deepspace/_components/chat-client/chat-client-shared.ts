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
  listProviders,
  listProviderModels,
  refreshProviderModels,
  getModelReasoningCapabilities,
  listAssignments,
  createAssignment,
  updateAssignment,
} from "@/lib/domain/providers-api";
import type { ProviderConfig, ModelReasoningCapabilities } from "@/lib/domain/providers-api";

import { useDeepSpaceStream } from "../../_hooks/useDeepSpaceStream";
import { useDeepSpaceThreadAutoFollow } from "../../_hooks/useDeepSpaceThreadAutoFollow";
import {
  findPendingApprovalPrompt,
  findPendingUserQuestion,
  findPendingUserQuestionPrompt,
  initialDeepSpaceThreadState,
  deepSpaceThreadReducer,
  parseTimestampMs,
} from "../../_lib/deepspace-thread";
import {
  isValidReasoningEffort,
  normalizeReasoningEffortForModel,
  shouldRefreshModelMetadata,
} from "../../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../../_lib/api/queue-api";
import type { ReasoningEffort } from "../../_lib/streaming/reasoning-options";
import type {
  AgentStep,
  DeepSpaceHistoryMessage,
  DeepSpaceHistoryVersion,
  DeepSpaceStreamEvent,
  StructuredBlock,
} from "../../_lib/streaming/deepspace-stream";
import type {
  GalleryAssetRef,
  GalleryAssetRetention,
} from "../../../query/_components/blocks/GalleryBlock";
import {
  calculateLiveTokensPerSecond,
  estimateLiveOutputTokens,
  mergeOutputTokenEstimate,
} from "../../_lib/streaming/live-token-metrics";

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
import {
  DeepSpaceOperationalSummaryContent,
  type OperationalSummary,
} from "../workspace/DeepSpaceOperationalSummary";
import DeepSpaceGoalBar, {
  firstRealConversationId,
  isRealConversationId,
} from "../workspace/DeepSpaceGoalBar";
import { forkConversation } from "../../_lib/api/conversation-api";
import DeepSpaceRevertModal from "../cards/DeepSpaceRevertModal";
import DeepSpaceHandoffModal from "../cards/DeepSpaceHandoffModal";
import {
  formatReviewCommentsPrompt,
  type LineReviewComment,
} from "../../_lib/modules/review-comments";
import {
  dismissRecoveryState,
  getRecoveryState,
  type ExecutionClaimCheckpoint,
} from "../../_lib/api/recovery-api";

// Deep links name a conversation with this query parameter. The DeepSpace
// page reads the same name when it opens a conversation from a link.

export const CONVERSATION_LINK_PARAM = "note";
export const COPY_LINK_FEEDBACK_MS = 2_500;
export const SCROLL_TO_LATEST_SHOW_THRESHOLD_PX = 240;
export const SCROLL_TO_LATEST_HIDE_THRESHOLD_PX = 60;

export type LinkCopyStatus = "idle" | "copied" | "selected";

export function buildConversationLink(pathname: string, conversationId: string): string {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const params = new URLSearchParams();
  params.set(CONVERSATION_LINK_PARAM, conversationId);
  return `${origin}${pathname}?${params.toString()}`;
}

// `usePathname` returns null when the chat renders outside the App Router.
export function resolveConversationPath(pathname: string | null): string {
  if (pathname) return pathname;
  return typeof window === "undefined" ? "" : window.location.pathname;
}

export async function writeConversationLinkToClipboard(url: string): Promise<boolean> {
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
export function selectConversationLinkForManualCopy(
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

export function customProviderReasoningOptions(provider: ProviderConfig | undefined) {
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
export const STOP_RECONCILIATION_GRACE_MS = 1_500;

export function readPartialJsonStringValue(input: string, key: string): string | null {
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

export function readWritePreview(
  input: string,
): { markdown: string; mode: "replace" | "append" } | null {
  const markdown = readPartialJsonStringValue(input, "markdown");
  if (markdown === null) return null;
  return {
    markdown,
    mode: readPartialJsonStringValue(input, "mode") === "append" ? "append" : "replace",
  };
}
export interface DeepSpaceChatClientProps {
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

export type QueuedTurn = {
  clientRequestId: string;
  regenerateMessageId?: string | null;
  prompt: string;
  priority: number;
  sequence: number;
  status: "queued" | "running" | "cancelling" | "awaiting_user" | "awaiting_approval" | "failed";
};

export type EditingQueuedTurn = {
  clientRequestId: string;
  originalPrompt: string;
};

export type QueueState = {
  paused: boolean;
  failedRequestId: string | null;
  activeRequestId: string | null;
  pausedAt: string | null;
};

export type ProviderOperationalSummary = OperationalSummary["providers"][number];

export function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

export function isFailureRate(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1;
}

export function isLatency(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value) && value >= 0);
}

export function normalizedPercentiles(
  sampleSize: number,
  p50: number | null,
  p95: number | null,
): Pick<OperationalSummary, "p50_latency_ms" | "p95_latency_ms"> {
  if (sampleSize === 0 || p50 === null || p95 === null || p95 < p50) {
    return { p50_latency_ms: null, p95_latency_ms: null };
  }
  return { p50_latency_ms: p50, p95_latency_ms: p95 };
}

export function isProviderOperationalSummary(value: unknown): value is ProviderOperationalSummary {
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

export function parseOperationalSummary(value: unknown): OperationalSummary | null {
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

export const EMPTY_PROMPTS = [
  "Help me think through this idea clearly.",
  "Draft a concise message I can send to my team.",
  "Turn these rough thoughts into a cleaner note.",
  "Explain this topic simply, then improve the wording.",
];
