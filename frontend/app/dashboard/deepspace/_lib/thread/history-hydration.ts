import {
  createClientMessageId,
  estimateTokens,
  parseTimestampMs,
  type AgentPhase,
  type AgentStep,
  type ConversationCompactionState,
  type DeepSpaceHistoryMessage,
  type DeepSpaceHistoryVersion,
  type DeepSpaceMediaArtifact,
  type DeepSpaceMessage,
  type DeepSpaceStreamEvent,
  type DeepSpaceWorkspaceFile,
  type DurableMissionRuntimeState,
  type MessageMetrics,
  type MissionCanvasEvent,
  type MissionCanvasState,
  type MissionLaneEvent,
  type MissionLaneStatus,
  type MissionLaneVisual,
  type MissionRuntimeState,
  type StructuredAnswerShape,
  type StructuredBlock,
  type SubagentActivityTimeline,
  type TimelineStep,
} from "../streaming/deepspace-stream";
import { normalizeMarkdown } from "../modules/markdown";
import { TOOL_LABELS } from "../modules/constants";
import {
  computeStepDurationMs,
  finalizeAgentStep,
  finalizeTimelineSteps,
  isToolOutputFailure,
  nowIso,
} from "./step-timing";
import { normalizeWorkspaceFiles } from "./workspace-files";
import { readConversationCompactionState, readMissionRuntimeState } from "./mission-runtime";
import {
  finalizeSubagentTimelines,
  isWaitingSubagentTool,
  mapEventToTimelineStep,
  normalizeHistorySubagentTimelines,
  normalizeSubagentStatus,
  upsertTimelineStep,
} from "./timeline-steps";
import {
  appendStreamingText,
  extractThinking,
  getAgentStepIdentity,
  mergeUniqueBlocks,
  normalizeHistoryAgentStep,
  normalizeHistoryAgentSteps,
  normalizeIncomingBlock,
  readContextLimit,
  readModelName,
  readPositiveInteger,
  readProviderType,
} from "./history-normalization";
import { compactAgentSteps, deriveDiffStatsForTool, parseServerDiff } from "./diff-stats";
import {
  findPendingUserQuestion,
  type PendingUserQuestionPrompt,
  extractStructuredQuestions,
} from "./thread-types";

