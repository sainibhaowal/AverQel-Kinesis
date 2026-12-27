import type { ReasoningTraceData } from "@/app/dashboard/query/_components/panels/ReasoningTrace";

import {
  createClientMessageId,
  extractArtifactsFromContent,
  parseStructuredAnswer,
  structuredAnswerToMarkdown,
  type CitationItem,
  type QueryHistoryMessage,
  type QueryStatusEntry,
  type QueryAgentEvent,
  type QueryHistoryVersion,
  type QueryStreamEvent,
  type QueryThreadMessage,
  type QueryThreadMessageVersion,
  type StructuredAnswerShape,
  type StructuredBlock,
  estimateTokens,
} from "../stream-protocol";
import { normalizeMarkdown } from "../markdown";

export interface QueryThreadState {
  messages: QueryThreadMessage[];
  messageIndex: Map<string, number>;
  currentConversationId: string | null;
  activeAssistantId: string | null;
  isStreaming: boolean;
  streamError: { code: string; message: string } | null;
  lastModelName: string | null;
}

export type QueryThreadAction =
  | { type: "load_history"; conversationId: string; messages: QueryHistoryMessage[] }
  | { type: "reset_thread" }
  | { type: "submit_query"; query: string }
  | { type: "start_regenerate"; assistantMessageId: string }
  | { type: "start_edit"; messageId: string }
  | { type: "cancel_edit"; messageId: string }
  | { type: "update_edit_draft"; messageId: string; value: string }
  | { type: "commit_user_edit"; messageId: string; content: string }
  | { type: "activate_version"; messageId: string; versionId: string }
  | { type: "delete_message_local"; messageId: string }
  | { type: "stream_interrupted" }
  | { type: "stream_event"; event: QueryStreamEvent }
  | { type: "stream_finished" }
  | { type: "stream_failed"; error: { code: string; message: string } };

export const initialQueryThreadState: QueryThreadState = {
  messages: [],
  messageIndex: new Map(),
  currentConversationId: null,
  activeAssistantId: null,
  isStreaming: false,
  streamError: null,
  lastModelName: null,
};

export function mergeUniqueCitations(
  existing: CitationItem[],
  incoming: CitationItem,
): CitationItem[] {
  if (existing.some((item) => item.chunk_id === incoming.chunk_id)) {
    return existing;
  }
  return [...existing, incoming];
}

export function mergeUniqueBlocks(
  existing: StructuredBlock[],
  incoming: StructuredBlock,
): StructuredBlock[] {
  const index = existing.findIndex(
    (block) => block.id === incoming.id && block.type === incoming.type,
  );
  if (index === -1) {
    return [...existing, incoming];
  }
  const current = existing[index];
  if (JSON.stringify(current) === JSON.stringify(incoming)) {
    return existing;
  }
  const next = [...existing];
  next[index] = incoming;
  return next;
}

export function normalizeIncomingBlock(incoming: StructuredBlock): StructuredBlock {
  if (incoming.type !== "diagram") {
    return incoming;
  }

  return {
    ...incoming,
    diagram_type: incoming.diagram_type ?? "mermaid_flowchart",
    source: incoming.source ?? "mermaid",
    syntax: incoming.syntax ?? "",
    description: incoming.description ?? "",
  };
}

export function normalizeDetail(v?: string): string {
  return v ?? "";
}

