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
import { mergeWorkspaceFiles, normalizeWorkspaceFiles } from "./workspace-files";
import {
  computeStepDurationMs,
  finalizeAgentStep,
  finalizeTimelineSteps,
  isToolOutputFailure,
  nowIso,
} from "./step-timing";
import {
  readConversationCompactionState,
  readMissionRuntimeState,
  mergeMissionRuntimeState,
  updateDurableMissionRuntime,
  updateMissionCanvas,
} from "./mission-runtime";
import {
  finalizeSubagentTimelines,
  mapEventToTimelineStep,
  normalizeHistorySubagentTimelines,
  upsertSubagentActivity,
  upsertTimelineStep,
} from "./timeline-steps";
import {
  appendStreamingText,
  extractThinking,
  formatToolDeltaChunk,
  getAgentStepIdentity,
  getStreamingSuffix,
  mergeAgentStep,
  mergeToolOutput,
  mergeUniqueBlocks,
  normalizeHistoryAgentStep,
  normalizeHistoryAgentSteps,
  normalizeIncomingBlock,
  readContextLimit,
  readModelName,
  readPositiveInteger,
  readProviderType,
  upsertAgentStep,
} from "./history-normalization";
import {
  compactAgentSteps,
  computeLineDiff,
  deriveDiffStatsForTool,
  isEditDiffToolName,
  isWriteDiffToolName,
  parseServerDiff,
} from "./diff-stats";
import {
  initialDeepSpaceThreadState,
  type DeepSpaceThreadAction,
  type DeepSpaceThreadState,
} from "./thread-types";
import {
  collapseAnsweredQuestionMessages,
  fromHistoryMessage,
  questionTextFromStep,
  rehydrateMetricsFromHistory,
  removeQuestionFromContent,
} from "./history-hydration";

export function parseDurableNumber(value: unknown): number | undefined {
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : undefined;
}

export function durableStateFromHistory(
  messages: DeepSpaceHistoryMessage[],
): DurableMissionRuntimeState | null {
  for (const message of [...messages].reverse()) {
    const metadata = message.metadata_json;
    if (!metadata || typeof metadata.durable_run_id !== "string") continue;
    const runId = metadata.durable_run_id;
    return {
      runId,
      status:
        typeof metadata.durable_run_status === "string" ? metadata.durable_run_status : undefined,
      lastSequence: parseDurableNumber(metadata.durable_sequence) ?? 0,
      checkpointSequence: parseDurableNumber(metadata.durable_checkpoint_sequence) ?? null,
      continuationEpoch: parseDurableNumber(metadata.durable_continuation_epoch),
      recoveryCount: parseDurableNumber(metadata.durable_recovery_count),
      reconnectState: "reconnecting",
      replayReadOnly: true,
    };
  }
  return null;
}

export function syncDurableRuntimeState(
  state: DeepSpaceThreadState,
  action: DeepSpaceThreadAction,
): DeepSpaceThreadState {
  if (action.type === "reset_thread") {
    return { ...state, durableRun: null };
  }

  if (action.type === "load_history") {
    return { ...state, durableRun: durableStateFromHistory(action.messages) };
  }

  if (action.type === "stream_interrupted") {
    return state.durableRun
      ? { ...state, durableRun: { ...state.durableRun, reconnectState: "interrupted" } }
      : state;
  }

  if (action.type === "stream_finished") {
    return state.durableRun
      ? { ...state, durableRun: { ...state.durableRun, reconnectState: "connected" } }
      : state;
  }

  if (action.type !== "stream_event") {
    return state;
  }

  const data = action.event.data;
  const runId =
    typeof data.durable_run_id === "string"
      ? data.durable_run_id
      : typeof data.run_id === "string"
        ? data.run_id
        : action.event.event === "mission_start" && typeof data.mission_id === "string"
          ? data.mission_id
          : state.durableRun?.runId;
  const sequence = parseDurableNumber(data.sequence);
  const durableEventType =
    typeof data.durable_event_type === "string" ? data.durable_event_type : "";
  const isDurableEvent = Boolean(
    data.durable_run_id || data.durable_event_type || sequence !== undefined,
  );
  if (!isDurableEvent || !runId) {
    return state;
  }

  const current = state.durableRun;
  // PostgreSQL replay and SSE reconnects may deliver an already acknowledged
  // event again. The cursor is the durable identity, so do not let a replay
  // append duplicate timeline/tool steps or move runtime state backwards.
  if (sequence !== undefined && current?.runId === runId && sequence <= current.lastSequence) {
    return state;
  }
  const status =
    typeof data.status === "string"
      ? data.status
      : durableEventType === "run_completed"
        ? "completed"
        : durableEventType === "run_failed"
          ? "failed"
          : durableEventType === "run_cancelled"
            ? "cancelled"
            : current?.status;
  const approvalDelta =
    durableEventType === "approval_requested" || durableEventType === "run_paused_for_approval"
      ? 1
      : durableEventType === "approval_resolved"
        ? -1
        : 0;
  const next: DurableMissionRuntimeState = {
    runId,
    status,
    lastSequence: Math.max(current?.lastSequence ?? 0, sequence ?? 0),
    checkpointSequence:
      parseDurableNumber(data.checkpoint_sequence) !== undefined
        ? Math.max(
            current?.checkpointSequence ?? 0,
            parseDurableNumber(data.checkpoint_sequence) ?? 0,
          )
        : (current?.checkpointSequence ?? null),
    continuationEpoch:
      parseDurableNumber(data.continuation_epoch) !== undefined
        ? Math.max(
            current?.continuationEpoch ?? 0,
            parseDurableNumber(data.continuation_epoch) ?? 0,
          )
        : current?.continuationEpoch,
    recoveryCount:
      parseDurableNumber(data.recovery_count) !== undefined
        ? Math.max(current?.recoveryCount ?? 0, parseDurableNumber(data.recovery_count) ?? 0)
        : current?.recoveryCount,
    pendingApprovals: Math.max(0, (current?.pendingApprovals ?? 0) + approvalDelta),
    reconnectState:
      data.durable_transport_state === "reconnecting" ||
      data.durable_transport_state === "interrupted"
        ? data.durable_transport_state
        : "connected",
    budgetUsage:
      data.budget_usage && typeof data.budget_usage === "object"
        ? (data.budget_usage as Record<string, number>)
        : current?.budgetUsage,
    budgetLimits:
      data.budget_limits && typeof data.budget_limits === "object"
        ? (data.budget_limits as Record<string, number>)
        : current?.budgetLimits,
    supervisorDecision:
      typeof data.supervisor_decision === "string"
        ? data.supervisor_decision
        : current?.supervisorDecision,
    replayReadOnly: true,
  };
  return { ...state, durableRun: next };
}