export function rehydrateMetricsFromHistory(
  metadata: Record<string, unknown>,
  createdAt: string,
): MessageMetrics | undefined {
  // Restore persisted timing and provider-reported usage so response metrics
  // remain accurate after a history reload.
  const rawTimeline = metadata.latency_timeline;
  const timeline: MessageMetrics["latencyTimeline"] = (
    Array.isArray(rawTimeline) ? rawTimeline : []
  )
    .filter(
      (entry): entry is { label: string; atMs: number; detail?: string } =>
        entry !== null &&
        typeof entry === "object" &&
        typeof (entry as Record<string, unknown>).label === "string" &&
        typeof (entry as { atMs?: unknown }).atMs === "number",
    )
    .map((entry) => ({
      label: entry.label,
      atMs: entry.atMs,
      ...(typeof entry.detail === "string" ? { detail: entry.detail } : {}),
    }));
  const provider =
    metadata.provider && typeof metadata.provider === "object"
      ? (metadata.provider as Record<string, unknown>)
      : null;
  const contextLimit =
    typeof metadata.context_limit === "number"
      ? (metadata.context_limit as number)
      : typeof provider?.context_window === "number"
        ? (provider.context_window as number)
        : undefined;
  const readNumber = (key: string): number | undefined =>
    typeof metadata[key] === "number" && Number.isFinite(metadata[key] as number)
      ? (metadata[key] as number)
      : undefined;
  const contextUsedTokens = readNumber("context_used_tokens");
  const contextRemainingTokens = readNumber("context_remaining_tokens");
  const contextUsage = readNumber("context_usage");
  const sessionInputTokens = readNumber("session_input_tokens");
  const sessionOutputTokens = readNumber("session_output_tokens");
  const sessionTotalTokens = readNumber("session_total_tokens");
  const requestInputTokens = readNumber("request_input_tokens");
  const requestOutputTokens = readNumber("request_output_tokens");
  const requestInputTokensSource =
    typeof metadata.request_input_tokens_source === "string"
      ? metadata.request_input_tokens_source
      : undefined;
  const requestOutputTokensSource =
    typeof metadata.request_output_tokens_source === "string"
      ? metadata.request_output_tokens_source
      : undefined;
  const userVisibleInputTokens = readNumber("user_visible_input_tokens");
  const userVisibleOutputTokens = readNumber("user_visible_output_tokens");
  const conversationVisibleTokens = readNumber("conversation_visible_tokens");
  const promptCacheMode =
    typeof metadata.prompt_cache_mode === "string" ? metadata.prompt_cache_mode : undefined;
  const promptCacheEligible =
    typeof metadata.prompt_cache_eligible === "boolean"
      ? metadata.prompt_cache_eligible
      : undefined;
  const promptCacheStatus =
    typeof metadata.prompt_cache_status === "string" ? metadata.prompt_cache_status : undefined;
  const readNullableNumber = (key: string): number | null | undefined =>
    metadata[key] === null ? null : readNumber(key);
  const systemContextTokens = readNumber("system_context_tokens");
  const toolSchemaTokens = readNumber("tool_schema_tokens");
  const toolResultTokens = readNumber("tool_result_tokens");
  const toolCallRequired =
    typeof metadata.tool_call_required === "boolean" ? metadata.tool_call_required : undefined;
  const toolCallingSupported =
    typeof metadata.tool_calling_supported === "boolean"
      ? metadata.tool_calling_supported
      : undefined;
  const toolRequirementSatisfied =
    typeof metadata.tool_requirement_satisfied === "boolean"
      ? metadata.tool_requirement_satisfied
      : undefined;
  const toolCallRecoveryRetries = readNumber("tool_call_recovery_retries");
  const toolSchemaNames = Array.isArray(metadata.tool_schema_names)
    ? metadata.tool_schema_names.filter((item): item is string => typeof item === "string")
    : undefined;
  const toolChoiceHistory = Array.isArray(metadata.tool_choice_history)
    ? metadata.tool_choice_history.flatMap((item) => {
        if (!item || typeof item !== "object" || Array.isArray(item)) return [];
        const record = item as Record<string, unknown>;
        if (typeof record.round !== "number") return [];
        return [
          {
            round: record.round,
            choice: typeof record.choice === "string" ? record.choice : null,
            tools: Array.isArray(record.tools)
              ? record.tools.filter((name): name is string => typeof name === "string")
              : [],
          },
        ];
      })
    : undefined;
  const cachedInputTokens = readNullableNumber("cached_input_tokens");
  const uncachedInputTokens = readNullableNumber("uncached_input_tokens");
  const reservedOutputTokens = readNumber("reserved_output_tokens");
  const providerOutputTokens = readNullableNumber("provider_output_tokens");
  const providerGenerationDurationMs = readNullableNumber("provider_generation_duration_ms");
  const tokensPerSecond = readNullableNumber("tokens_per_second");
  const tokensPerSecondUnavailableReason =
    metadata.tokens_per_second_unavailable_reason === null
      ? null
      : typeof metadata.tokens_per_second_unavailable_reason === "string"
        ? metadata.tokens_per_second_unavailable_reason
        : undefined;
  const timeToFirstTokenMs = readNullableNumber("time_to_first_token_ms");
  const providerTimeToFirstOutputMs = readNullableNumber("provider_time_to_first_output_ms");
  const requestLatencyMs = readNullableNumber("request_latency_ms");
  const providerUsageRaw = metadata.provider_usage;
  const providerUsage =
    providerUsageRaw && typeof providerUsageRaw === "object" && !Array.isArray(providerUsageRaw)
      ? (providerUsageRaw as MessageMetrics["providerUsage"])
      : undefined;
  const providerUsageScope =
    typeof metadata.provider_usage_scope === "string" ? metadata.provider_usage_scope : undefined;
  const providerUsageRoundCount = readNumber("provider_usage_round_count");
  const providerTurnUsageRaw = metadata.provider_turn_usage;
  const providerTurnUsage =
    providerTurnUsageRaw &&
    typeof providerTurnUsageRaw === "object" &&
    !Array.isArray(providerTurnUsageRaw)
      ? (providerTurnUsageRaw as MessageMetrics["providerTurnUsage"])
      : undefined;
  const hasContextMetrics =
    contextUsedTokens !== undefined ||
    sessionTotalTokens !== undefined ||
    contextLimit !== undefined;
  const hasResponseMetrics =
    providerOutputTokens !== undefined ||
    providerGenerationDurationMs !== undefined ||
    tokensPerSecond !== undefined ||
    tokensPerSecondUnavailableReason !== undefined ||
    timeToFirstTokenMs !== undefined ||
    providerTimeToFirstOutputMs !== undefined ||
    requestLatencyMs !== undefined;
  const hasToolMetrics =
    toolCallRequired !== undefined ||
    toolCallingSupported !== undefined ||
    toolSchemaNames !== undefined;
  if (timeline.length === 0 && !hasContextMetrics && !hasResponseMetrics && !hasToolMetrics) {
    return undefined;
  }

  const modelName =
    (typeof provider?.model === "string" && provider.model) ||
    (typeof metadata.model_name === "string" ? (metadata.model_name as string) : undefined) ||
    undefined;
  const providerType =
    (typeof provider?.type === "string" && provider.type) ||
    (typeof metadata.provider_type === "string" ? (metadata.provider_type as string) : undefined) ||
    undefined;

  // Pick the first non-turn_started entry as the "first activity" phase.
  const firstActivity = timeline.find((entry) => entry.label !== "turn_started");
  const lastEntry = timeline[timeline.length - 1];
  const phase = firstActivity?.label ?? lastEntry?.label;
  return {
    modelName,
    providerType,
    contextLimit,
    phase,
    ...(timeline.length > 0 ? { latencyTimeline: timeline } : {}),
    ...(providerUsage ? { providerUsage } : {}),
    ...(providerTurnUsage ? { providerTurnUsage } : {}),
    ...(providerUsageScope !== undefined ? { providerUsageScope } : {}),
    ...(providerUsageRoundCount !== undefined ? { providerUsageRoundCount } : {}),
    ...(providerOutputTokens !== undefined ? { providerOutputTokens } : {}),
    ...(providerGenerationDurationMs !== undefined ? { providerGenerationDurationMs } : {}),
    ...(tokensPerSecond !== undefined ? { tokensPerSecond } : {}),
    ...(tokensPerSecondUnavailableReason !== undefined ? { tokensPerSecondUnavailableReason } : {}),
    ...(timeToFirstTokenMs !== undefined ? { timeToFirstTokenMs } : {}),
    ...(providerTimeToFirstOutputMs !== undefined ? { providerTimeToFirstOutputMs } : {}),
    ...(requestLatencyMs !== undefined ? { requestLatencyMs } : {}),
    ...(contextUsedTokens !== undefined ? { contextUsedTokens } : {}),
    ...(contextRemainingTokens !== undefined ? { contextRemainingTokens } : {}),
    ...(contextUsage !== undefined ? { contextUsage } : {}),
    ...(sessionInputTokens !== undefined ? { sessionInputTokens } : {}),
    ...(sessionOutputTokens !== undefined ? { sessionOutputTokens } : {}),
    ...(sessionTotalTokens !== undefined ? { sessionTotalTokens } : {}),
    ...(requestInputTokens !== undefined ? { requestInputTokens } : {}),
    ...(requestOutputTokens !== undefined ? { requestOutputTokens } : {}),
    ...(requestInputTokensSource !== undefined ? { requestInputTokensSource } : {}),
    ...(requestOutputTokensSource !== undefined ? { requestOutputTokensSource } : {}),
    ...(userVisibleInputTokens !== undefined ? { userVisibleInputTokens } : {}),
    ...(userVisibleOutputTokens !== undefined ? { userVisibleOutputTokens } : {}),
    ...(conversationVisibleTokens !== undefined ? { conversationVisibleTokens } : {}),
    ...(promptCacheMode !== undefined ? { promptCacheMode } : {}),
    ...(promptCacheEligible !== undefined ? { promptCacheEligible } : {}),
    ...(promptCacheStatus !== undefined ? { promptCacheStatus } : {}),
    ...(systemContextTokens !== undefined ? { systemContextTokens } : {}),
    ...(toolSchemaTokens !== undefined ? { toolSchemaTokens } : {}),
    ...(toolResultTokens !== undefined ? { toolResultTokens } : {}),
    ...(toolCallRequired !== undefined ? { toolCallRequired } : {}),
    ...(toolCallingSupported !== undefined ? { toolCallingSupported } : {}),
    ...(toolRequirementSatisfied !== undefined ? { toolRequirementSatisfied } : {}),
    ...(toolCallRecoveryRetries !== undefined ? { toolCallRecoveryRetries } : {}),
    ...(toolSchemaNames !== undefined ? { toolSchemaNames } : {}),
    ...(toolChoiceHistory !== undefined ? { toolChoiceHistory } : {}),
    ...(cachedInputTokens !== undefined ? { cachedInputTokens } : {}),
    ...(uncachedInputTokens !== undefined ? { uncachedInputTokens } : {}),
    ...(typeof metadata.token_category_source === "string"
      ? { tokenCategorySource: metadata.token_category_source }
      : {}),
    ...(reservedOutputTokens !== undefined ? { reservedOutputTokens } : {}),
    ...(typeof metadata.context_usage_source === "string"
      ? { contextUsageSource: metadata.context_usage_source }
      : {}),
    ...(typeof metadata.context_compacted === "boolean"
      ? { contextCompacted: metadata.context_compacted }
      : {}),
    ...(typeof metadata.context_epoch === "number" ? { contextEpoch: metadata.context_epoch } : {}),
    ...(typeof metadata.context_epoch_reason === "string"
      ? { contextEpochReason: metadata.context_epoch_reason }
      : {}),
    ...(Array.isArray(metadata.context_source_updates)
      ? {
          contextSourceUpdates: metadata.context_source_updates.filter(
            (item): item is string => typeof item === "string",
          ),
        }
      : {}),
    startedAt: createdAt,
  };
}