export function normalizeAgentEvents(value: unknown): QueryAgentEvent[] {
  if (!Array.isArray(value)) return [];
  const allowedKinds = new Set<QueryAgentEvent["kind"]>([
    "turn_start",
    "thinking",
    "tool_call",
    "tool_result",
    "agent_start",
    "agent_end",
    "answer",
    "error",
  ]);
  return value
    .filter(
      (entry): entry is Record<string, unknown> => typeof entry === "object" && entry !== null,
    )
    .map((entry, index) => {
      const kind = typeof entry.kind === "string" ? entry.kind : "thinking";
      const status = entry.status;
      const metadata =
        entry.metadata && typeof entry.metadata === "object"
          ? (entry.metadata as Record<string, unknown>)
          : {};
      return {
        id: typeof entry.id === "string" ? entry.id : `agent-event-${index}`,
        sequence: typeof entry.sequence === "number" ? entry.sequence : index,
        kind: allowedKinds.has(kind as QueryAgentEvent["kind"])
          ? (kind as QueryAgentEvent["kind"])
          : "thinking",
        status:
          status === "pending" ||
          status === "running" ||
          status === "completed" ||
          status === "error"
            ? (status as QueryAgentEvent["status"])
            : "completed",
        title: typeof entry.title === "string" ? entry.title : "Query activity",
        detail: typeof entry.detail === "string" ? entry.detail : undefined,
        toolName:
          typeof entry.toolName === "string"
            ? entry.toolName
            : typeof entry.tool_name === "string"
              ? entry.tool_name
              : undefined,
        toolInput:
          typeof entry.toolInput === "string"
            ? entry.toolInput
            : typeof entry.tool_input === "string"
              ? entry.tool_input
              : undefined,
        toolOutput:
          typeof entry.toolOutput === "string"
            ? entry.toolOutput
            : typeof entry.tool_output === "string"
              ? entry.tool_output
              : undefined,
        toolCallId:
          typeof entry.toolCallId === "string"
            ? entry.toolCallId
            : typeof entry.tool_call_id === "string"
              ? entry.tool_call_id
              : undefined,
        agentId:
          typeof entry.agentId === "string"
            ? entry.agentId
            : typeof entry.agent_id === "string"
              ? entry.agent_id
              : undefined,
        parentAgentId:
          typeof entry.parentAgentId === "string"
            ? entry.parentAgentId
            : typeof entry.parent_agent_id === "string"
              ? entry.parent_agent_id
              : undefined,
        parentToolCallId:
          typeof entry.parentToolCallId === "string"
            ? entry.parentToolCallId
            : typeof entry.parent_tool_call_id === "string"
              ? entry.parent_tool_call_id
              : undefined,
        startedAt:
          typeof entry.startedAt === "string"
            ? entry.startedAt
            : typeof entry.started_at === "string"
              ? entry.started_at
              : undefined,
        completedAt:
          typeof entry.completedAt === "string"
            ? entry.completedAt
            : typeof entry.completed_at === "string"
              ? entry.completed_at
              : undefined,
        durationMs:
          typeof entry.durationMs === "number"
            ? entry.durationMs
            : typeof entry.duration_ms === "number"
              ? entry.duration_ms
              : undefined,
        metadata,
      };
    })
    .sort((a, b) => a.sequence - b.sequence);
}

export function upsertAgentEvent(
  events: QueryAgentEvent[],
  incoming: QueryAgentEvent,
): QueryAgentEvent[] {
  const index = events.findIndex((event) => event.id === incoming.id);
  if (index === -1) {
    return [...events, incoming].sort((a, b) => a.sequence - b.sequence);
  }
  const next = [...events];
  next[index] = { ...events[index], ...incoming };
  return next;
}

export function coerceMetrics(value: unknown): QueryThreadMessageVersion["metrics"] {
  return value && typeof value === "object"
    ? (value as QueryThreadMessageVersion["metrics"])
    : undefined;
}

