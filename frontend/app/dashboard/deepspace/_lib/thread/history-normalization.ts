import {
  type AgentStep,
  type StructuredBlock,
  type SubagentActivityTimeline,
  type TimelineStep,
} from "../streaming/deepspace-stream";
import { normalizeMarkdown } from "../modules/markdown";
import { TOOL_LABELS } from "../modules/constants";
import { computeStepDurationMs, isToolOutputFailure } from "./step-timing";
import { normalizeHistorySubagentTimelines } from "./timeline-steps";
import { compactAgentSteps, deriveDiffStatsForTool } from "./diff-stats";

export function extractThinking(content: string): { text: string; thinking: string } {
  const gemmaMatch = content.match(/<\|channel>thought\n?([\s\S]*?)<channel\|>\n?/);
  if (gemmaMatch) {
    const thinking = gemmaMatch[1]?.trim() ?? "";
    const text = content.replace(gemmaMatch[0], "").trim();
    return { text, thinking };
  }

  let text = "";
  let thinking = "";
  let i = 0;
  let inThink = false;
  const thinkOpen = "<think>";
  const thinkClose = "</think>";

  while (i < content.length) {
    if (!inThink) {
      const start = content.indexOf(thinkOpen, i);
      if (start === -1) {
        text += content.slice(i);
        break;
      }
      text += content.slice(i, start);
      inThink = true;
      i = start + thinkOpen.length;
    } else {
      const end = content.indexOf(thinkClose, i);
      if (end === -1) {
        thinking += content.slice(i);
        break;
      }
      thinking += content.slice(i, end);
      thinking += "\n\n";
      inThink = false;
      i = end + thinkClose.length;
    }
  }
  return { text: text.trim(), thinking: thinking.trim() };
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

export function readPositiveInteger(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value > 0
    ? Math.trunc(value)
    : null;
}

export function readContextLimit(metadata: Record<string, unknown>): number | null {
  // The backend emits only resolved limits (live metadata, cached metadata,
  // or a verified family fallback). Some provider adapters do not attach the
  // provenance label on every stream event, so do not hide an otherwise valid
  // positive limit merely because that optional label is absent.
  const directLimit = readPositiveInteger(metadata.context_limit);
  if (directLimit !== null) {
    return directLimit;
  }

  const provider = metadata.provider;
  if (provider && typeof provider === "object" && !Array.isArray(provider)) {
    const providerLimit = readPositiveInteger((provider as Record<string, unknown>).context_window);
    if (providerLimit !== null) {
      return providerLimit;
    }
  }

  const limitFromModel = readPositiveInteger(metadata.context_window);
  if (limitFromModel !== null) {
    return limitFromModel;
  }

  // Never infer a limit from an untrusted source or from the model name here.
  // The caller will correctly display Unavailable when no resolved limit was
  // supplied by the backend.
  return null;
}

export function readProviderType(metadata: Record<string, unknown>): string | null {
  const provider = metadata.provider;
  if (provider && typeof provider === "object" && !Array.isArray(provider)) {
    const providerType = (provider as Record<string, unknown>).type;
    if (typeof providerType === "string" && providerType.trim()) {
      return providerType;
    }
  }

  const directType = metadata.provider_type;
  return typeof directType === "string" && directType.trim() ? directType : null;
}

export function readModelName(metadata: Record<string, unknown>): string | null {
  const directModel = metadata.model_name;
  if (typeof directModel === "string" && directModel.trim()) {
    return directModel;
  }

  const provider = metadata.provider;
  if (provider && typeof provider === "object" && !Array.isArray(provider)) {
    const providerModel = (provider as Record<string, unknown>).model;
    if (typeof providerModel === "string" && providerModel.trim()) {
      return providerModel;
    }
  }

  return null;
}

export function normalizeHistoryAgentStep(step: Record<string, unknown>): AgentStep | null {
  const existingType = step.type;
  const existingStatus = step.status;
  if (
    existingType === "step_start" ||
    existingType === "step_finish" ||
    existingType === "step_summary" ||
    step.message === "Execution step started." ||
    step.message === "Task complete."
  ) {
    return null;
  }
  if (typeof existingType === "string" && typeof existingStatus === "string") {
    return {
      id:
        typeof step.id === "string" && step.id.trim()
          ? step.id
          : `step_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      type: existingType === "observing" ? "tool_result" : (existingType as AgentStep["type"]),
      stepId:
        typeof step.stepId === "string"
          ? step.stepId
          : typeof step.step_id === "string"
            ? step.step_id
            : undefined,
      toolName:
        typeof step.toolName === "string"
          ? step.toolName
          : typeof step.tool_name === "string"
            ? step.tool_name
            : undefined,
      toolInput:
        step.toolInput && typeof step.toolInput === "object" && !Array.isArray(step.toolInput)
          ? (step.toolInput as Record<string, unknown>)
          : step.tool_input &&
              typeof step.tool_input === "object" &&
              !Array.isArray(step.tool_input)
            ? (step.tool_input as Record<string, unknown>)
            : undefined,
      toolOutput:
        typeof step.toolOutput === "string"
          ? existingType === "observing"
            ? `[system] ${step.toolOutput}`
            : step.toolOutput
          : typeof step.output === "string"
            ? step.output
            : typeof step.summary === "string"
              ? existingType === "observing"
                ? `[system] ${step.summary}`
                : step.summary
              : typeof step.message === "string"
                ? existingType === "observing"
                  ? `[system] ${step.message}`
                  : step.message
                : undefined,
      success: typeof step.success === "boolean" ? step.success : undefined,
      durationMs: typeof step.durationMs === "number" ? step.durationMs : undefined,
      permissionLevel:
        typeof step.permissionLevel === "string"
          ? step.permissionLevel
          : typeof step.permission_level === "string"
            ? step.permission_level
            : undefined,
      plan:
        typeof step.plan === "string"
          ? step.plan
          : typeof step.message === "string"
            ? step.message
            : undefined,
      tools: Array.isArray(step.tools)
        ? (step.tools as string[])
        : Array.isArray(step.tool_names)
          ? (step.tool_names as string[])
          : undefined,
      stepNumber: typeof step.stepNumber === "number" ? step.stepNumber : undefined,
      status: existingStatus as AgentStep["status"],
      startedAt:
        typeof step.startedAt === "string"
          ? step.startedAt
          : typeof step.started_at === "string"
            ? step.started_at
            : new Date().toISOString(),
      completedAt:
        typeof step.completedAt === "string"
          ? step.completedAt
          : typeof step.completed_at === "string"
            ? step.completed_at
            : undefined,
      data: step,
      step_id:
        typeof step.step_id === "string"
          ? step.step_id
          : typeof step.stepId === "string"
            ? step.stepId
            : undefined,
      tool_id:
        typeof step.tool_id === "string"
          ? step.tool_id
          : typeof step.toolId === "string"
            ? step.toolId
            : undefined,
      turnIndex:
        typeof step.turn_index === "number"
          ? step.turn_index
          : typeof step.turnIndex === "number"
            ? step.turnIndex
            : undefined,
    };
  }

  const toolName =
    typeof step.tool_name === "string"
      ? step.tool_name
      : typeof step.toolName === "string"
        ? step.toolName
        : undefined;
  const toolInput =
    step.tool_input && typeof step.tool_input === "object" && !Array.isArray(step.tool_input)
      ? (step.tool_input as Record<string, unknown>)
      : step.toolInput && typeof step.toolInput === "object" && !Array.isArray(step.toolInput)
        ? (step.toolInput as Record<string, unknown>)
        : undefined;
  const startedAt =
    typeof step.started_at === "string"
      ? step.started_at
      : typeof step.startedAt === "string"
        ? step.startedAt
        : new Date().toISOString();
  const stepId =
    typeof step.step_id === "string"
      ? step.step_id
      : typeof step.stepId === "string"
        ? step.stepId
        : undefined;
  const toolId =
    typeof step.tool_id === "string"
      ? step.tool_id
      : typeof step.toolId === "string"
        ? step.toolId
        : undefined;

  if (toolName && toolInput && !("output" in step) && !("toolOutput" in step)) {
    return {
      id: `step_${stepId ?? toolId ?? startedAt}`,
      type: "permission_request",
      stepId,
      toolName,
      toolInput,
      permissionLevel:
        typeof step.permission_level === "string"
          ? step.permission_level
          : typeof step.permissionLevel === "string"
            ? step.permissionLevel
            : undefined,
      status: "awaiting_approval",
      startedAt,
      data: step,
      step_id: stepId,
      tool_id: toolId,
      turnIndex:
        typeof step.turn_index === "number"
          ? step.turn_index
          : typeof step.turnIndex === "number"
            ? step.turnIndex
            : undefined,
    };
  }

  if (toolName && ("output" in step || "toolOutput" in step)) {
    const toolOutput =
      typeof step.output === "string"
        ? step.output
        : typeof step.toolOutput === "string"
          ? step.toolOutput
          : "";
    const success =
      (typeof step.success === "boolean" ? step.success : true) &&
      step.status !== "blocked" &&
      !isToolOutputFailure(toolOutput);
    const resolvedInput = toolInput ?? {};
    const rawPath = typeof resolvedInput.path === "string" ? resolvedInput.path : "";
    const diffStats =
      success && rawPath
        ? deriveDiffStatsForTool(toolName, resolvedInput, step, rawPath)
        : undefined;
    return {
      id: `step_${stepId ?? toolId ?? startedAt}`,
      type: success ? "tool_result" : "tool_error",
      stepId,
      toolName,
      toolInput,
      toolOutput,
      success,
      durationMs:
        typeof step.duration_ms === "number"
          ? step.duration_ms
          : typeof step.durationMs === "number"
            ? step.durationMs
            : undefined,
      status: success ? "completed" : "failed",
      startedAt,
      completedAt:
        typeof step.completed_at === "string"
          ? step.completed_at
          : typeof step.completedAt === "string"
            ? step.completedAt
            : undefined,
      data: step,
      step_id: stepId,
      tool_id: toolId,
      diffStats,
      turnIndex:
        typeof step.turn_index === "number"
          ? step.turn_index
          : typeof step.turnIndex === "number"
            ? step.turnIndex
            : undefined,
    };
  }

  if (
    toolName &&
    (typeof step.summary === "string" ||
      typeof step.message === "string" ||
      typeof step.observed_at === "string" ||
      typeof step.observedAt === "string")
  ) {
    const observedAt =
      typeof step.observed_at === "string"
        ? step.observed_at
        : typeof step.observedAt === "string"
          ? step.observedAt
          : startedAt;
    return {
      id: `step_${stepId ?? toolId ?? observedAt}`,
      type: "tool_result",
      stepId,
      toolName,
      toolInput,
      toolOutput:
        typeof step.summary === "string"
          ? `[system] ${step.summary}`
          : typeof step.message === "string"
            ? `[system] ${step.message}`
            : undefined,
      success: typeof step.success === "boolean" ? step.success : true,
      status: "completed",
      startedAt: observedAt,
      completedAt: observedAt,
      data: step,
      step_id: stepId,
      tool_id: toolId,
      turnIndex:
        typeof step.turn_index === "number"
          ? step.turn_index
          : typeof step.turnIndex === "number"
            ? step.turnIndex
            : undefined,
    };
  }

  if (typeof step.error === "string") {
    return {
      id: `step_${stepId ?? startedAt}`,
      type: "tool_error",
      stepId,
      toolName: toolName || "Agent Execution",
      toolInput,
      toolOutput: String(step.error),
      success: false,
      status: "failed",
      startedAt,
      completedAt: startedAt,
      data: step,
      step_id: stepId,
      tool_id: toolId,
      turnIndex:
        typeof step.turn_index === "number"
          ? step.turn_index
          : typeof step.turnIndex === "number"
            ? step.turnIndex
            : undefined,
    };
  }

  if (typeof step.plan === "string" || typeof step.message === "string") {
    return {
      id: `step_${stepId ?? startedAt}`,
      type: "plan",
      stepId,
      plan: typeof step.plan === "string" ? step.plan : String(step.message ?? ""),
      status: "completed",
      startedAt,
      data: step,
      step_id: stepId,
      tool_id: toolId,
      turnIndex:
        typeof step.turn_index === "number"
          ? step.turn_index
          : typeof step.turnIndex === "number"
            ? step.turnIndex
            : undefined,
    };
  }

  return null;
}

export function normalizeHistoryAgentSteps(raw: unknown): AgentStep[] | undefined {
  if (!Array.isArray(raw)) {
    return undefined;
  }

  const steps = compactAgentSteps(
    raw
      .filter(
        (item) =>
          !(
            item &&
            typeof item === "object" &&
            (item as Record<string, unknown>).type === "observing"
          ),
      )
      .map((item) =>
        item && typeof item === "object"
          ? normalizeHistoryAgentStep(item as Record<string, unknown>)
          : null,
      )
      .filter((item): item is AgentStep => item !== null && item.type !== "observing"),
  );

  // Preserve separate persisted thinking segments. Older code merged every
  // thought into the first row, which destroyed the tool/thinking order after
  // a reload. `compactAgentSteps` already merges only matching identities.
  return steps.length > 0 ? steps : undefined;
}

export function formatToolDeltaChunk(text: string, stream: unknown): string {
  const streamName = typeof stream === "string" ? stream.trim().toLowerCase() : "";
  if (!text) {
    return "";
  }
  if (!streamName || streamName === "stdout") {
    return text;
  }
  if (text.startsWith(`[${streamName}]`)) {
    return text;
  }
  return `[${streamName}] ${text}`;
}

export function appendStreamingText(
  existingText: string | undefined,
  incomingText: string,
): string {
  const existing = existingText ?? "";
  if (!existing) {
    return incomingText;
  }
  if (!incomingText) {
    return existing;
  }
  if (incomingText.startsWith(existing)) {
    return incomingText;
  }
  if (existing.startsWith(incomingText)) {
    return existing;
  }

  const maxOverlap = Math.min(existing.length, incomingText.length);
  for (let size = maxOverlap; size > 0; size -= 1) {
    if (existing.endsWith(incomingText.slice(0, size))) {
      return `${existing}${incomingText.slice(size)}`;
    }
  }

  return `${existing}${incomingText}`;
}

export function getStreamingSuffix(existingText: string | undefined, incomingText: string): string {
  const existing = existingText ?? "";
  if (!incomingText || existing.startsWith(incomingText)) {
    return "";
  }
  if (!existing) {
    return incomingText;
  }
  if (incomingText.startsWith(existing)) {
    return incomingText.slice(existing.length);
  }

  const merged = appendStreamingText(existing, incomingText);
  return merged.slice(existing.length);
}

export function mergeToolOutput(
  existingOutput: string | undefined,
  incomingOutput: string,
): string {
  return appendStreamingText(existingOutput, incomingOutput);
}

export function getAgentStepIdentity(step: {
  type?: string;
  id?: string;
  stepId?: string;
  step_id?: string;
  tool_id?: string;
  toolId?: string;
  toolName?: string;
  data?: Record<string, unknown> | null;
}): string | null {
  // A clarification question is identified by its stable question id so the
  // same pending question is upserted into a single timeline row instead of
  // being re-appended on every re-emit / resume / replay.
  if (step.type === "ask_user_question") {
    const questionId = step.data?.question_id;
    if (typeof questionId === "string" && questionId.trim()) {
      return `question:${questionId.trim()}`;
    }
  }

  const toolId = step.tool_id ?? step.toolId;
  if (typeof toolId === "string" && toolId.trim()) {
    return `tool:${toolId.trim()}`;
  }

  const stepId = step.step_id ?? step.stepId;
  if (typeof stepId === "string" && stepId.trim()) {
    return `step:${stepId.trim()}`;
  }

  const id = step.id;
  if (typeof id === "string" && id.trim()) {
    return `id:${id.trim()}`;
  }

  return null;
}

export function mergeAgentStep(existing: AgentStep, incoming: AgentStep): AgentStep {
  const mergedData =
    existing.data || incoming.data
      ? {
          ...(existing.data ?? {}),
          ...(incoming.data ?? {}),
        }
      : undefined;

  const base: AgentStep = {
    ...existing,
    ...incoming,
    data: mergedData,
    id: existing.id || incoming.id,
    stepId: incoming.stepId ?? existing.stepId,
    step_id: incoming.step_id ?? existing.step_id,
    toolName: incoming.toolName ?? existing.toolName,
    toolInput: incoming.toolInput ?? existing.toolInput,
    permissionLevel: incoming.permissionLevel ?? existing.permissionLevel,
    plan: incoming.plan ?? existing.plan,
    tools: incoming.tools ?? existing.tools,
    stepNumber: incoming.stepNumber ?? existing.stepNumber,
    startedAt: existing.startedAt || incoming.startedAt,
    completedAt: incoming.completedAt ?? existing.completedAt,
    success: incoming.success ?? existing.success,
    durationMs: incoming.durationMs ?? existing.durationMs,
    toolOutput: incoming.toolOutput ?? existing.toolOutput,
    tool_id: incoming.tool_id ?? existing.tool_id,
    turnIndex: incoming.turnIndex ?? existing.turnIndex,
  };

  if (incoming.type === "permission_request") {
    return {
      ...base,
      type: "permission_request",
      status: "awaiting_approval",
      completedAt: undefined,
    };
  }

  if (incoming.type === "ask_user_question") {
    return {
      ...base,
      type: "ask_user_question",
      status: "awaiting_approval",
      completedAt: undefined,
    };
  }

  if (incoming.type === "tool_start") {
    return {
      ...base,
      type: "tool_start",
      status: "running",
      toolOutput: mergeToolOutput(existing.toolOutput, incoming.toolOutput ?? ""),
      completedAt: undefined,
    };
  }

  if (incoming.type === "tool_result") {
    return {
      ...base,
      type: "tool_result",
      status: incoming.success === false ? "failed" : "completed",
      toolOutput: mergeToolOutput(existing.toolOutput, incoming.toolOutput ?? ""),
      completedAt: incoming.completedAt ?? existing.completedAt,
    };
  }

  if (incoming.type === "tool_error") {
    return {
      ...base,
      type: "tool_error",
      status: "failed",
      toolOutput: mergeToolOutput(existing.toolOutput, incoming.toolOutput ?? ""),
      completedAt: incoming.completedAt ?? existing.completedAt,
    };
  }

  if (incoming.type === "observing") {
    const observationText = incoming.toolOutput?.trim()
      ? `[system] ${incoming.toolOutput.trim()}`
      : "";
    return {
      ...base,
      type: "tool_result",
      status: incoming.success === false ? "failed" : "completed",
      toolOutput: mergeToolOutput(existing.toolOutput, observationText),
      success: incoming.success ?? existing.success ?? true,
      completedAt: incoming.completedAt ?? existing.completedAt ?? incoming.startedAt,
    };
  }

  if (
    incoming.type === "agent_testing" ||
    incoming.type === "agent_verifying" ||
    incoming.type === "agent_self_correct"
  ) {
    return {
      ...base,
      type: incoming.type,
      status:
        incoming.type === "agent_self_correct"
          ? "failed"
          : incoming.success === false
            ? "failed"
            : "completed",
      toolOutput: mergeToolOutput(existing.toolOutput, incoming.toolOutput ?? ""),
      success: incoming.success ?? existing.success,
      durationMs: incoming.durationMs ?? existing.durationMs,
      completedAt: incoming.completedAt ?? existing.completedAt,
    };
  }

  if (incoming.type === "plan") {
    return {
      ...base,
      type: "plan",
      status: "completed",
    };
  }

  return base;
}

export function upsertAgentStep(steps: AgentStep[], incoming: AgentStep): AgentStep[] {
  const identity = getAgentStepIdentity(incoming);
  if (!identity) {
    return [...steps, incoming];
  }

  const index = [...steps]
    .map((step, stepIndex) => ({ step, stepIndex }))
    .reverse()
    .find(({ step }) => getAgentStepIdentity(step) === identity)?.stepIndex;

  if (index === undefined) {
    if (incoming.type === "observing") {
      return [
        ...steps,
        mergeAgentStep(
          {
            ...incoming,
            type: "tool_result",
            status: incoming.success === false ? "failed" : "completed",
            toolOutput: undefined,
          },
          incoming,
        ),
      ];
    }
    return [...steps, incoming];
  }

  const next = [...steps];
  next[index] = mergeAgentStep(next[index]!, incoming);
  return next;
}
