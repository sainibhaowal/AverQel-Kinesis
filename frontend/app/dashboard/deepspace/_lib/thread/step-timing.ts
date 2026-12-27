import { parseTimestampMs, type AgentStep, type TimelineStep } from "../streaming/deepspace-stream";

export function nowIso(): string {
  return new Date().toISOString();
}

export { parseTimestampMs };

export function computeStepDurationMs(
  step: Pick<AgentStep, "startedAt" | "completedAt" | "durationMs">,
  completedAt: string,
): number | undefined {
  if (
    typeof step.durationMs === "number" &&
    Number.isFinite(step.durationMs) &&
    step.durationMs >= 0
  ) {
    return step.durationMs;
  }

  const startedAt = parseTimestampMs(step.startedAt);
  const endedAt = parseTimestampMs(completedAt);
  if (!Number.isFinite(startedAt) || !Number.isFinite(endedAt) || endedAt < startedAt) {
    return undefined;
  }

  return Math.max(0, endedAt - startedAt);
}

export function finalizeAgentStep(
  step: AgentStep,
  completedAt: string,
  status: "completed" | "failed",
): AgentStep {
  return {
    ...step,
    status,
    completedAt: step.completedAt ?? completedAt,
    durationMs: computeStepDurationMs(step, step.completedAt ?? completedAt),
  };
}

export function finalizeTimelineSteps(
  timeline: TimelineStep[] | undefined,
  completedAt: string,
  terminalStatus: "completed" | "failed",
  preserveAwaitingQuestion = false,
  preserveAwaitingApproval = false,
): TimelineStep[] | undefined {
  if (!timeline) {
    return timeline;
  }
  return timeline.map((step) => {
    const isPendingQuestion =
      preserveAwaitingQuestion &&
      step.type === "permission" &&
      step.toolName === "ask_user" &&
      step.status === "awaiting_approval" &&
      typeof step.data?.question_id === "string";
    const isPendingApproval =
      preserveAwaitingApproval &&
      step.type === "permission" &&
      step.toolName !== "ask_user" &&
      step.status === "awaiting_approval" &&
      typeof step.data?.approval_id === "string";
    if (
      (step.status === "running" || step.status === "awaiting_approval") &&
      !isPendingQuestion &&
      !isPendingApproval
    ) {
      return {
        ...step,
        status:
          step.type === "thinking" || (step.type === "permission" && step.toolName === "ask_user")
            ? ("completed" as const)
            : terminalStatus,
        completedAt: step.completedAt ?? completedAt,
      };
    }
    return step;
  });
}

export function isToolOutputFailure(output: unknown): boolean {
  if (typeof output !== "string") {
    return false;
  }
  const trimmed = output.trim();
  if (!trimmed.startsWith("{")) {
    return false;
  }
  try {
    const parsed = JSON.parse(trimmed) as Record<string, unknown>;
    const status = typeof parsed.status === "string" ? parsed.status.trim().toLowerCase() : "";
    return (
      status === "error" ||
      status === "failed" ||
      status === "denied" ||
      status === "blocked" ||
      status === "mode_required"
    );
  } catch {
    return false;
  }
}