export function normalizeStatusHistory(value: unknown): QueryStatusEntry[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter(
      (entry): entry is Record<string, unknown> => typeof entry === "object" && entry !== null,
    )
    .map((entry) => {
      const state = entry.state;
      return {
        code: typeof entry.code === "string" ? entry.code : undefined,
        label: typeof entry.label === "string" ? entry.label : "Activity",
        state:
          state === "pending" || state === "running" || state === "completed" || state === "error"
            ? state
            : "completed",
        detail: typeof entry.detail === "string" ? entry.detail : undefined,
        timestamp: typeof entry.timestamp === "string" ? entry.timestamp : undefined,
        durationMs:
          typeof entry.durationMs === "number"
            ? entry.durationMs
            : typeof entry.duration_ms === "number"
              ? entry.duration_ms
              : undefined,
        activityKind:
          entry.activityKind === "tool" ||
          entry.activityKind === "commentary" ||
          entry.activityKind === "agent"
            ? entry.activityKind
            : entry.activity_kind === "tool" ||
                entry.activity_kind === "commentary" ||
                entry.activity_kind === "agent"
              ? entry.activity_kind
              : undefined,
        toolName:
          typeof entry.toolName === "string"
            ? entry.toolName
            : typeof entry.tool_name === "string"
              ? entry.tool_name
              : undefined,
        toolRequest:
          typeof entry.toolRequest === "string"
            ? entry.toolRequest
            : typeof entry.tool_request === "string"
              ? entry.tool_request
              : undefined,
        toolResult:
          typeof entry.toolResult === "string"
            ? entry.toolResult
            : typeof entry.tool_result === "string"
              ? entry.tool_result
              : undefined,
        toolCallId:
          typeof entry.toolCallId === "string"
            ? entry.toolCallId
            : typeof entry.tool_call_id === "string"
              ? entry.tool_call_id
              : undefined,
        agentId:
          typeof entry.agentId === "string"
            ? entry.agentId
            : typeof entry.agent_id === "string"
              ? entry.agent_id
              : undefined,
        parentToolCallId:
          typeof entry.parentToolCallId === "string"
            ? entry.parentToolCallId
            : typeof entry.parent_tool_call_id === "string"
              ? entry.parent_tool_call_id
              : undefined,
      };
    });
}

export function appendStatusEntry(
  history: QueryThreadMessageVersion["statusHistory"],
  entry: QueryStatusEntry,
): QueryThreadMessageVersion["statusHistory"] {
  if (entry.code) {
    const index = history.findIndex((previous) => previous.code === entry.code);
    if (index >= 0) {
      const previous = history[index];
      if (
        previous.label === entry.label &&
        previous.state === entry.state &&
        normalizeDetail(previous.detail) === normalizeDetail(entry.detail) &&
        previous.toolResult === entry.toolResult
      ) {
        return history;
      }
      return history.map((previousEntry, itemIndex) =>
        itemIndex === index ? { ...previousEntry, ...entry } : previousEntry,
      );
    }
  }
  return [...history, entry];
}

export function createInitialStatusEntry(timestamp: string): QueryStatusEntry {
  return {
    code: "retrieval",
    label: "Retrieving Evidence",
    state: "running",
    detail: "Starting query pipeline",
    timestamp,
  };
}

export function buildMessageIndex(messages: QueryThreadMessage[]): Map<string, number> {
  const map = new Map<string, number>();
  messages.forEach((msg, index) => map.set(msg.id, index));
  return map;
}

export function parseAssistantContent(raw: string): {
  content: string;
  structured: StructuredAnswerShape | null;
} {
  const structured = parseStructuredAnswer(raw);
  if (!structured) {
    return { content: normalizeMarkdown(raw), structured: null };
  }
  return { content: structuredAnswerToMarkdown(structured), structured };
}

export function coerceTrace(
  metadata: Record<string, unknown> | undefined,
): ReasoningTraceData | null {
  const candidate = metadata?.reasoning_trace;
  if (!candidate || typeof candidate !== "object") {
    return null;
  }
  return candidate as ReasoningTraceData;
}

