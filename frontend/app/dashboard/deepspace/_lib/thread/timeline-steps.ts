import {
  parseTimestampMs,
  type AgentPhase,
  type AgentStep,
  type DeepSpaceStreamEvent,
  type SubagentActivityTimeline,
  type TimelineStep,
} from "../streaming/deepspace-stream";
import { TOOL_LABELS } from "../modules/constants";
import { computeStepDurationMs, isToolOutputFailure, nowIso } from "./step-timing";
import { appendStreamingText } from "./history-normalization";
import {
  deriveDiffStatsForTool,
  deriveStreamingDiffStats,
  isEditDiffToolName,
  isWriteDiffToolName,
} from "./diff-stats";

export function upsertTimelineStep(
  timeline: TimelineStep[],
  incoming: TimelineStep,
  readFilesContents?: Record<string, string>,
): TimelineStep[] {
  // A thinking entry is an ordered stream segment, not one message-wide
  // bucket. Only append to the immediately preceding active segment; a tool,
  // plan, observation, or verification event deliberately starts the next
  // thinking segment so users can see the real execution chain.
  const lastIndex = timeline.length - 1;
  const last = timeline[lastIndex];
  const index =
    incoming.type === "thinking"
      ? (() => {
          if (incoming.stepId && incoming.stepId.startsWith("child_")) {
            const byStepId = timeline.findIndex(
              (step) => step.type === "thinking" && step.stepId === incoming.stepId,
            );
            if (byStepId !== -1) return byStepId;
          }
          return last &&
            last.type === "thinking" &&
            last.status === "running" &&
            last.turnIndex === incoming.turnIndex
            ? lastIndex
            : -1;
        })()
      : timeline.findIndex((step) => {
          if (step.type !== incoming.type) return false;
          if (incoming.type === "tool_call") {
            if (step.toolName && incoming.toolName && step.toolName !== incoming.toolName) {
              return false;
            }
            if (step.toolId && incoming.toolId) {
              if (step.toolId === incoming.toolId) return true;
              // Providers may stream initial tool_delta fragments with a positional id
              // (`tool_0`) before tool_start supplies the real `call-...` id; merge
              // them instead of leaving an orphaned running/live row behind.
              if (step.status === "running" && /^tool_\d+$/.test(step.toolId)) {
                return true;
              }
              // Fallback: match an open running step with the same toolName when completion uses a fallback step/tool id.
              return Boolean(
                incoming.status !== "running" &&
                step.status === "running" &&
                step.toolName &&
                incoming.toolName === step.toolName &&
                incoming.toolId.startsWith("child_"),
              );
            }
            if (
              incoming.status !== "running" &&
              step.status === "running" &&
              step.toolName &&
              incoming.toolName === step.toolName
            ) {
              return true;
            }
          }
          return (
            step.stepId === incoming.stepId ||
            Boolean(step.toolId && incoming.toolId && step.toolId === incoming.toolId)
          );
        });

  let nextTimeline = [...timeline];

  if (incoming.type === "tool_call" && incoming.toolId) {
    nextTimeline = nextTimeline.map((step) => {
      if (
        step.type === "permission" &&
        step.toolId === incoming.toolId &&
        step.toolName !== "ask_user" &&
        (step.status === "running" ||
          (step.status === "awaiting_approval" && incoming.status !== "running"))
      ) {
        return {
          ...step,
          status: incoming.status === "failed" ? ("failed" as const) : ("completed" as const),
          completedAt: step.completedAt ?? incoming.completedAt ?? incoming.startedAt,
        };
      }
      return step;
    });
  }

  if (index === -1) {
    // Any non-thinking event closes the preceding thought segment while a
    // tool is prepared or executed. This preserves the visible order without
    // incorrectly ending a running tool when a status update arrives.
    if (incoming.type !== "thinking") {
      nextTimeline = nextTimeline.map((step) =>
        step.type === "thinking" && step.status === "running"
          ? { ...step, status: "completed" as const, completedAt: incoming.startedAt }
          : step,
      );
    }
    return [...nextTimeline, incoming];
  }

  const existing = nextTimeline[index]!;

  const mergedToolInput =
    incoming.toolInput && Object.keys(incoming.toolInput).length > 0
      ? incoming.toolInput
      : existing.toolInput;
  const mergedToolInputStream = incoming.toolInputStream
    ? appendStreamingText(existing.toolInputStream, incoming.toolInputStream)
    : existing.toolInputStream;
  const effectiveStatus =
    incoming.status === "running" &&
    (existing.status === "completed" || existing.status === "failed")
      ? existing.status
      : incoming.status;
  const effectiveToolName = incoming.toolName || existing.toolName || "";
  const streamingDiff =
    !incoming.diffStats &&
    effectiveStatus === "running" &&
    (isWriteDiffToolName(effectiveToolName) || isEditDiffToolName(effectiveToolName))
      ? deriveStreamingDiffStats(
          effectiveToolName,
          mergedToolInputStream ?? "",
          mergedToolInput,
          readFilesContents,
        )
      : undefined;
  const hydratedToolInput =
    streamingDiff?.path &&
    !(mergedToolInput && typeof mergedToolInput.path === "string" && mergedToolInput.path)
      ? { ...(mergedToolInput ?? {}), path: streamingDiff.path }
      : mergedToolInput;

  nextTimeline[index] = {
    ...existing,
    ...incoming,
    // Keep the React identity stable while a provider streams fragments.
    // Thinking events frequently omit step_id, so `incoming.id` may be a
    // newly generated fallback on every fragment. Replacing the existing id
    // remounts the timeline row, which resets its spinner and scroll state.
    id: existing.id,
    startedAt: existing.startedAt || incoming.startedAt,
    status: effectiveStatus,
    toolOutput: incoming.toolOutput
      ? appendStreamingText(existing.toolOutput, incoming.toolOutput)
      : existing.toolOutput,
    // A persisted tool_result often omits arguments. Do not replace the
    // earlier tool_start payload with an empty object during replay.
    toolInput: hydratedToolInput,
    toolId: incoming.toolId || existing.toolId,
    diffStats:
      effectiveStatus === "failed"
        ? undefined
        : (incoming.diffStats ?? streamingDiff ?? existing.diffStats),
    toolInputStream: mergedToolInputStream,
    details:
      incoming.type === "thinking"
        ? appendStreamingText(existing.details, incoming.details ?? "")
        : incoming.type === "tool_call" && incoming.details
          ? existing.details
            ? `${existing.details}\n${incoming.details}`.split("\n").slice(-20).join("\n")
            : incoming.details
          : (incoming.details ?? existing.details),
    durationMs: incoming.durationMs ?? existing.durationMs,
    completedAt: incoming.completedAt ?? existing.completedAt,
    success: incoming.success ?? existing.success,
  };

  return nextTimeline;
}