export function fromHistoryMessage(message: DeepSpaceHistoryMessage): DeepSpaceMessage {
  const metadata = (message.metadata_json ?? {}) as Record<string, unknown>;
  const thinking =
    metadata.thinking && typeof metadata.thinking === "object"
      ? String((metadata.thinking as Record<string, unknown>).content ?? "")
      : "";
  const structured =
    metadata.structured_answer && typeof metadata.structured_answer === "object"
      ? (metadata.structured_answer as StructuredAnswerShape)
      : null;
  const content = normalizeMarkdown(message.content);
  const persistedStatus = String(metadata.status ?? "");
  const persistedError =
    persistedStatus === "error"
      ? {
          code: String(metadata.error_code ?? "STREAM_INCOMPLETE"),
          message:
            typeof metadata.error_message === "string" && metadata.error_message.trim()
              ? metadata.error_message
              : content.trim()
                ? content
                : "This DeepSpace response ended before a usable answer was saved.",
        }
      : null;
  const metrics = rehydrateMetricsFromHistory(metadata, message.created_at);
  let agentSteps = normalizeHistoryAgentSteps(metadata.agent_steps);
  const pendingApproval = metadata.pending_approval;
  if (
    persistedStatus === "awaiting_approval" &&
    pendingApproval &&
    typeof pendingApproval === "object" &&
    !Array.isArray(pendingApproval)
  ) {
    const pending = pendingApproval as Record<string, unknown>;
    const approvalId = String(pending.approval_id ?? "").trim();
    if (approvalId) {
      const existingApproval = (agentSteps ?? []).some(
        (step) => String(step.data?.approval_id ?? "") === approvalId,
      );
      if (existingApproval) {
        agentSteps = (agentSteps ?? []).map((step) =>
          String(step.data?.approval_id ?? "") === approvalId
            ? {
                ...step,
                type: "permission_request",
                status: "awaiting_approval",
                completedAt: undefined,
                data: { ...(step.data ?? {}), ...pending },
              }
            : step,
        );
      } else {
        agentSteps = [
          ...(agentSteps ?? []),
          {
            id: `approval_${approvalId}`,
            type: "permission_request",
            stepId: String(pending.step_id ?? ""),
            toolName: String(pending.tool_name ?? ""),
            toolInput:
              pending.tool_input && typeof pending.tool_input === "object"
                ? (pending.tool_input as Record<string, unknown>)
                : {},
            toolId: String(pending.call_id ?? ""),
            permissionLevel: String(pending.permission_level ?? "human"),
            status: "awaiting_approval",
            startedAt: String(message.created_at),
            data: pending,
          },
        ];
      }
    }
  }
  const pendingQuestion = metadata.pending_user_question;
  if (
    persistedStatus === "awaiting_user" &&
    pendingQuestion &&
    typeof pendingQuestion === "object" &&
    !Array.isArray(pendingQuestion)
  ) {
    const pending = pendingQuestion as Record<string, unknown>;
    const questionId = String(pending.question_id ?? "").trim();
    if (questionId) {
      const existingQuestion = (agentSteps ?? []).some(
        (step) => String(step.data?.question_id ?? "") === questionId,
      );
      if (!existingQuestion) {
        agentSteps = [
          ...(agentSteps ?? []),
          {
            id: `question_${questionId}`,
            type: "ask_user_question",
            stepId: String(pending.step_id ?? ""),
            toolName: "ask_user",
            toolInput:
              pending.tool_input && typeof pending.tool_input === "object"
                ? (pending.tool_input as Record<string, unknown>)
                : {},
            toolId: String(pending.call_id ?? ""),
            permissionLevel: "clarification",
            status: "awaiting_approval",
            startedAt: String(message.created_at),
            data: pending,
            turnIndex: typeof pending.turn_index === "number" ? pending.turn_index : undefined,
          },
        ];
      }
    }
  }
  const pendingPlanReview = metadata.pending_plan_review;
  if (
    persistedStatus === "awaiting_plan_review" &&
    pendingPlanReview &&
    typeof pendingPlanReview === "object" &&
    !Array.isArray(pendingPlanReview)
  ) {
    const pending = pendingPlanReview as Record<string, unknown>;
    const planId = String(pending.plan_id ?? "").trim();
    if (planId) {
      const existingPlan = (agentSteps ?? []).some(
        (step) => String(step.data?.plan_id ?? "") === planId,
      );
      if (!existingPlan) {
        agentSteps = [
          ...(agentSteps ?? []),
          {
            id: `plan_${planId}`,
            type: "plan_submitted",
            stepId: String(pending.step_id ?? ""),
            toolName: "plan_submit",
            toolId: String(pending.call_id ?? ""),
            permissionLevel: "human",
            status: "awaiting_approval",
            startedAt: String(message.created_at),
            data: pending,
            turnIndex: typeof pending.turn_index === "number" ? pending.turn_index : undefined,
          },
        ];
      }
    }
  }
  const compaction = readConversationCompactionState(metadata.conversation_compaction);
  const memoryMetadata = metadata.memory;
  const rawMemoryUsed =
    memoryMetadata &&
    typeof memoryMetadata === "object" &&
    Array.isArray((memoryMetadata as Record<string, unknown>).used)
      ? ((memoryMetadata as Record<string, unknown>).used as unknown[])
      : null;
  const memoryUsed = rawMemoryUsed
    ? rawMemoryUsed
        .filter(
          (item): item is Record<string, unknown> => Boolean(item) && typeof item === "object",
        )
        .map((item) => ({
          id: String(item.id ?? ""),
          key: String(item.key ?? "memory"),
          ...(typeof item.source === "string" ? { source: item.source } : {}),
        }))
        .filter((item) => item.id)
    : undefined;
  const artifacts = Array.isArray(metadata.artifacts)
    ? metadata.artifacts
        .filter(
          (item): item is Record<string, unknown> => Boolean(item) && typeof item === "object",
        )
        .map(
          (item): DeepSpaceMediaArtifact => ({
            id: String(item.id ?? ""),
            kind: [
              "image",
              "video",
              "audio",
              "document",
              "table",
              "chart",
              "diagram",
              "data",
              "code",
              "file",
            ].includes(String(item.kind))
              ? (item.kind as DeepSpaceMediaArtifact["kind"])
              : "file",
            status: item.status === "pending" || item.status === "failed" ? item.status : "ready",
            title: String(item.title ?? "Generated media"),
            content_type: String(item.content_type ?? "application/octet-stream"),
            size_bytes: typeof item.size_bytes === "number" ? item.size_bytes : 0,
            url: String(item.url ?? ""),
          }),
        )
        .filter((item) => item.id && item.url)
    : undefined;
  const attachments = Array.isArray(metadata.attachments)
    ? metadata.attachments
        .filter(
          (item): item is Record<string, unknown> => Boolean(item) && typeof item === "object",
        )
        .map((item) => ({
          id: String(item.id ?? ""),
          name: String(item.name ?? "Library file"),
          content_type: String(item.content_type ?? "application/octet-stream"),
          size_bytes: typeof item.size_bytes === "number" ? item.size_bytes : 0,
        }))
        .filter((item) => item.id)
    : undefined;
  const rawBlocks = Array.isArray(metadata.blocks) ? (metadata.blocks as StructuredBlock[]) : [];
  const visualOverrides =
    metadata.visual_blocks && typeof metadata.visual_blocks === "object"
      ? (metadata.visual_blocks as Record<string, unknown>)
      : {};
  const blocks = rawBlocks.map((block) => {
    const override = visualOverrides[block.id];
    if (!override || typeof override !== "object" || Array.isArray(override)) return block;
    const persisted = (override as Record<string, unknown>).block;
    return persisted && typeof persisted === "object" && !Array.isArray(persisted)
      ? ({ ...block, ...(persisted as Record<string, unknown>) } as StructuredBlock)
      : block;
  });
  // Rehydrate timeline from agentSteps if timeline is not explicitly persisted
  let timeline: TimelineStep[] = [];
  const rawTimelineEvents = metadata.timeline_events;
  if (Array.isArray(rawTimelineEvents)) {
    for (const item of rawTimelineEvents) {
      if (!item || typeof item !== "object") continue;
      const record = item as Record<string, unknown>;
      const eventName = typeof record.event === "string" ? record.event : "";
      const data =
        record.data && typeof record.data === "object" && !Array.isArray(record.data)
          ? (record.data as Record<string, unknown>)
          : null;
      if (!eventName || !data) continue;
      const mapped = mapEventToTimelineStep({
        event: eventName as DeepSpaceStreamEvent["event"],
        data,
      });
      if (mapped) timeline = upsertTimelineStep(timeline, mapped);
    }
  }
  if (agentSteps && timeline.length === 0) {
    for (const step of agentSteps) {
      const turnIdx = step.turnIndex ?? 0;
      const isWaitStep = isWaitingSubagentTool(step.toolName ?? "", step.toolInput);
      const waitStepId = `wait_subagents_r${turnIdx}`;
      const mappedStatus =
        persistedStatus !== "streaming" &&
        (step.status === "running" || step.status === "awaiting_approval")
          ? "completed"
          : step.status;
      const mapped: TimelineStep = {
        id: isWaitStep ? waitStepId : step.id,
        stepId: isWaitStep ? waitStepId : (step.stepId ?? step.id),
        turnIndex: turnIdx,
        phase: (step.data?.phase as AgentPhase) || "exploring",
        type:
          step.type === "plan"
            ? "plan"
            : step.type === "model_message"
              ? "model_message"
              : step.type === "thinking"
                ? "thinking"
                : step.type === "permission_request" || step.type === "ask_user_question"
                  ? "permission"
                  : step.type === "agent_testing" ||
                      step.type === "agent_verifying" ||
                      step.type === "agent_self_correct"
                    ? "testing"
                    : ("tool_call" as const),
        title: (() => {
          if (isWaitStep) {
            return mappedStatus === "running"
              ? "Waiting for response from subagents"
              : "Collected responses from subagents";
          }
          if (step.type === "plan") {
            return (step.data?.title || step.data?.message || "Strategic Plan") as string;
          }
          if (step.type === "model_message") {
            return "Model message";
          }
          if (step.type === "thinking") {
            return "Internal Thought";
          }
          if (step.type === "permission_request") {
            return "Clearance Required";
          }
          if (step.type === "ask_user_question") {
            return "Clarification Needed";
          }
          if (step.type === "agent_testing") {
            return "Testing Changes";
          }
          if (step.type === "agent_verifying") {
            return "Verifying Fix";
          }
          if (step.type === "agent_self_correct") {
            return "Self-Correcting";
          }
          if (step.type === "tool_error") {
            return "Execution Error";
          }
          if (step.data?.phase === "resolving_provider") {
            return "Model Selection";
          }
          if (step.data?.phase === "provider_ready") {
            return "Provider Connection";
          }
          if (step.data?.phase === "finalizing") {
            return "Turn Finalization";
          }
          const toolName = step.toolName;
          if (toolName) {
            return (TOOL_LABELS[toolName] ?? toolName.replace(/_/g, " ")) as string;
          }
          return "Executing Tool";
        })(),
        status: mappedStatus,
        startedAt: step.startedAt,
        completedAt: step.completedAt,
        durationMs: step.durationMs,
        toolName: isWaitStep ? "subagent_wait" : step.toolName,
        toolInput: step.toolInput,
        toolOutput: step.toolOutput,
        toolId: isWaitStep ? waitStepId : (step.tool_id ?? (step as { toolId?: string }).toolId),
        success: step.success,
        diffStats: step.diffStats,
        details:
          step.type === "model_message"
            ? String(
                step.data?.text ??
                  (step.data?.data && typeof step.data.data === "object"
                    ? (step.data.data as Record<string, unknown>).text
                    : undefined) ??
                  step.toolOutput ??
                  "",
              )
            : step.plan,
        data: step.data,
      };
      timeline = upsertTimelineStep(timeline, mapped);
    }
  }
  // The durable timeline intentionally excludes the terminal `done` frame.
  // Once a saved response is no longer streaming, close any thought segment
  // that was persisted without an explicit status so it cannot show a live
  // spinner after reload.
  if (
    persistedStatus !== "streaming" &&
    persistedStatus !== "awaiting_user" &&
    persistedStatus !== "awaiting_approval"
  ) {
    const settledStatus =
      persistedStatus === "cancelled" ||
      persistedStatus === "error" ||
      persistedStatus === "blocked"
        ? ("failed" as const)
        : ("completed" as const);
    if (agentSteps) {
      agentSteps = agentSteps.map((step) =>
        step.type === "permission_request" && step.status === "awaiting_approval"
          ? {
              ...step,
              status: settledStatus,
              completedAt: step.completedAt ?? message.created_at,
            }
          : step,
      );
    }
    timeline =
      finalizeTimelineSteps(
        timeline,
        String(message.created_at),
        settledStatus,
        persistedStatus !== "cancelled",
      ) ?? timeline;
  }

  const subagentTimelines = normalizeHistorySubagentTimelines(
    metadata.subagent_timelines,
    persistedStatus,
    String(message.created_at),
  );

  return {
    id: message.id,
    ...(typeof metadata.client_request_id === "string"
      ? { clientRequestId: metadata.client_request_id }
      : {}),
    role: message.role,
    content,
    rawContent: message.content,
    createdAt: message.created_at,
    // Keep an active durable run visibly streaming while the browser
    // reconnects. Previously history always converted this to `ready`, which
    // made a refresh look like the run had disappeared for a moment.
    status: persistedError
      ? "error"
      : persistedStatus === "streaming" && metadata.runtime_active !== false
        ? "streaming"
        : "ready",
    blocks,
    structured,
    thinkingContent: thinking || undefined,
    activeVersionId: message.active_version_id,
    activeVersionIndex: message.active_version_index,
    versionCount: message.version_count,
    versions: message.versions,
    agentSteps,
    timeline,
    subagentTimelines,
    metrics,
    compaction,
    memoryUsed,
    artifacts,
    workspaceFiles: normalizeWorkspaceFiles(metadata.workspace_files),
    attachments,
    error: persistedError,
  };
}