export function versionFromHistory(
  role: "user" | "assistant",
  version: QueryHistoryVersion,
): QueryThreadMessageVersion {
  const metadata = (version.metadata_json ?? {}) as Record<string, unknown>;
  const structuredFromMetadata =
    role === "assistant" &&
    metadata.structured_answer &&
    typeof metadata.structured_answer === "object"
      ? (metadata.structured_answer as StructuredAnswerShape)
      : null;
  const assistantPayload =
    role === "assistant"
      ? structuredFromMetadata
        ? {
            content: structuredAnswerToMarkdown(structuredFromMetadata),
            structured: structuredFromMetadata,
          }
        : parseAssistantContent(version.content)
      : { content: version.content, structured: null };

  return {
    id: version.id,
    versionIndex: version.version_index,
    sourceType: version.source_type,
    createdAt: version.created_at,
    content: assistantPayload.content,
    rawContent: version.content,
    citations: Array.isArray(metadata.citations) ? (metadata.citations as CitationItem[]) : [],
    blocks: Array.isArray(metadata.blocks) ? (metadata.blocks as StructuredBlock[]) : [],
    artifacts: extractArtifactsFromContent(assistantPayload.content),
    trace: coerceTrace(metadata),
    followups: Array.isArray(metadata.follow_up_suggestions)
      ? (metadata.follow_up_suggestions as string[])
      : [],
    statusHistory: normalizeStatusHistory(metadata.status_history),
    agentEvents: normalizeAgentEvents(metadata.agent_events),
    metrics: coerceMetrics(metadata.metrics),
    output: Array.isArray(metadata.output)
      ? (metadata.output as QueryThreadMessageVersion["output"])
      : [],
    files: Array.isArray(metadata.files)
      ? (metadata.files as QueryThreadMessageVersion["files"])
      : [],
    thinkingContent:
      metadata.thinking && typeof metadata.thinking === "object"
        ? String((metadata.thinking as Record<string, unknown>).content ?? "")
        : undefined,
    confidence: typeof metadata.confidence === "number" ? metadata.confidence : undefined,
    traceId: typeof metadata.trace_id === "string" ? metadata.trace_id : undefined,
    cached: typeof metadata.cached === "boolean" ? metadata.cached : undefined,
    searchDegraded:
      typeof metadata.search_degraded === "boolean" ? metadata.search_degraded : undefined,
    structured: assistantPayload.structured,
    error: null,
    status: "ready",
  };
}

export function applyVersionToMessage(
  message: QueryThreadMessage,
  version: QueryThreadMessageVersion,
): QueryThreadMessage {
  return {
    ...message,
    content: version.content,
    rawContent: version.rawContent,
    status: version.status,
    streamPhase: version.streamPhase,
    citations: version.citations,
    blocks: version.blocks,
    artifacts: version.artifacts,
    trace: version.trace,
    followups: version.followups,
    statusHistory: version.statusHistory,
    agentEvents: version.agentEvents ?? [],
    metrics: version.metrics,
    output: version.output,
    files: version.files,
    thinkingContent: version.thinkingContent,
    confidence: version.confidence,
    traceId: version.traceId,
    cached: version.cached,
    searchDegraded: version.searchDegraded,
    structured: version.structured,
    error: version.error,
    activeVersionId: version.id,
    activeVersionIndex: version.versionIndex,
    versionCount: message.versions.length,
  };
}

export function fromHistoryMessage(message: QueryHistoryMessage): QueryThreadMessage {
  const versions =
    message.versions && message.versions.length > 0
      ? [...message.versions]
          .sort((a, b) => a.version_index - b.version_index)
          .map((version) => versionFromHistory(message.role, version))
      : [
          versionFromHistory(message.role, {
            id: message.active_version_id ?? `${message.id}-v1`,
            version_index: message.active_version_index ?? 1,
            content: message.content,
            metadata_json: message.metadata_json,
            source_type: "initial",
            created_at: message.created_at,
          }),
        ];

  const activeVersion =
    versions.find((version) => version.id === message.active_version_id) ??
    versions.find((version) => version.versionIndex === (message.active_version_index ?? 1)) ??
    versions[versions.length - 1];

  return applyVersionToMessage(
    {
      id: message.id,
      role: message.role,
      content: "",
      rawContent: "",
      createdAt: message.created_at,
      status: "ready",
      citations: [],
      blocks: [],
      artifacts: [],
      trace: null,
      followups: [],
      statusHistory: [],
      agentEvents: [],
      output: [],
      files: [],
      thinkingContent: undefined,
      structured: null,
      error: null,
      activeVersionId: activeVersion?.id ?? null,
      activeVersionIndex: activeVersion?.versionIndex ?? 1,
      versionCount: versions.length,
      versions,
      isEditing: false,
      draftContent: message.role === "user" ? message.content : undefined,
    },
    activeVersion ?? versions[0],
  );
}