export function normalizeSubagentStatus(
  value: unknown,
): "running" | "completed" | "failed" | "cancelled" {
  const normalized = String(value ?? "")
    .trim()
    .toLowerCase();
  if (normalized === "failed" || normalized === "error") return "failed";
  if (normalized === "cancelled") return "cancelled";
  if (normalized === "completed" || normalized === "idle") return "completed";
  return "running";
}

export function finalizeSubagentTimelines(
  timelines: SubagentActivityTimeline[] | undefined,
  completedAt: string,
  fallbackStatus: "completed" | "failed" | "cancelled" = "completed",
): SubagentActivityTimeline[] | undefined {
  if (!timelines?.length) return timelines;
  return timelines.map((entry) => {
    const nextStatus = entry.status === "running" ? fallbackStatus : entry.status;
    const stepStatus = nextStatus === "failed" ? ("failed" as const) : ("completed" as const);
    return {
      ...entry,
      status: nextStatus,
      completedAt: entry.completedAt ?? (entry.status === "running" ? completedAt : undefined),
      steps: entry.steps.map((step) =>
        step.status === "running" || step.status === "awaiting_approval"
          ? { ...step, status: stepStatus, completedAt: step.completedAt ?? completedAt }
          : step,
      ),
    };
  });
}

export function upsertSubagentActivity(
  timelines: SubagentActivityTimeline[],
  data: Record<string, unknown>,
): SubagentActivityTimeline[] {
  const subagentId = String(data.subagent_id ?? "").trim();
  if (!subagentId) return timelines;

  const timestamp = nowIso();
  const kind = String(data.kind ?? "").trim();
  const label = typeof data.label === "string" && data.label.trim() ? data.label.trim() : undefined;
  const mode = typeof data.mode === "string" && data.mode.trim() ? data.mode.trim() : undefined;
  const mission =
    typeof data.mission === "string" && data.mission.trim() ? data.mission.trim() : undefined;
  const parentToolId =
    typeof data.parent_tool_id === "string" && data.parent_tool_id.trim()
      ? data.parent_tool_id.trim()
      : undefined;

  const existingIdx = timelines.findIndex((item) => item.id === subagentId);
  const base: SubagentActivityTimeline =
    existingIdx >= 0
      ? timelines[existingIdx]!
      : {
          id: subagentId,
          parentToolId,
          label: label ?? `Subagent ${timelines.length + 1}`,
          mode,
          mission,
          status: "running",
          rounds: 0,
          toolCount: 0,
          startedAt: typeof data.started_at === "string" ? data.started_at : timestamp,
          steps: [],
        };

  let next: SubagentActivityTimeline = {
    ...base,
    parentToolId: base.parentToolId ?? parentToolId,
    label: label ?? base.label,
    mode: mode ?? base.mode,
    mission: base.mission ?? mission,
  };

  if (kind === "start") {
    next = {
      ...next,
      status: "running",
      startedAt: typeof data.started_at === "string" ? data.started_at : next.startedAt,
    };
  } else if (kind === "thinking") {
    const roundNum = typeof data.round === "number" ? data.round : Number(data.round || 1);
    const turnIdx = Number.isFinite(roundNum) && roundNum > 0 ? roundNum : 1;
    const stepId =
      String(data.step_id ?? "").trim() ||
      `child_${subagentId}_think_${turnIdx}_${++timelineFallbackSequence}`;
    const eventTs = typeof data.timestamp === "string" ? data.timestamp : timestamp;
    const step: TimelineStep = {
      id: stepId,
      stepId,
      turnIndex: turnIdx,
      phase: "thinking",
      type: "thinking",
      title: "Internal Thought",
      status: data.status === "running" ? "running" : "completed",
      startedAt: eventTs,
      completedAt: data.status === "running" ? undefined : eventTs,
      details: String(data.text ?? ""),
    };
    const nextSteps = upsertTimelineStep(next.steps, step);
    next = {
      ...next,
      rounds: Math.max(next.rounds, step.turnIndex),
      toolCount: nextSteps.filter((s) => s.type === "tool_call").length,
      steps: nextSteps,
    };
  } else if (kind === "model_message") {
    const roundNum = typeof data.round === "number" ? data.round : Number(data.round || 1);
    const turnIdx = Number.isFinite(roundNum) && roundNum > 0 ? roundNum : 1;
    const stepId =
      String(data.step_id ?? "").trim() ||
      `child_${subagentId}_msg_${turnIdx}_${++timelineFallbackSequence}`;
    const eventTs = typeof data.timestamp === "string" ? data.timestamp : timestamp;
    const step: TimelineStep = {
      id: stepId,
      stepId,
      turnIndex: turnIdx,
      phase: "thinking",
      type: "model_message",
      title: "Model message",
      status: "completed",
      startedAt: eventTs,
      completedAt: eventTs,
      details: String(data.text ?? ""),
      data: { kind: "provisional_model_message" },
    };
    const nextSteps = upsertTimelineStep(next.steps, step);
    next = {
      ...next,
      rounds: Math.max(next.rounds, step.turnIndex),
      toolCount: nextSteps.filter((s) => s.type === "tool_call").length,
      steps: nextSteps,
    };
  } else if (kind === "tool_start") {
    const toolName = String(data.tool_name ?? "").trim();
    const stepId =
      String(data.step_id ?? "").trim() ||
      String(data.tool_id ?? "").trim() ||
      `child_${subagentId}_${++timelineFallbackSequence}`;
    const roundNum = typeof data.round === "number" ? data.round : Number(data.round || 1);
    const step: TimelineStep = {
      id: stepId,
      stepId,
      turnIndex: Number.isFinite(roundNum) && roundNum > 0 ? roundNum : 1,
      phase: "exploring",
      type: "tool_call",
      title: toolName ? `Running ${toolName}` : "Running tool",
      status: "running",
      startedAt: typeof data.started_at === "string" ? data.started_at : timestamp,
      toolName: toolName || undefined,
      toolId: typeof data.tool_id === "string" ? data.tool_id : undefined,
      toolInput:
        data.tool_input && typeof data.tool_input === "object" && !Array.isArray(data.tool_input)
          ? (data.tool_input as Record<string, unknown>)
          : undefined,
    };
    const nextSteps = upsertTimelineStep(next.steps, step);
    next = {
      ...next,
      rounds: Math.max(next.rounds, step.turnIndex),
      toolCount: nextSteps.filter((s) => s.type === "tool_call").length,
      steps: nextSteps,
    };
  } else if (kind === "tool_result") {
    const toolName = String(data.tool_name ?? "").trim();
    const stepId =
      String(data.step_id ?? "").trim() ||
      String(data.tool_id ?? "").trim() ||
      `child_${subagentId}_${++timelineFallbackSequence}`;
    const roundNum = typeof data.round === "number" ? data.round : Number(data.round || 1);
    const failed = String(data.status ?? "") === "failed";
    const errorText = typeof data.error === "string" && data.error ? data.error : undefined;
    const outputPreview = typeof data.output_preview === "string" ? data.output_preview : undefined;
    const durationMs = typeof data.duration_ms === "number" ? data.duration_ms : undefined;
    const step: TimelineStep = {
      id: stepId,
      stepId,
      turnIndex: Number.isFinite(roundNum) && roundNum > 0 ? roundNum : 1,
      phase: "exploring",
      type: "tool_call",
      title: failed
        ? toolName
          ? `${toolName} failed`
          : "Tool failed"
        : toolName
          ? `Ran ${toolName}`
          : "Tool completed",
      status: failed ? "failed" : "completed",
      startedAt: typeof data.completed_at === "string" ? data.completed_at : timestamp,
      completedAt: typeof data.completed_at === "string" ? data.completed_at : timestamp,
      durationMs,
      toolName: toolName || undefined,
      toolId: typeof data.tool_id === "string" ? data.tool_id : undefined,
      toolOutput: failed && errorText ? errorText : outputPreview,
      success: !failed,
    };
    const nextSteps = upsertTimelineStep(next.steps, step);
    next = {
      ...next,
      rounds: Math.max(next.rounds, step.turnIndex),
      toolCount: nextSteps.filter((s) => s.type === "tool_call").length,
      steps: nextSteps,
    };
  } else if (kind === "end") {
    const nextStatus = normalizeSubagentStatus(data.status ?? "completed");
    const completedAt = typeof data.completed_at === "string" ? data.completed_at : timestamp;
    const roundNum = typeof data.rounds === "number" ? data.rounds : Number(data.rounds || 0);
    const fallbackStepStatus =
      nextStatus === "failed" ? ("failed" as const) : ("completed" as const);
    next = {
      ...next,
      status: nextStatus,
      stopReason:
        typeof data.stop_reason === "string" && data.stop_reason.trim()
          ? data.stop_reason.trim()
          : nextStatus,
      rounds: Math.max(next.rounds, Number.isFinite(roundNum) ? roundNum : 0),
      summary:
        typeof data.summary === "string" && data.summary.trim()
          ? data.summary.trim()
          : next.summary,
      completedAt,
      steps: next.steps.map((step) =>
        step.status === "running"
          ? { ...step, status: fallbackStepStatus, completedAt: step.completedAt ?? completedAt }
          : step,
      ),
    };
  }

  if (existingIdx >= 0) {
    const updated = [...timelines];
    updated[existingIdx] = next;
    return updated;
  }
  return [...timelines, next];
}

