"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { AnimatePresence, motion } from "framer-motion";
import { useMemo } from "react";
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
import { parseTimestampMs } from "../../_lib/deepspace-thread";
import {} from "../../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../../_lib/api/queue-api";
import type { ReasoningEffort } from "../../_lib/streaming/reasoning-options";
import type {} from "../../_lib/streaming/deepspace-stream";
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
import {} from "../../_lib/workspace/workspace-panel-api";
import { normalizeWorkspaceFilePath } from "../../_lib/workspace/workspace-wrap-files";
import {} from "../../_lib/api/agent-mode-api";
import type { AgentMode } from "../../_lib/api/agent-mode-api";
import {} from "../../_lib/workspace/workspace-api";
import type { Workspace } from "../../_lib/workspace/workspace-api";
import DeepSpaceScrollTracker from "../workspace/DeepSpaceScrollTracker";
import {} from "../workspace/DeepSpaceOperationalSummary";
import DeepSpaceGoalBar from "../workspace/DeepSpaceGoalBar";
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

import type { useChatClientSetup } from "./useChatClientSetup";

export function useChatContextMetrics(input: {
  state: ReturnType<typeof useChatClientSetup>["state"];
  latestAssistant:
    | ReturnType<typeof useChatClientSetup>["state"]["messages"][number]
    | null
    | undefined;
  query: string;
  selectedModel: ReturnType<typeof useChatClientSetup>["selectedModel"];
  effectiveModelName: string | null;
  liveMetricsNow: number;
}) {
  const { state, latestAssistant, query, selectedModel, effectiveModelName, liveMetricsNow } =
    input;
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

  return {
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
  };
}