export function captureActiveVersion(message: QueryThreadMessage): QueryThreadMessageVersion {
  return {
    id: message.activeVersionId ?? `${message.id}-active`,
    versionIndex: message.activeVersionIndex,
    sourceType:
      message.versions.find((version) => version.id === message.activeVersionId)?.sourceType ??
      "initial",
    createdAt: message.createdAt,
    content: message.content,
    rawContent: message.rawContent ?? message.content,
    citations: message.citations,
    blocks: message.blocks,
    artifacts: message.artifacts,
    trace: message.trace,
    followups: message.followups,
    statusHistory: message.statusHistory,
    agentEvents: message.agentEvents,
    metrics: message.metrics,
    output: message.output,
    files: message.files,
    thinkingContent: message.thinkingContent,
    confidence: message.confidence,
    traceId: message.traceId,
    cached: message.cached,
    structured: message.structured,
    error: message.error,
    status: message.status,
    streamPhase: message.streamPhase,
  };
}

export function createUserMessage(query: string): QueryThreadMessage {
  const versionId = createClientMessageId("user");
  const version: QueryThreadMessageVersion = {
    id: versionId,
    versionIndex: 1,
    sourceType: "initial",
    createdAt: new Date().toISOString(),
    content: query,
    rawContent: query,
    citations: [],
    blocks: [],
    artifacts: [],
    trace: null,
    followups: [],
    statusHistory: [],
    agentEvents: [],
    output: [],
    files: [],
    thinkingContent: undefined,
    structured: null,
    error: null,
    status: "ready",
  };

  return {
    id: createClientMessageId("user"),
    role: "user",
    content: query,
    rawContent: query,
    createdAt: version.createdAt,
    status: "ready",
    citations: [],
    blocks: [],
    artifacts: [],
    trace: null,
    followups: [],
    statusHistory: [],
    agentEvents: [],
    output: [],
    files: [],
    thinkingContent: undefined,
    structured: null,
    error: null,
    activeVersionId: version.id,
    activeVersionIndex: 1,
    versionCount: 1,
    versions: [version],
    isEditing: false,
    draftContent: query,
  };
}

export function createAssistantPlaceholder(messageId?: string): QueryThreadMessage {
  const createdAt = new Date().toISOString();
  const versionId = createClientMessageId("assistant");
  const initialStatus = createInitialStatusEntry(createdAt);
  const version: QueryThreadMessageVersion = {
    id: versionId,
    versionIndex: 1,
    sourceType: "initial",
    createdAt,
    content: "",
    rawContent: "",
    citations: [],
    blocks: [],
    artifacts: [],
    trace: null,
    followups: [],
    statusHistory: [initialStatus],
    agentEvents: [],
    output: [],
    files: [],
    thinkingContent: undefined,
    structured: null,
    error: null,
    status: "streaming",
    streamPhase: "searching",
  };

  return {
    id: messageId ?? createClientMessageId("assistant"),
    role: "assistant",
    content: "",
    rawContent: "",
    createdAt,
    status: "streaming",
    streamPhase: "searching",
    citations: [],
    blocks: [],
    artifacts: [],
    trace: null,
    followups: [],
    statusHistory: version.statusHistory,
    agentEvents: [],
    output: [],
    files: [],
    structured: null,
    error: null,
    activeVersionId: versionId,
    activeVersionIndex: 1,
    versionCount: 1,
    versions: [version],
  };
}