export function normalizeHistorySubagentTimelines(
  raw: unknown,
  persistedStatus: string,
  fallbackAt: string,
): SubagentActivityTimeline[] | undefined {
  if (!Array.isArray(raw) || raw.length === 0) return undefined;
  const parsed: SubagentActivityTimeline[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const record = item as Record<string, unknown>;
    const id = String(record.id ?? "").trim();
    if (!id) continue;
    const rawSteps = Array.isArray(record.steps) ? record.steps : [];
    const steps: TimelineStep[] = [];
    for (const s of rawSteps) {
      if (!s || typeof s !== "object") continue;
      const sr = s as Record<string, unknown>;
      const stepId = String(sr.stepId ?? sr.id ?? "").trim();
      if (!stepId) continue;
      const rawType = typeof sr.type === "string" ? sr.type : "tool_call";
      const stepType: TimelineStep["type"] =
        rawType === "thinking" ||
        rawType === "model_message" ||
        rawType === "plan" ||
        rawType === "observation" ||
        rawType === "testing" ||
        rawType === "permission" ||
        rawType === "error" ||
        rawType === "ask_user_question"
          ? rawType
          : "tool_call";
      const defaultPhase =
        stepType === "thinking" || stepType === "model_message"
          ? "thinking"
          : sr.status === "running"
            ? "exploring"
            : "completed";
      const phase: TimelineStep["phase"] =
        typeof sr.phase === "string" &&
        (sr.phase === "thinking" ||
          sr.phase === "exploring" ||
          sr.phase === "planning" ||
          sr.phase === "verifying" ||
          sr.phase === "completed")
          ? sr.phase
          : defaultPhase;
      steps.push({
        id: String(sr.id ?? stepId),
        stepId,
        turnIndex: typeof sr.turnIndex === "number" ? sr.turnIndex : 1,
        phase,
        type: stepType,
        title: String(
          sr.title ??
            (stepType === "thinking"
              ? "Internal Thought"
              : stepType === "model_message"
                ? "Model message"
                : sr.toolName
                  ? `Ran ${sr.toolName}`
                  : "Tool call"),
        ),
        status:
          sr.status === "failed" ? "failed" : sr.status === "running" ? "running" : "completed",
        startedAt: String(sr.startedAt ?? record.startedAt ?? fallbackAt),
        completedAt: typeof sr.completedAt === "string" ? sr.completedAt : undefined,
        durationMs: typeof sr.durationMs === "number" ? sr.durationMs : undefined,
        details: typeof sr.details === "string" ? sr.details : undefined,
        data:
          sr.data && typeof sr.data === "object" && !Array.isArray(sr.data)
            ? (sr.data as Record<string, unknown>)
            : undefined,
        toolName: typeof sr.toolName === "string" ? sr.toolName : undefined,
        toolId: typeof sr.toolId === "string" ? sr.toolId : undefined,
        toolInput:
          sr.toolInput && typeof sr.toolInput === "object" && !Array.isArray(sr.toolInput)
            ? (sr.toolInput as Record<string, unknown>)
            : undefined,
        toolOutput: typeof sr.toolOutput === "string" ? sr.toolOutput : undefined,
        success: typeof sr.success === "boolean" ? sr.success : undefined,
      });
    }
    const toolStepCount = steps.filter((step) => step.type === "tool_call").length;
    const hasNonToolSteps = steps.some((step) => step.type !== "tool_call");
    parsed.push({
      id,
      parentToolId: typeof record.parentToolId === "string" ? record.parentToolId : undefined,
      label: String(record.label ?? `Subagent ${parsed.length + 1}`),
      mode: typeof record.mode === "string" ? record.mode : undefined,
      mission: typeof record.mission === "string" ? record.mission : undefined,
      status: normalizeSubagentStatus(record.status),
      stopReason: typeof record.stopReason === "string" ? record.stopReason : undefined,
      rounds: typeof record.rounds === "number" ? record.rounds : 0,
      toolCount: hasNonToolSteps
        ? toolStepCount
        : typeof record.toolCount === "number"
          ? record.toolCount
          : steps.length,
      summary: typeof record.summary === "string" ? record.summary : undefined,
      startedAt: String(record.startedAt ?? fallbackAt),
      completedAt: typeof record.completedAt === "string" ? record.completedAt : undefined,
      steps,
    });
  }
  if (!parsed.length) return undefined;
  if (
    persistedStatus !== "streaming" &&
    persistedStatus !== "awaiting_user" &&
    persistedStatus !== "awaiting_approval"
  ) {
    return finalizeSubagentTimelines(parsed, fallbackAt, "completed");
  }
  return parsed;
}

