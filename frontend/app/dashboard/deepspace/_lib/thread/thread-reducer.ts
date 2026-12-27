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

import { reduceDeepSpaceStreamEvent } from "./thread-stream-event";
import { parseDurableNumber, syncDurableRuntimeState } from "./thread-durable-sync";

export function reduceDeepSpaceThread(
  state: DeepSpaceThreadState,
  action: DeepSpaceThreadAction,
): DeepSpaceThreadState {
  switch (action.type) {
    case "load_history": {
      const incomingMessages = collapseAnsweredQuestionMessages(
        action.messages,
        action.messages.map(fromHistoryMessage),
      );
      const localMessagesById = new Map(state.messages.map((message) => [message.id, message]));
      const messages = incomingMessages.map((message) => {
        const local = localMessagesById.get(message.id);
        // The server persists the final answer, while the browser has the
        // exact ordered SSE trajectory and may have metrics that history does
        // not persist. Preserve local-only response state during the automatic
        // post-stream refresh while letting persisted history values win.
        if (message.role !== "assistant" || !local) return message;
        const persistedMetrics = message.metrics
          ? Object.fromEntries(
              Object.entries(message.metrics).filter(([, value]) => value !== undefined),
            )
          : null;
        return {
          ...message,
          ...(local.timeline?.length ? { timeline: local.timeline } : {}),
          ...(local.agentSteps?.length ? { agentSteps: local.agentSteps } : {}),
          metrics: persistedMetrics ? { ...local.metrics, ...persistedMetrics } : local.metrics,
          thinkingContent: local.thinkingContent ?? message.thinkingContent,
        };
      });
      const activeHistoryIds = new Set(
        action.messages
          .filter(
            (message) =>
              message.role === "assistant" &&
              message.metadata_json?.status === "streaming" &&
              message.metadata_json?.runtime_active !== false,
          )
          .map((message) => message.id),
      );
      const activeAssistant = [...messages]
        .reverse()
        .find(
          (message) =>
            message.role === "assistant" &&
            message.status === "streaming" &&
            activeHistoryIds.has(message.id),
        );
      return {
        ...state,
        messages,
        currentConversationId: action.conversationId,
        activeAssistantId: activeAssistant?.id ?? null,
        isStreaming: Boolean(activeAssistant),
        streamError: null,
        lastModelName:
          readModelName(
            (action.messages.findLast((m) => m.role === "assistant")?.metadata_json ??
              {}) as Record<string, unknown>,
          ) || null,
        lastProviderType:
          readProviderType(
            (action.messages.findLast((m) => m.role === "assistant")?.metadata_json ??
              {}) as Record<string, unknown>,
          ) || null,
        lastContextLimit:
          readContextLimit(
            (action.messages.findLast((m) => m.role === "assistant")?.metadata_json ??
              {}) as Record<string, unknown>,
          ) || null,
      };
    }
    case "reset_thread":
      return initialDeepSpaceThreadState;
    case "submit_query": {
      const tempAssistantId = createClientMessageId("assistant");
      return {
        ...state,
        messages: [
          ...state.messages,
          {
            id: createClientMessageId("user"),
            role: "user",
            content: action.query,
            rawContent: action.query,
            createdAt: new Date().toISOString(),
            status: "ready",
            blocks: [],
            structured: null,
            error: null,
          },
          {
            id: tempAssistantId,
            ...(action.clientRequestId ? { clientRequestId: action.clientRequestId } : {}),
            role: "assistant",
            content: "",
            rawContent: "",
            createdAt: new Date().toISOString(),
            status: "streaming",
            blocks: [],
            structured: null,
            error: null,
            agentSteps: [],
            thinkingContent: "",
            mission: null,
          },
        ],
        activeAssistantId: tempAssistantId,
        isStreaming: true,
        streamError: null,
      };
    }
    case "stream_interrupted":
    case "stream_finished": {
      const activeId = state.activeAssistantId;
      const finishedAt = nowIso();
      return {
        ...state,
        activeAssistantId: null,
        isStreaming: false,
        messages: state.messages.map((m) => {
          if (m.id === activeId || (activeId === null && m.status === "streaming")) {
            const nextSteps = (m.agentSteps ?? []).map((s) => {
              const isPendingQuestion =
                s.type === "ask_user_question" &&
                s.status === "awaiting_approval" &&
                typeof s.data?.question_id === "string";
              const isPendingApproval =
                s.type === "permission_request" &&
                s.status === "awaiting_approval" &&
                typeof s.data?.approval_id === "string";
              if (
                (s.status === "running" || s.status === "awaiting_approval") &&
                !isPendingQuestion &&
                !isPendingApproval
              ) {
                return finalizeAgentStep(s, finishedAt, "completed");
              }
              return s;
            });
            return {
              ...m,
              status:
                action.type === "stream_interrupted"
                  ? "ready"
                  : m.error || m.rawContent.trim() || m.thinkingContent?.trim()
                    ? "ready"
                    : "error",
              error:
                action.type === "stream_interrupted"
                  ? null
                  : m.error || m.rawContent.trim() || m.thinkingContent?.trim()
                    ? m.error
                    : {
                        code: "STREAM_INCOMPLETE",
                        message: "The chat stream ended before DeepSpace returned a response.",
                      },
              agentSteps: nextSteps,
              timeline: finalizeTimelineSteps(m.timeline, finishedAt, "completed", true, true),
              subagentTimelines: finalizeSubagentTimelines(
                m.subagentTimelines,
                finishedAt,
                action.type === "stream_interrupted" ? "cancelled" : "completed",
              ),
            };
          }
          return m;
        }),
      };
    }
    case "resume_query":
      return {
        ...state,
        activeAssistantId: action.messageId,
        isStreaming: true,
        streamError: null,
      };
    case "clear_stale_approval": {
      const targetId = action.approvalId.trim();
      if (!targetId) return state;
      const resolvedAt = new Date().toISOString();
      return {
        ...state,
        messages: state.messages.map((message) => {
          if (message.role !== "assistant") return message;
          const hasMatchingStep = (message.agentSteps ?? []).some(
            (step) =>
              step.status === "awaiting_approval" &&
              String(step.data?.approval_id ?? "").trim() === targetId,
          );
          const hasMatchingTimeline = (message.timeline ?? []).some(
            (step) =>
              step.status === "awaiting_approval" &&
              String(step.data?.approval_id ?? "").trim() === targetId,
          );
          if (!hasMatchingStep && !hasMatchingTimeline) return message;
          return {
            ...message,
            agentSteps: (message.agentSteps ?? []).map((step) =>
              step.status === "awaiting_approval" &&
              String(step.data?.approval_id ?? "").trim() === targetId
                ? { ...step, status: "failed" as const, completedAt: resolvedAt }
                : step,
            ),
            timeline: (message.timeline ?? []).map((step) =>
              step.status === "awaiting_approval" &&
              String(step.data?.approval_id ?? "").trim() === targetId
                ? { ...step, status: "failed" as const, completedAt: resolvedAt }
                : step,
            ),
          };
        }),
      };
    }

    case "resume_user_question": {
      const messageIndex = state.messages.findIndex((m) => m.id === action.messageId);
      if (messageIndex < 0) return state;
      const current = state.messages[messageIndex]!;
      const answeredAt = new Date().toISOString();
      const pendingQuestionStep = [...(current.agentSteps ?? [])]
        .reverse()
        .find(
          (step) =>
            step.type === "ask_user_question" &&
            step.status === "awaiting_approval" &&
            String(step.data?.question_id ?? "").trim(),
        );
      const questionId = String(pendingQuestionStep?.data?.question_id ?? "").trim();
      const question = questionTextFromStep(pendingQuestionStep);
      const answeredSteps = (current.agentSteps ?? []).map((step) =>
        step.type === "ask_user_question" && step.status === "awaiting_approval"
          ? {
              ...step,
              status: "completed" as const,
              completedAt: answeredAt,
              data: { ...(step.data ?? {}), answer_submitted: true },
            }
          : step,
      );
      const answeredTimeline = (current.timeline ?? []).map((step) => {
        const timelineQuestionId = String(step.data?.question_id ?? "").trim();
        const sameQuestion =
          step.type === "permission" &&
          ((questionId && timelineQuestionId === questionId) ||
            (pendingQuestionStep?.stepId && step.stepId === pendingQuestionStep.stepId));
        return sameQuestion
          ? {
              ...step,
              status: "completed" as const,
              completedAt: answeredAt,
              data: { ...(step.data ?? {}), answer_submitted: true },
            }
          : step;
      });
      const cleanedRawContent = removeQuestionFromContent(current.rawContent, question);
      const cleanedContent = extractThinking(cleanedRawContent);
      const resumedAssistant: DeepSpaceMessage = {
        ...current,
        agentSteps: answeredSteps,
        timeline: answeredTimeline,
        rawContent: cleanedRawContent,
        content: normalizeMarkdown(cleanedContent.text),
        thinkingContent: cleanedContent.thinking || current.thinkingContent,
        userQuestionAnswer: action.query,
        userQuestionAnsweredAt: answeredAt,
        ...(question ? { userQuestionPrompt: question } : {}),
        status: "streaming",
        error: null,
      };
      const nextMessages = [...state.messages];
      // Keep the answer inside the original assistant turn. The backend
      // continues the same durable run and assistant message; creating a
      // second assistant row here made the UI look like a brand-new chat and
      // caused the active run to jump away while it was still streaming.
      nextMessages[messageIndex] = resumedAssistant;
      return {
        ...state,
        messages: nextMessages,
        activeAssistantId: action.messageId,
        isStreaming: true,
        streamError: null,
      };
    }
    case "stream_failed": {
      const activeId = state.activeAssistantId;
      const failedAt = nowIso();
      return {
        ...state,
        activeAssistantId: null,
        isStreaming: false,
        streamError: action.error,
        messages: state.messages.map((m) => {
          if (m.id === activeId || (activeId === null && m.status === "streaming")) {
            const nextSteps = (m.agentSteps ?? []).map((s) => {
              if (s.status === "running" || s.status === "awaiting_approval") {
                return finalizeAgentStep(s, failedAt, "failed");
              }
              return s;
            });
            return {
              ...m,
              status: "error",
              error: action.error,
              agentSteps: nextSteps,
              timeline: finalizeTimelineSteps(m.timeline, failedAt, "failed", false),
              subagentTimelines: finalizeSubagentTimelines(m.subagentTimelines, failedAt, "failed"),
            };
          }
          return m;
        }),
      };
    }
    case "stream_events":
      return action.events.reduce<DeepSpaceThreadState>(
        (nextState, event) => deepSpaceThreadReducer(nextState, { type: "stream_event", event }),
        state,
      );
    case "delete_message_local":
      return {
        ...state,
        messages: state.messages.filter((message) => message.id !== action.messageId),
      };
    case "start_edit":
      return {
        ...state,
        messages: state.messages.map((m) =>
          m.id === action.messageId ? { ...m, isEditing: true, draftContent: m.rawContent } : m,
        ),
      };
    case "cancel_edit":
      return {
        ...state,
        messages: state.messages.map((m) =>
          m.id === action.messageId ? { ...m, isEditing: false, draftContent: null } : m,
        ),
      };
    case "update_draft":
      return {
        ...state,
        messages: state.messages.map((m) =>
          m.id === action.messageId ? { ...m, draftContent: action.content } : m,
        ),
      };
    case "activate_version": {
      const { messageId, version } = action;
      const metadata = (version.metadata_json ?? {}) as Record<string, unknown>;
      const thinking =
        metadata.thinking && typeof metadata.thinking === "object"
          ? String((metadata.thinking as Record<string, unknown>).content ?? "")
          : "";
      const structured =
        metadata.structured_answer && typeof metadata.structured_answer === "object"
          ? (metadata.structured_answer as StructuredAnswerShape)
          : null;
      const content = normalizeMarkdown(version.content);
      const compaction = readConversationCompactionState(metadata.conversation_compaction);

      return {
        ...state,
        messages: state.messages.map((m) =>
          m.id === messageId
            ? {
                ...m,
                content,
                rawContent: version.content,
                activeVersionId: version.id,
                activeVersionIndex: version.version_index,
                blocks: Array.isArray(metadata.blocks)
                  ? (metadata.blocks as StructuredBlock[])
                  : [],
                structured,
                thinkingContent: thinking || undefined,
                subagentTimelines: normalizeHistorySubagentTimelines(
                  metadata.subagent_timelines,
                  "ready",
                  m.createdAt,
                ),
                compaction,
              }
            : m,
        ),
      };
    }
    case "update_message":
      return {
        ...state,
        messages: state.messages.map((m) =>
          m.id === action.messageId ? { ...m, ...action.data } : m,
        ),
      };
    case "stream_event":
      return reduceDeepSpaceStreamEvent(state, action.event);
    default:
      return state;
  }
}

export function deepSpaceThreadReducer(
  state: DeepSpaceThreadState,
  action: DeepSpaceThreadAction,
): DeepSpaceThreadState {
  if (action.type === "stream_event") {
    const data = action.event.data;
    const sequence = parseDurableNumber(data.sequence);
    const runId = typeof data.durable_run_id === "string" ? data.durable_run_id : undefined;
    if (
      sequence !== undefined &&
      runId &&
      state.durableRun?.runId === runId &&
      sequence <= state.durableRun.lastSequence
    ) {
      return state;
    }
  }
  return syncDurableRuntimeState(reduceDeepSpaceThread(state, action), action);
}