export function updateMessage(
  state: QueryThreadState,
  messageId: string,
  updater: (message: QueryThreadMessage) => QueryThreadMessage,
): QueryThreadState {
  const idx = state.messageIndex.get(messageId);
  if (idx === undefined) {
    return state;
  }
  const current = state.messages[idx];
  if (!current) {
    return state;
  }
  const updated = updater(current);
  if (updated === current) {
    return state;
  }
  const messages = [...state.messages];
  messages[idx] = updated;
  return { ...state, messages };
}

export function updateActiveVersion(
  message: QueryThreadMessage,
  updater: (version: QueryThreadMessageVersion) => QueryThreadMessageVersion,
): QueryThreadMessage {
  const activeId = message.activeVersionId ?? message.versions[message.versions.length - 1]?.id;
  if (!activeId) {
    return message;
  }
  const index = message.versions.findIndex((version) => version.id === activeId);
  if (index === -1) {
    return message;
  }
  const currentVersion = message.versions[index];
  const nextVersion = updater(currentVersion);
  if (nextVersion === currentVersion) {
    return message;
  }
  const versions = [...message.versions];
  versions[index] = nextVersion;
  return applyVersionToMessage(
    { ...message, versions, versionCount: versions.length },
    nextVersion,
  );
}

export function appendAssistantVersion(
  message: QueryThreadMessage,
  sourceType: string,
): QueryThreadMessage {
  const nextVersionIndex =
    Math.max(0, ...message.versions.map((version) => version.versionIndex)) + 1;
  const createdAt = new Date().toISOString();
  const version: QueryThreadMessageVersion = {
    id: createClientMessageId("assistant"),
    versionIndex: nextVersionIndex,
    sourceType,
    createdAt,
    content: "",
    rawContent: "",
    citations: [],
    blocks: [],
    artifacts: [],
    trace: null,
    followups: [],
    statusHistory: [createInitialStatusEntry(createdAt)],
    agentEvents: [],
    output: [],
    files: [],
    structured: null,
    error: null,
    status: "streaming",
    streamPhase: "searching",
  };
  const versions = [...message.versions, version];
  return applyVersionToMessage({ ...message, versions, versionCount: versions.length }, version);
}

export function appendUserVersion(
  message: QueryThreadMessage,
  content: string,
): QueryThreadMessage {
  const version: QueryThreadMessageVersion = {
    ...captureActiveVersion(message),
    id: createClientMessageId("user"),
    versionIndex: Math.max(0, ...message.versions.map((item) => item.versionIndex)) + 1,
    sourceType: "user_edit",
    createdAt: new Date().toISOString(),
    content,
    rawContent: content,
    status: "ready",
    streamPhase: undefined,
    error: null,
  };
  const versions = [...message.versions, version];
  return applyVersionToMessage(
    {
      ...message,
      versions,
      versionCount: versions.length,
      isEditing: false,
      draftContent: content,
    },
    version,
  );
}

export function activateVersionById(
  message: QueryThreadMessage,
  versionId: string,
): QueryThreadMessage {
  const version = message.versions.find((item) => item.id === versionId);
  if (!version) {
    return message;
  }
  return applyVersionToMessage({ ...message }, version);
}

export function resolveTargetAssistantId(
  state: QueryThreadState,
  event: QueryStreamEvent,
): string | null {
  if (event.event === "start" && event.data.operation && event.data.operation !== "new_turn") {
    return event.data.message_id;
  }
  if (event.event === "meta" && event.data.message_id) {
    return event.data.message_id;
  }
  return state.activeAssistantId ?? findLastAssistantId(state.messages);
}

export function findLastAssistantId(messages: QueryThreadMessage[]): string | null {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    if (messages[i]?.role === "assistant") {
      return messages[i]!.id;
    }
  }
  return null;
}