let timelineFallbackSequence = 0;

export function isWaitingSubagentTool(
  toolName: string,
  toolInput?: Record<string, unknown>,
): boolean {
  if (toolName === "subagent_wait" || toolName === "wait_agent") return true;
  if (toolName === "get_agent") {
    const waitSec = Number(toolInput?.wait_timeout_seconds ?? 0);
    return Number.isFinite(waitSec) && waitSec > 0;
  }
  return false;
}

export function mapEventToTimelineStep(event: DeepSpaceStreamEvent): TimelineStep | null {
  const data = event.data;
  const turnIndex = typeof data.turn_index === "number" ? data.turn_index : 0;
  // Status/observation events do not all have a backend step id. A monotonic
  // client fallback prevents two adjacent events received in the same
  // millisecond from being merged into one timeline row.
  const stepId = String(
    data.step_id ?? data.stepNumber ?? `${event.event}_${++timelineFallbackSequence}`,
  );
  const phase = (data.phase as AgentPhase) || "exploring";
  const timestamp = String(data.timestamp || new Date().toISOString());

  switch (event.event) {
    case "research_status":
      return {
        id: `research_${stepId}`,
        stepId,
        turnIndex,
        phase: "exploring",
        type: "tool_call",
        title: String(data.message ?? "Web Research"),
        status: data.phase === "fallback" ? "failed" : "completed",
        startedAt: timestamp,
        completedAt: timestamp,
        toolName: "research_status",
        toolOutput: data.quality ? JSON.stringify(data.quality) : undefined,
        success: data.phase !== "fallback",
      };
    case "agent_plan":
      return {
        id: `plan_${stepId}`,
        stepId,
        turnIndex,
        phase: "planning",
        type: "plan",
        title: String(data.title ?? data.message ?? "Strategic Plan"),
        status: "completed",
        startedAt: timestamp,
        completedAt: timestamp,
        details: String(data.plan ?? ""),
      };
    case "tool_start":
    case "tool_delta": {
      const toolName = String(data.tool_name ?? "");
      const toolInput = (data.tool_input as Record<string, unknown>) ?? {};
      if (isWaitingSubagentTool(toolName, toolInput)) {
        const waitStepId = `wait_subagents_r${turnIndex}`;
        const rawMsg =
          data.message && data.message !== "Execution step started."
            ? String(data.message)
            : "Waiting for response from subagents";
        return {
          id: waitStepId,
          stepId: waitStepId,
          turnIndex,
          phase: "exploring",
          type: "tool_call",
          title: rawMsg,
          status: "running",
          startedAt: timestamp,
          toolName: "subagent_wait",
          toolInput,
          toolId: waitStepId,
        };
      }
      const streamChunk = event.event === "tool_delta" ? String(data.text ?? "") : undefined;
      const streamingDiff =
        isWriteDiffToolName(toolName) || isEditDiffToolName(toolName)
          ? deriveStreamingDiffStats(toolName, streamChunk ?? "", toolInput)
          : undefined;
      const title =
        data.message && data.message !== "Execution step started."
          ? String(data.message)
          : toolName
            ? (TOOL_LABELS[toolName] ?? toolName.replace(/_/g, " "))
            : "Executing Tool";
      return {
        id: `tool_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "tool_call",
        title,
        status: "running",
        startedAt: timestamp,
        toolName,
        toolInput:
          streamingDiff?.path && !(typeof toolInput.path === "string" && toolInput.path)
            ? { ...toolInput, path: streamingDiff.path }
            : toolInput,
        toolId: String(data.tool_id ?? ""),
        toolInputStream: streamChunk,
        diffStats: streamingDiff,
      };
    }
    case "tool_progress": {
      const toolName = String(data.tool_name ?? "");
      const message = String(data.message ?? "").trim();
      if (!message || !data.tool_id) return null;
      if (isWaitingSubagentTool(toolName, data.tool_input as Record<string, unknown> | undefined)) {
        const waitStepId = `wait_subagents_r${turnIndex}`;
        return {
          id: waitStepId,
          stepId: waitStepId,
          turnIndex,
          phase: "exploring",
          type: "tool_call",
          title: "Waiting for response from subagents",
          status: "running",
          startedAt: timestamp,
          toolName: "subagent_wait",
          toolId: waitStepId,
          details: message,
        };
      }
      return {
        id: `tool_${data.tool_id}`,
        stepId,
        turnIndex,
        phase,
        type: "tool_call",
        title: toolName ? (TOOL_LABELS[toolName] ?? toolName.replace(/_/g, " ")) : "Executing Tool",
        status: "running",
        startedAt: timestamp,
        toolName,
        toolId: String(data.tool_id),
        details: message,
      };
    }
    case "subagent_settled": {
      const waitStepId = `wait_subagents_r${turnIndex}`;
      const agents = Array.isArray(data.agents) ? data.agents : [];
      const labels = agents
        .map((item) =>
          item && typeof item === "object"
            ? String((item as Record<string, unknown>).label ?? "subagent")
            : "",
        )
        .filter(Boolean);
      return {
        id: waitStepId,
        stepId: waitStepId,
        turnIndex,
        phase: "completed",
        type: "tool_call",
        title: labels.length
          ? `Collected responses from ${labels.join(", ")}`
          : "Collected responses from subagents",
        status: "completed",
        startedAt: timestamp,
        completedAt: timestamp,
        toolName: "subagent_wait",
        toolId: waitStepId,
        success: true,
      };
    }
    case "tool_result": {
      const toolName = String(data.tool_name ?? "");
      const toolInput = (data.tool_input as Record<string, unknown>) ?? {};
      if (isWaitingSubagentTool(toolName, toolInput)) {
        const waitStepId = `wait_subagents_r${turnIndex}`;
        const settledMsg =
          data.message && data.message !== "Execution step started."
            ? String(data.message)
            : data.success
              ? "Collected responses from subagents"
              : "Subagent wait timed out";
        return {
          id: waitStepId,
          stepId: waitStepId,
          turnIndex,
          phase: data.success ? "completed" : "exploring",
          type: "tool_call",
          title: settledMsg,
          status: data.success ? "completed" : "failed",
          startedAt: timestamp,
          completedAt: String(data.completed_at || timestamp),
          durationMs: typeof data.duration_ms === "number" ? data.duration_ms : undefined,
          toolName: "subagent_wait",
          toolInput,
          toolOutput: String(data.output ?? ""),
          toolId: waitStepId,
          success: Boolean(data.success),
        };
      }
      const path = typeof toolInput.path === "string" ? toolInput.path : "";
      const effectiveSuccess =
        Boolean(data.success) && !data.guard_refusal && !isToolOutputFailure(data.output);
      const diffStats =
        effectiveSuccess && path
          ? deriveDiffStatsForTool(toolName, toolInput, data, path)
          : undefined;
      const title =
        data.message && data.message !== "Execution step started."
          ? String(data.message)
          : toolName
            ? (TOOL_LABELS[toolName] ?? toolName.replace(/_/g, " "))
            : "Tool Result";
      return {
        id: `tool_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "tool_call",
        title,
        status: effectiveSuccess ? "completed" : "failed",
        startedAt: timestamp,
        completedAt: String(data.completed_at || timestamp),
        durationMs: typeof data.duration_ms === "number" ? data.duration_ms : undefined,
        toolName,
        toolInput,
        toolOutput: String(data.output ?? ""),
        toolId: String(data.tool_id ?? ""),
        success: effectiveSuccess,
        diffStats,
      };
    }
    case "thinking":
    case "lane_thinking":
    case "lane_agent_thinking":
    case "agent_thinking":
      return {
        id: `think_${stepId}`,
        stepId,
        turnIndex,
        phase: "thinking",
        type: "thinking",
        title: "Internal Thought",
        status: data.status === "completed" ? "completed" : "running",
        startedAt: timestamp,
        completedAt: data.status === "completed" ? timestamp : undefined,
        details: String(data.text ?? ""),
        durationMs: typeof data.duration_ms === "number" ? data.duration_ms : undefined,
      };
    case "model_message":
      return {
        id: `model_message_${stepId}`,
        stepId,
        turnIndex,
        phase: "thinking",
        type: "model_message",
        title: "Model message",
        status: "completed",
        startedAt: timestamp,
        completedAt: timestamp,
        details: String(data.text ?? ""),
        data: { kind: "provisional_model_message" },
      };
    // Observing without a concrete status is omitted; actual tool calls/results
    // have their own auditable timeline events.
    case "agent_status":
    case "observing":
      return null;
    case "permission_request":
    case "ask_user_question":
      return {
        id: `perm_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "permission",
        title: event.event === "ask_user_question" ? "Clarification Needed" : "Clearance Required",
        status: "awaiting_approval",
        startedAt: timestamp,
        toolName: String(data.tool_name ?? ""),
        toolInput: (data.tool_input as Record<string, unknown>) ?? {},
        toolId: String(data.tool_id ?? ""),
        details: String(data.message ?? ""),
        data: event.data,
      };
    case "permission_granted":
    case "permission_denied":
      return {
        id: `perm_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "permission",
        title: event.event === "permission_granted" ? "Approval granted" : "Approval denied",
        status: event.event === "permission_granted" ? "completed" : "failed",
        startedAt: timestamp,
        completedAt: timestamp,
        toolName: String(data.tool_name ?? ""),
        toolId: String(data.tool_id ?? ""),
        details: String(data.message ?? ""),
        data: event.data,
      };
    case "agent_testing":
    case "agent_verifying":
    case "agent_self_correct":
      return {
        id: `test_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase: "testing",
        type: "testing",
        title:
          event.event === "agent_testing"
            ? "Testing Changes"
            : event.event === "agent_verifying"
              ? "Verifying Fix"
              : "Self-Correcting",
        status:
          event.event === "agent_self_correct"
            ? "failed"
            : typeof data.status === "string" &&
                (data.status === "running" ||
                  data.status === "completed" ||
                  data.status === "failed" ||
                  data.status === "awaiting_approval")
              ? data.status
              : "completed",
        startedAt: timestamp,
        completedAt: String(data.completed_at || timestamp),
        durationMs: typeof data.duration_ms === "number" ? data.duration_ms : undefined,
        toolName: String(data.tool_name ?? ""),
        toolOutput: String(data.output ?? ""),
        toolId: String(data.tool_id ?? ""),
        success: Boolean(data.success),
      };
    case "tool_error":
      return {
        id: `tool_${data.tool_id ?? stepId}`,
        stepId,
        turnIndex,
        phase,
        type: "tool_call",
        title: "Execution Error",
        status: "failed",
        startedAt: timestamp,
        completedAt: timestamp,
        toolName: String(data.tool_name ?? ""),
        toolOutput: String(data.error ?? "Unknown error"),
        toolId: String(data.tool_id ?? ""),
        data: event.data,
      };
    case "error":
      const errorCode = String(data.code ?? "");
      const errorCategory = String(data.error_category ?? "");
      const errorTitle =
        errorCode === "LLM_REQUEST_REJECTED" || errorCategory === "request"
          ? "Request rejected"
          : errorCode === "LLM_RATE_LIMITED"
            ? "Provider rate limit"
            : errorCode === "LLM_PROVIDER_AUTH_REJECTED"
              ? "Provider credentials rejected"
              : errorCode === "LLM_PROVIDER_ACCESS_DENIED"
                ? "Provider access denied"
                : errorCode === "LLM_MODEL_OR_ENDPOINT_NOT_FOUND"
                  ? "Model or endpoint not found"
                  : errorCode === "LLM_PROVIDER_UNAVAILABLE"
                    ? "Provider unavailable"
                    : errorCategory === "provider" ||
                        errorCode === "OPENCODE_FREE_TIER_CLIENT_ONLY" ||
                        errorCode === "LLM_REQUEST_FAILED"
                      ? "Provider error"
                      : "DeepSpace error";
      return {
        id: `error_${stepId}`,
        stepId,
        turnIndex,
        phase: "exploring",
        type: "error",
        title: errorTitle,
        status: "failed",
        startedAt: timestamp,
        completedAt: timestamp,
        details: String(data.message ?? data.code ?? "DeepSpace could not complete this step."),
        data: event.data,
      };
    case "done":
      // Stream completion is transport state, not model reasoning or a tool
      // execution. The real final tool call and answer remain visible.
      return null;
    default:
      return null;
  }
}
