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

export function reduceDeepSpaceStreamEvent(
  state: DeepSpaceThreadState,
  event: DeepSpaceStreamEvent,
): DeepSpaceThreadState {
  if (event.event === "start") {
    const messageId = String(event.data.message_id ?? createClientMessageId("assistant"));
    const nextMessages = [...state.messages];

    // Find if there's a temporary client-created assistant message
    const tempIndex = nextMessages.findIndex(
      (m) => m.role === "assistant" && m.id.startsWith("assistant_") && !m.rawContent,
    );
    const existingMessageIndex = nextMessages.findIndex((message) => message.id === messageId);
    if (tempIndex !== -1) {
      // A reconnect or regeneration can reuse the durable assistant ID
      // already present in history. Remove the temporary row instead of
      // renaming it into a duplicate React key; the existing durable row
      // will receive the streaming state below.
      if (existingMessageIndex !== -1 && existingMessageIndex !== tempIndex) {
        nextMessages.splice(tempIndex, 1);
      } else {
        nextMessages[tempIndex] = {
          ...nextMessages[tempIndex],
          id: messageId,
          createdAt:
            typeof event.data.started_at === "string"
              ? event.data.started_at
              : nextMessages[tempIndex].createdAt,
        };
      }
    }

    const existingIndex = nextMessages.findIndex((message) => message.id === messageId);
    if (existingIndex !== -1) {
      const existing = nextMessages[existingIndex]!;
      const regenerating = event.data.regenerating === true;
      nextMessages[existingIndex] = {
        ...existing,
        status: "streaming",
        error: null,
        ...(regenerating
          ? {
              content: "",
              rawContent: "",
              blocks: [],
              structured: null,
              thinkingContent: "",
              metrics: undefined,
              agentSteps: [],
              timeline: [],
              mission: null,
              compaction: null,
              artifacts: [],
              mediaStatus: undefined,
            }
          : {}),
      };
      return {
        ...state,
        currentConversationId:
          typeof event.data.conversation_id === "string"
            ? event.data.conversation_id
            : state.currentConversationId,
        activeAssistantId: messageId,
        isStreaming: true,
        messages: nextMessages,
      };
    }
    return {
      ...state,
      currentConversationId:
        typeof event.data.conversation_id === "string"
          ? event.data.conversation_id
          : state.currentConversationId,
      activeAssistantId: messageId,
      isStreaming: true,
      messages: [
        ...nextMessages,
        {
          id: messageId,
          role: "assistant",
          content: "",
          rawContent: "",
          createdAt:
            typeof event.data.started_at === "string"
              ? event.data.started_at
              : new Date().toISOString(),
          status: "streaming",
          blocks: [],
          structured: null,
          error: null,
          mission: null,
        },
      ],
    };
  }

  const assistantId = state.activeAssistantId;
  if (!assistantId) {
    return state;
  }
  const index = state.messages.findIndex((message) => message.id === assistantId);
  if (index === -1) return state;

  const current = state.messages[index]!;
  const nextMessages = [...state.messages];
  const nextMission = updateMissionCanvas(current.mission, event);
  const compactionFromEvent = readConversationCompactionState(
    (event.data as Record<string, unknown>).compaction_state,
  );
  const nextCompaction = compactionFromEvent ?? current.compaction ?? null;

  // Build or Update Timeline
  const timelineStep = mapEventToTimelineStep(event);
  let nextTimeline = [...(current.timeline ?? [])];
  if (timelineStep) {
    nextTimeline = upsertTimelineStep(nextTimeline, timelineStep, current.readFilesContents);
  }

  if (
    event.event === "delta" ||
    (event.event === "lane_delta" &&
      (event.data.lane_type === "main_chat" || !state.activeAssistantId))
  ) {
    const rawChunk = String(event.data.text ?? "");
    const combinedRawContent = appendStreamingText(current.rawContent, rawChunk);
    const rawContent = removeQuestionFromContent(
      combinedRawContent,
      current.userQuestionPrompt ?? "",
    );
    const metrics = { ...(current.metrics || {}) };
    const totalTokens = estimateTokens(rawContent) + estimateTokens(current.thinkingContent ?? "");
    metrics.totalTokens = totalTokens;

    const extracted = extractThinking(rawContent);

    nextMessages[index] = {
      ...current,
      rawContent,
      // A normal delta is user-visible answer content. Only explicit
      // `thinking` stream events may add content to Thinking & Activity.
      // We still remove accidental <think> markup from the answer, but do
      // not persist or display that leaked provider text as activity.
      thinkingContent: current.thinkingContent,
      content: normalizeMarkdown(extracted.text, { streaming: true }),
      status: "streaming",
      metrics,
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "replace") {
    const content = removeQuestionFromContent(
      String(event.data.content ?? ""),
      current.userQuestionPrompt ?? "",
    );
    const extracted = extractThinking(content);
    nextMessages[index] = {
      ...current,
      rawContent: content,
      thinkingContent: extracted.thinking || current.thinkingContent,
      content: normalizeMarkdown(extracted.text, { streaming: state.isStreaming }),
      structured: (event.data.structured as StructuredAnswerShape | null | undefined) ?? null,
      status: state.isStreaming ? "streaming" : "ready",
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "model_message") {
    nextMessages[index] = {
      ...current,
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "artifact") {
    const rawArtifact =
      event.data.artifact && typeof event.data.artifact === "object"
        ? (event.data.artifact as Record<string, unknown>)
        : null;
    if (!rawArtifact) return state;
    const artifact: DeepSpaceMediaArtifact = {
      id: String(rawArtifact.id ?? ""),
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
      ].includes(String(rawArtifact.kind))
        ? (rawArtifact.kind as DeepSpaceMediaArtifact["kind"])
        : "file",
      status:
        rawArtifact.status === "pending" || rawArtifact.status === "failed"
          ? rawArtifact.status
          : "ready",
      title: String(rawArtifact.title ?? "Generated media"),
      content_type: String(rawArtifact.content_type ?? "application/octet-stream"),
      size_bytes: typeof rawArtifact.size_bytes === "number" ? rawArtifact.size_bytes : 0,
      url: String(rawArtifact.url ?? ""),
    };
    if (!artifact.id || !artifact.url) return state;
    nextMessages[index] = {
      ...current,
      artifacts: [...(current.artifacts ?? []).filter((item) => item.id !== artifact.id), artifact],
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "media_status") {
    const phase = String(event.data.phase ?? "");
    if (!(["queued", "generating", "uploading", "ready", "failed"] as string[]).includes(phase)) {
      return state;
    }
    nextMessages[index] = {
      ...current,
      mediaStatus: {
        phase: phase as "queued" | "generating" | "uploading" | "ready" | "failed",
        message: String(event.data.message ?? "Working with media."),
        ...(typeof event.data.artifact_id === "string"
          ? { artifactId: event.data.artifact_id }
          : {}),
      },
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "workspace_files") {
    const incoming = normalizeWorkspaceFiles(event.data.files);
    if (!incoming?.length) return state;
    nextMessages[index] = {
      ...current,
      workspaceFiles: mergeWorkspaceFiles(current.workspaceFiles, incoming),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (
    event.event === "table" ||
    event.event === "chart" ||
    event.event === "card" ||
    event.event === "diagram"
  ) {
    nextMessages[index] = {
      ...current,
      blocks: mergeUniqueBlocks(
        current.blocks ?? [],
        normalizeIncomingBlock({
          ...(event.data as Omit<StructuredBlock, "type">),
          type: event.event,
        } as StructuredBlock),
      ),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (
    event.event === "thinking" ||
    ((event.event === "lane_thinking" || event.event === "lane_agent_thinking") &&
      (event.data.lane_type === "main_chat" || !state.activeAssistantId))
  ) {
    const rawChunk = String(event.data.text ?? "");
    const chunk = getStreamingSuffix(current.thinkingContent, rawChunk);
    if (!chunk) return state;
    const turnIndex = typeof event.data.turn_index === "number" ? event.data.turn_index : undefined;
    const stepId = String(event.data.step_id ?? "");
    const nextSteps = [...(current.agentSteps ?? [])];

    // Find the most recent thinking step for this turn to append to
    // This allows multiple thinking steps per turn (one per step_id)
    // Thinking is streamed in many tiny provider chunks. Keep one
    // consolidated thought for the turn instead of rendering one row
    // per token/chunk (which produced dozens of "Thought for 1ms" rows).
    const lastThinkingIndex = nextSteps.length - 1;
    const thinkingStepIdx =
      lastThinkingIndex >= 0 && nextSteps[lastThinkingIndex]?.type === "thinking"
        ? lastThinkingIndex
        : -1;

    if (thinkingStepIdx !== -1) {
      const existingThinkingStep = nextSteps[thinkingStepIdx]!;
      nextSteps[thinkingStepIdx] = {
        ...existingThinkingStep,
        plan: appendStreamingText(existingThinkingStep.plan, chunk),
        toolOutput: appendStreamingText(existingThinkingStep.toolOutput, chunk),
      };
    } else {
      const thinkingStepIndex = nextSteps.filter((step) => step.type === "thinking").length;
      nextSteps.push({
        id: `thinking_${current.id}_${stepId || thinkingStepIndex}`,
        stepId,
        type: "thinking",
        status: "running",
        startedAt: new Date().toISOString(),
        plan: chunk,
        toolOutput: chunk,
        turnIndex,
      });
    }

    const metrics = { ...(current.metrics || {}) };
    const nextThinkingContent = appendStreamingText(current.thinkingContent, chunk);
    const totalTokens =
      estimateTokens(current.rawContent ?? "") + estimateTokens(nextThinkingContent);
    metrics.totalTokens = totalTokens;

    nextMessages[index] = {
      ...current,
      thinkingContent: nextThinkingContent,
      agentSteps: nextSteps,
      timeline: nextTimeline,
      metrics,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "error") {
    const nextSteps = (current.agentSteps ?? []).map((s) => {
      if (s.status === "running" || s.status === "awaiting_approval") {
        return { ...s, status: "failed" as const };
      }
      return s;
    });
    nextTimeline = finalizeTimelineSteps(nextTimeline, nowIso(), "failed", false) ?? nextTimeline;
    nextMessages[index] = {
      ...current,
      status: "error",
      error: {
        code: String(event.data.code ?? "STREAM_ERROR"),
        message: String(event.data.message ?? "The assistant failed to answer."),
        category: ["provider", "request", "tool", "runtime", "ui"].includes(
          String(event.data.error_category),
        )
          ? (String(event.data.error_category) as
              | "provider"
              | "request"
              | "tool"
              | "runtime"
              | "ui")
          : "runtime",
      },
      agentSteps: nextSteps,
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
    return {
      ...state,
      messages: nextMessages,
      activeAssistantId: null,
      isStreaming: false,
      streamError: {
        code: String(event.data.code ?? "STREAM_ERROR"),
        message: String(event.data.message ?? "The assistant failed to answer."),
        category: ["provider", "request", "tool", "runtime", "ui"].includes(
          String(event.data.error_category),
        )
          ? (String(event.data.error_category) as
              | "provider"
              | "request"
              | "tool"
              | "runtime"
              | "ui")
          : "runtime",
      },
    };
  } else if (event.event === "done") {
    const finishedAt = nowIso();
    const doneStatus = String(event.data.status ?? "");
    const isAwaitingUser = doneStatus === "awaiting_user";
    const isAwaitingApproval = doneStatus === "awaiting_approval";
    const nextSteps = (current.agentSteps ?? []).map((s) => {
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
        !(isAwaitingUser && isPendingQuestion) &&
        !(isAwaitingApproval && isPendingApproval)
      ) {
        return finalizeAgentStep(s, finishedAt, "completed");
      }
      return s;
    });
    nextTimeline =
      finalizeTimelineSteps(
        nextTimeline,
        finishedAt,
        "completed",
        isAwaitingUser,
        isAwaitingApproval,
      ) ?? nextTimeline;
    nextMessages[index] = {
      ...current,
      status: "ready",
      agentSteps: nextSteps,
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
    return {
      ...state,
      messages: nextMessages,
      activeAssistantId: null,
      isStreaming: false,
    };
  } else if (event.event === "meta") {
    const meta = event.data as Record<string, unknown>;
    const modelName = typeof meta.model_name === "string" ? meta.model_name : undefined;
    const providerType = typeof meta.provider_type === "string" ? meta.provider_type : undefined;
    const contextLimit = readContextLimit(meta);
    nextMessages[index] = {
      ...current,
      metrics: {
        ...current.metrics,
        modelName,
        providerType,
        contextLimit: contextLimit ?? undefined,
      },
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
    return {
      ...state,
      messages: nextMessages,
      currentConversationId:
        typeof meta.conversation_id === "string"
          ? meta.conversation_id
          : state.currentConversationId,
      lastModelName: modelName || state.lastModelName,
      lastProviderType: providerType || state.lastProviderType,
      lastContextLimit: contextLimit ?? null,
    };
  } else if (event.event === "metrics") {
    nextMessages[index] = {
      ...current,
      metrics: {
        ...current.metrics,
        ...(event.data as MessageMetrics),
      },
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "lifecycle") {
    const phase = String(event.data.phase ?? "working");
    const unavailable = phase === "provider_unavailable";
    const modelName =
      typeof event.data.modelName === "string" && event.data.modelName
        ? event.data.modelName
        : undefined;
    const toolName =
      phase === "resolving_provider"
        ? "DeepSpace Router"
        : phase === "provider_ready"
          ? modelName || "DeepSpace Gateway"
          : phase === "finalizing"
            ? "Session Store"
            : "DeepSpace";

    const step: AgentStep = {
      id: `lifecycle_${phase}_${Date.now()}`,
      type: "observing",
      toolName,
      toolOutput: String(event.data.message ?? phase),
      status: unavailable ? "failed" : "completed",
      startedAt: nowIso(),
      completedAt: nowIso(),
      data: { phase, ...(typeof event.data === "object" && event.data ? event.data : {}) },
    };
    nextMessages[index] = {
      ...current,
      agentSteps: [...(current.agentSteps ?? []), step],
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
    return { ...state, messages: nextMessages };
  } else if (event.event === "agent_status") {
    return state;
  } else if (event.event === "agent_plan") {
    const step: AgentStep = {
      id: `step_${Date.now()}`,
      type: "plan",
      stepId: String(event.data.step_id ?? ""),
      plan: String(event.data.plan ?? ""),
      tools: (event.data.tools as string[]) ?? [],
      stepNumber: Number(event.data.step_number ?? 0),
      status: "completed",
      startedAt: new Date().toISOString(),
      turnIndex: typeof event.data.turn_index === "number" ? event.data.turn_index : undefined,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: [...(current.agentSteps ?? []), step],
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
    return { ...state, messages: nextMessages, isAgentMode: true };
  } else if (event.event === "tool_start") {
    const turnIndex = typeof event.data.turn_index === "number" ? event.data.turn_index : undefined;
    const toolName = String(event.data.tool_name ?? "");
    const toolInput = (event.data.tool_input as Record<string, unknown>) ?? {};
    const path = typeof toolInput.path === "string" ? toolInput.path : "";
    const oldContent = path ? (current.readFilesContents?.[path] ?? "") : "";
    let previewDiffStats: AgentStep["diffStats"] = undefined;

    const isUnifiedWrite =
      toolName === "write" || toolName === "write_file" || toolName === "file_write";
    const isUnifiedEdit =
      toolName === "edit" || toolName === "edit_file" || toolName === "file_edit";

    if (path && isUnifiedWrite) {
      const newContent = typeof toolInput.content === "string" ? toolInput.content : "";
      if (newContent) {
        const diffResult = computeLineDiff(oldContent, newContent);
        previewDiffStats = {
          path,
          additions: diffResult.additions,
          deletions: diffResult.deletions,
          diffLines: diffResult.diffLines,
        };
      }
    } else if (path && isUnifiedEdit) {
      const oldString = typeof toolInput.old_string === "string" ? toolInput.old_string : "";
      const newString = typeof toolInput.new_string === "string" ? toolInput.new_string : "";
      const previewBase = oldContent || oldString;
      const newContent =
        oldContent && oldString && oldContent.includes(oldString)
          ? oldContent.replace(oldString, newString)
          : newString;
      if (previewBase || newContent) {
        const diffResult = computeLineDiff(previewBase, newContent);
        previewDiffStats = {
          path,
          additions: diffResult.additions,
          deletions: diffResult.deletions,
          diffLines: diffResult.diffLines,
        };
      }
    }

    const step: AgentStep = {
      id: `step_${Date.now()}`,
      type: "tool_start",
      stepId: String(event.data.step_id ?? ""),
      toolName,
      toolInput,
      permissionLevel: String(event.data.permission_level ?? "auto"),
      status: "running",
      startedAt: String(event.data.started_at ?? new Date().toISOString()),
      step_id: String(event.data.step_id ?? ""),
      tool_id: String(event.data.tool_id ?? ""),
      turnIndex,
      diffStats: previewDiffStats,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: upsertAgentStep(current.agentSteps ?? [], step),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "tool_delta") {
    const toolName = String(event.data.tool_name ?? "");
    const toolId = String(event.data.tool_id ?? "");
    const stepId = String(event.data.step_id ?? "");
    const toolInput = (event.data.tool_input as Record<string, unknown>) ?? {};
    const text = formatToolDeltaChunk(String(event.data.text ?? ""), event.data.stream);
    const turnIndex = typeof event.data.turn_index === "number" ? event.data.turn_index : undefined;
    const stepKey = String(
      event.data.step_id ??
        event.data.tool_id ??
        event.data.approval_id ??
        event.data.mission_id ??
        turnIndex ??
        current.agentSteps?.length ??
        0,
    );
    const step: AgentStep = {
      id: `permission_${current.id}_${stepKey}`,
      type: "tool_start",
      stepId,
      toolName,
      toolInput,
      toolOutput: text,
      status: "running",
      startedAt: new Date().toISOString(),
      step_id: stepId,
      tool_id: toolId,
      turnIndex,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: upsertAgentStep(current.agentSteps ?? [], step),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (
    event.event === "agent_testing" ||
    event.event === "agent_verifying" ||
    event.event === "agent_self_correct"
  ) {
    const step: AgentStep = {
      id: `step_${Date.now()}`,
      type: event.event,
      stepId: String(event.data.step_id ?? ""),
      toolName: String(event.data.tool_name ?? ""),
      toolInput: (event.data.tool_input as Record<string, unknown>) ?? {},
      toolOutput: String(event.data.output ?? ""),
      success: typeof event.data.success === "boolean" ? event.data.success : undefined,
      durationMs: typeof event.data.duration_ms === "number" ? event.data.duration_ms : undefined,
      status: event.event === "agent_self_correct" ? "failed" : "completed",
      startedAt: String(event.data.started_at ?? new Date().toISOString()),
      completedAt: String(event.data.completed_at ?? new Date().toISOString()),
      step_id: String(event.data.step_id ?? ""),
      tool_id: String(event.data.tool_id ?? ""),
      turnIndex: typeof event.data.turn_index === "number" ? event.data.turn_index : undefined,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: upsertAgentStep(current.agentSteps ?? [], step),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "tool_result") {
    const toolName = String(event.data.tool_name ?? "");
    const toolId = String(event.data.tool_id ?? "");
    const stepId = String(event.data.step_id ?? "");
    const toolInput = (event.data.tool_input as Record<string, unknown>) ?? {};
    const output = String(event.data.output ?? "");
    const success =
      Boolean(event.data.success) && !event.data.guard_refusal && !isToolOutputFailure(output);

    const readFilesContents = { ...(current.readFilesContents ?? {}) };
    let diffStats: AgentStep["diffStats"] = undefined;

    const path = typeof toolInput.path === "string" ? toolInput.path : "";
    const target = typeof toolInput.target === "string" ? toolInput.target : "";

    const isUnifiedRead = toolName === "read";
    const isReadLike =
      toolName === "read_file" ||
      toolName === "file_read" ||
      toolName === "fs_read" ||
      (isUnifiedRead && target !== "library" && target !== "memory" && target !== "note");

    if (success && path) {
      if (isReadLike) {
        const headerMatch = output.match(/^READ .*?:\s*\n\n/);
        const content = headerMatch ? output.slice(headerMatch[0].length) : output;
        readFilesContents[path] = content;
      } else if (isWriteDiffToolName(toolName) || isEditDiffToolName(toolName)) {
        diffStats = deriveDiffStatsForTool(
          toolName,
          toolInput,
          event.data,
          path,
          readFilesContents,
        );
      }
    }

    const step: AgentStep = {
      id: `step_${Date.now()}`,
      type: "tool_result",
      stepId,
      toolName,
      toolInput,
      toolOutput: output,
      success,
      durationMs: Number(event.data.duration_ms ?? 0),
      status: success ? "completed" : "failed",
      startedAt: new Date().toISOString(),
      completedAt: String(event.data.completed_at ?? new Date().toISOString()),
      step_id: stepId,
      tool_id: toolId,
      turnIndex: typeof event.data.turn_index === "number" ? event.data.turn_index : undefined,
      diffStats,
    };
    nextMessages[index] = {
      ...current,
      readFilesContents,
      agentSteps: upsertAgentStep(current.agentSteps ?? [], step),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "observing") {
    // `observing` was a descriptive companion event for a different tool,
    // not a call to the real `observe` function. Ignore it entirely.
    return state;
  } else if (event.event === "tool_error") {
    const step: AgentStep = {
      id: `step_${Date.now()}`,
      type: "tool_error",
      stepId: String(event.data.step_id ?? ""),
      toolOutput: String(event.data.error ?? ""),
      status: "failed",
      startedAt: new Date().toISOString(),
      turnIndex: typeof event.data.turn_index === "number" ? event.data.turn_index : undefined,
      data: event.data,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: upsertAgentStep(current.agentSteps ?? [], step),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "permission_granted" || event.event === "permission_denied") {
    const approvalId = String(event.data.approval_id ?? "");
    const toolId = String(event.data.tool_id ?? "");
    const nextSteps: AgentStep[] = (current.agentSteps ?? []).map((step) => {
      const matchesApproval = approvalId && String(step.data?.approval_id ?? "") === approvalId;
      const matchesTool = toolId && String(step.tool_id ?? step.toolId ?? "") === toolId;
      if (!matchesApproval && !matchesTool) return step;
      return {
        ...step,
        status: (event.event === "permission_granted"
          ? "running"
          : "failed") as AgentStep["status"],
        completedAt: event.event === "permission_denied" ? new Date().toISOString() : undefined,
      };
    });
    nextMessages[index] = {
      ...current,
      agentSteps: nextSteps,
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "permission_request" || event.event === "approval_request") {
    const turnIndex = typeof event.data.turn_index === "number" ? event.data.turn_index : undefined;
    const step: AgentStep = {
      id: `step_${Date.now()}`,
      type: "permission_request",
      stepId: String(event.data.step_id ?? event.data.lane_id ?? ""),
      toolName: String(event.data.tool_name ?? ""),
      toolInput: (event.data.tool_input as Record<string, unknown>) ?? {},
      permissionLevel: String(event.data.permission_level ?? "approval"),
      status: "awaiting_approval",
      startedAt: new Date().toISOString(),
      step_id: String(event.data.step_id ?? event.data.lane_id ?? ""),
      tool_id: String(event.data.tool_id ?? event.data.mission_id ?? ""),
      data: event.data,
      turnIndex,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: upsertAgentStep(current.agentSteps ?? [], step),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "ask_user_question") {
    const turnIndex = typeof event.data.turn_index === "number" ? event.data.turn_index : undefined;
    const stepKey = String(
      event.data.question_id ??
        event.data.step_id ??
        event.data.tool_id ??
        event.data.mission_id ??
        turnIndex ??
        current.agentSteps?.length ??
        0,
    );
    const step: AgentStep = {
      id: `question_${current.id}_${stepKey}`,
      type: "ask_user_question",
      stepId: String(event.data.step_id ?? ""),
      toolName: String(event.data.tool_name ?? "ask_user_question"),
      toolInput: (event.data.tool_input as Record<string, unknown>) ?? {},
      permissionLevel: String(event.data.permission_level ?? "clarification"),
      status: "awaiting_approval",
      startedAt: new Date().toISOString(),
      step_id: String(event.data.step_id ?? ""),
      tool_id: String(event.data.tool_id ?? ""),
      data: event.data,
      turnIndex,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: upsertAgentStep(current.agentSteps ?? [], step),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "plan_submitted") {
    const turnIndex = typeof event.data.turn_index === "number" ? event.data.turn_index : undefined;
    const stepKey = String(
      event.data.plan_id ?? event.data.step_id ?? event.data.tool_id ?? turnIndex ?? 0,
    );
    const step: AgentStep = {
      id: `plan_${current.id}_${stepKey}`,
      type: "plan_submitted",
      stepId: String(event.data.step_id ?? ""),
      toolName: "plan_submit",
      toolId: String(event.data.tool_id ?? ""),
      status: "awaiting_approval",
      startedAt: new Date().toISOString(),
      step_id: String(event.data.step_id ?? ""),
      tool_id: String(event.data.tool_id ?? ""),
      data: event.data,
      turnIndex,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: upsertAgentStep(current.agentSteps ?? [], step),
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "step_summary") {
    const step: AgentStep = {
      id: `step_${Date.now()}`,
      type: "plan",
      plan: String(event.data.message ?? ""),
      status: "completed",
      startedAt: new Date().toISOString(),
      turnIndex: typeof event.data.turn_index === "number" ? event.data.turn_index : undefined,
    };
    nextMessages[index] = {
      ...current,
      agentSteps: [...(current.agentSteps ?? []), step],
      timeline: nextTimeline,
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (event.event === "subagent_activity") {
    nextMessages[index] = {
      ...current,
      subagentTimelines: upsertSubagentActivity(current.subagentTimelines ?? [], event.data),
      mission: nextMission,
      compaction: nextCompaction,
    };
  } else if (
    nextMission !== current.mission ||
    timelineStep !== null ||
    nextCompaction !== current.compaction
  ) {
    nextMessages[index] = {
      ...current,
      mission: nextMission,
      timeline: nextTimeline,
      compaction: nextCompaction,
    };
  }

  return {
    ...state,
    messages: nextMessages,
  };
}