export function questionTextFromStep(step: AgentStep | undefined): string {
  const raw = step?.data ?? {};
  const data =
    raw.data && typeof raw.data === "object" ? (raw.data as Record<string, unknown>) : raw;
  return String(data.message ?? data.question ?? data.details ?? "").trim();
}

export function removeQuestionFromContent(content: string, question: string): string {
  const normalizedQuestion = question.trim();
  if (!content || !normalizedQuestion) return content;
  const escaped = normalizedQuestion.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return content
    .replace(new RegExp(escaped, "gi"), "")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/\n[ \t]*\n[ \t]*\n+/g, "\n\n")
    .trim();
}

/**
 * Answer messages are persisted by the backend for auditability, but they
 * belong visually to the assistant run that asked the question. Collapse only
 * those explicitly tagged messages into the matching assistant turn when
 * rebuilding the chat, so a reload cannot turn a continuation into a second
 * chat thread.
 */
export function collapseAnsweredQuestionMessages(
  rawMessages: DeepSpaceHistoryMessage[],
  messages: DeepSpaceMessage[],
): DeepSpaceMessage[] {
  const answersByQuestionId = new Map<string, { content: string; createdAt: string }>();
  const hiddenAnswerIds = new Set<string>();
  const rawByMessageId = new Map(rawMessages.map((message) => [message.id, message]));

  rawMessages.forEach((message) => {
    if (message.role !== "user") return;
    const metadata = message.metadata_json;
    const questionId =
      metadata && typeof metadata.answer_to_question_id === "string"
        ? metadata.answer_to_question_id.trim()
        : "";
    if (!questionId || !message.content.trim()) return;
    answersByQuestionId.set(questionId, {
      content: message.content,
      createdAt: message.created_at,
    });
    hiddenAnswerIds.add(message.id);
  });

  if (answersByQuestionId.size === 0) return messages;

  return messages
    .map((message) => {
      if (message.role !== "assistant") return message;
      const rawMetadata = rawByMessageId.get(message.id)?.metadata_json;
      const rawSteps = rawMetadata?.agent_steps;
      const questionIds = [
        ...(message.agentSteps ?? []).map((step) => String(step.data?.question_id ?? "").trim()),
        ...(Array.isArray(rawSteps)
          ? rawSteps.map((step) => {
              if (!step || typeof step !== "object") return "";
              const raw = step as Record<string, unknown>;
              const data =
                raw.data && typeof raw.data === "object"
                  ? (raw.data as Record<string, unknown>)
                  : raw;
              return String(data.question_id ?? raw.question_id ?? "").trim();
            })
          : []),
      ];
      const questionId = questionIds.find((id) => id && answersByQuestionId.has(id));
      if (!questionId) return message;
      const questionStep = (message.agentSteps ?? []).find((step) => {
        const raw = step.data ?? {};
        const data =
          raw.data && typeof raw.data === "object" ? (raw.data as Record<string, unknown>) : raw;
        return String(data.question_id ?? "").trim() === questionId;
      });
      const question = questionTextFromStep(questionStep);
      const answer = answersByQuestionId.get(questionId);
      if (!answer) return message;
      const rawContent = removeQuestionFromContent(message.rawContent, question);
      return {
        ...message,
        rawContent,
        content: normalizeMarkdown(rawContent),
        userQuestionAnswer: answer.content,
        userQuestionAnsweredAt: answer.createdAt,
        ...(question ? { userQuestionPrompt: question } : {}),
      };
    })
    .filter((message) => !hiddenAnswerIds.has(message.id));
}
