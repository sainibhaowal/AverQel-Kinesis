import type {
  AgentStep,
  ConversationCompactionState,
  DeepSpaceHistoryMessage,
  DeepSpaceHistoryVersion,
  DeepSpaceMediaArtifact,
  DeepSpaceMessage,
  DeepSpaceStreamEvent,
  DurableMissionRuntimeState,
  MissionCanvasState,
  MissionRuntimeState,
} from "../streaming/deepspace-stream";

export interface DeepSpaceThreadState {
  messages: DeepSpaceMessage[];
  currentConversationId: string | null;
  activeAssistantId: string | null;
  isStreaming: boolean;
  isAgentMode: boolean;
  streamError: {
    code: string;
    message: string;
    category?: "provider" | "request" | "tool" | "runtime" | "ui";
  } | null;
  lastModelName: string | null;
  lastProviderType: string | null;
  lastContextLimit: number | null;
  durableRun: DurableMissionRuntimeState | null;
}

export type DeepSpaceThreadAction =
  | { type: "load_history"; conversationId: string; messages: DeepSpaceHistoryMessage[] }
  | { type: "reset_thread" }
  | { type: "submit_query"; query: string; clientRequestId?: string }
  | { type: "stream_interrupted" }
  | { type: "stream_finished" }
  | {
      type: "stream_failed";
      error: {
        code: string;
        message: string;
        category?: "provider" | "request" | "tool" | "runtime" | "ui";
      };
    }
  | { type: "stream_event"; event: DeepSpaceStreamEvent }
  | { type: "stream_events"; events: DeepSpaceStreamEvent[] }
  | { type: "delete_message_local"; messageId: string }
  | { type: "start_edit"; messageId: string }
  | { type: "cancel_edit"; messageId: string }
  | { type: "update_draft"; messageId: string; content: string }
  | { type: "activate_version"; messageId: string; version: DeepSpaceHistoryVersion }
  | { type: "update_message"; messageId: string; data: Partial<DeepSpaceMessage> }
  | { type: "resume_query"; messageId: string }
  | { type: "resume_user_question"; messageId: string; query: string }
  | { type: "clear_stale_approval"; approvalId: string };

export const initialDeepSpaceThreadState: DeepSpaceThreadState = {
  messages: [],
  currentConversationId: null,
  activeAssistantId: null,
  isStreaming: false,
  isAgentMode: false,
  streamError: null,
  lastModelName: null,
  lastProviderType: null,
  lastContextLimit: null,
  durableRun: null,
};

/** Locate a persisted clarification that is waiting for the user's answer. */
export function findPendingUserQuestion(
  messages: DeepSpaceMessage[],
): { messageId: string; questionId: string } | null {
  const prompt = findPendingUserQuestionPrompt(messages);
  return prompt ? { messageId: prompt.messageId, questionId: prompt.questionId } : null;
}

export interface PendingApprovalPrompt {
  messageId: string;
  approvalId: string;
  toolName?: string;
  data: Record<string, unknown>;
}

export interface StructuredUserQuestionOption {
  label: string;
  description?: string;
}

export interface StructuredUserQuestion {
  id: string;
  question: string;
  header?: string;
  options?: StructuredUserQuestionOption[];
  multi_select?: boolean;
}

export interface PendingUserQuestionPrompt {
  messageId: string;
  questionId: string;
  question: string;
  options: string[];
  questions?: StructuredUserQuestion[];
  mcpConnectionOptions: Array<{
    entry_id: string;
    name: string;
    description: string;
    command: string;
    args: string[];
    permission_notice: string;
  }>;
}

export function extractStructuredQuestions(
  data: Record<string, unknown>,
  toolInput?: Record<string, unknown>,
): StructuredUserQuestion[] {
  const rawQuestions = Array.isArray(data.questions)
    ? data.questions
    : Array.isArray(toolInput?.questions)
      ? toolInput.questions
      : [];
  const parsed: StructuredUserQuestion[] = [];
  for (let idx = 0; idx < rawQuestions.length && parsed.length < 4; idx += 1) {
    const item = rawQuestions[idx];
    if (!item || typeof item !== "object" || Array.isArray(item)) continue;
    const record = item as Record<string, unknown>;
    const qText = String(record.question ?? "").trim();
    if (!qText) continue;
    const rawOpts = Array.isArray(record.options) ? record.options : [];
    const options: StructuredUserQuestionOption[] = rawOpts
      .filter(
        (opt): opt is Record<string, unknown> =>
          Boolean(opt) && typeof opt === "object" && !Array.isArray(opt),
      )
      .map((opt) => ({
        label: String(opt.label ?? "").trim(),
        ...(typeof opt.description === "string" && opt.description.trim()
          ? { description: opt.description.trim() }
          : {}),
      }))
      .filter((opt) => Boolean(opt.label))
      .slice(0, 8);
    parsed.push({
      id: String(record.id ?? `q_${idx + 1}`).trim() || `q_${idx + 1}`,
      question: qText,
      ...(typeof record.header === "string" && record.header.trim()
        ? { header: record.header.trim() }
        : {}),
      ...(options.length > 0 ? { options } : {}),
      ...(record.multi_select === true ? { multi_select: true } : {}),
    });
  }
  return parsed;
}

export function findPendingApprovalPrompt(
  messages: DeepSpaceMessage[],
): PendingApprovalPrompt | null {
  for (let messageIndex = messages.length - 1; messageIndex >= 0; messageIndex -= 1) {
    const message = messages[messageIndex];
    if (!message) continue;
    // Never surface an orphaned approval prompt from an older turn once the
    // user has already moved on to a newer prompt or turn.
    if (message.role === "user") return null;
    if (message.role !== "assistant") continue;
    const pendingStep = [...(message.agentSteps ?? [])]
      .reverse()
      .find((step) => step.type === "permission_request" && step.status === "awaiting_approval");
    const pendingTimeline = [...(message.timeline ?? [])]
      .reverse()
      .find((step) => step.type === "permission" && step.status === "awaiting_approval");
    const pending = pendingStep ?? pendingTimeline;
    if (!pending) return null;
    const data = pending.data ?? {};
    const approvalId = String(data.approval_id ?? "").trim();
    if (!approvalId) return null;
    return {
      messageId: message.id,
      approvalId,
      toolName: pending.toolName,
      data,
    };
  }
  return null;
}

export function findPendingUserQuestionPrompt(
  messages: DeepSpaceMessage[],
): PendingUserQuestionPrompt | null {
  for (let messageIndex = messages.length - 1; messageIndex >= 0; messageIndex -= 1) {
    const message = messages[messageIndex];
    if (message?.role !== "assistant") continue;
    // Answer messages are persisted separately and collapsed back onto the
    // assistant turn during history hydration. Once attached, this turn is
    // no longer resumable even if its durable activity step still says
    // `awaiting_approval`.
    if (message.userQuestionAnswer?.trim()) continue;
    for (let stepIndex = (message.agentSteps?.length ?? 0) - 1; stepIndex >= 0; stepIndex -= 1) {
      const step = message.agentSteps?.[stepIndex];
      const questionId = step?.data?.question_id;
      if (
        step?.type === "ask_user_question" &&
        step.status === "awaiting_approval" &&
        typeof questionId === "string" &&
        questionId.trim() &&
        !step.data?.answer_submitted
      ) {
        const data = step.data ?? {};
        const questions = extractStructuredQuestions(data, step.toolInput);
        const rawQuestion = String(
          data.message ?? data.question ?? data.details ?? questions[0]?.question ?? "",
        ).trim();
        const question = rawQuestion || "DeepSpace needs your input before continuing.";
        const directOptions = Array.isArray(data.options)
          ? data.options
              .map((option) => String(option ?? "").trim())
              .filter(Boolean)
              .slice(0, 8)
          : [];
        const fallbackOptions =
          directOptions.length > 0
            ? directOptions
            : (questions[0]?.options ?? []).map((opt) =>
                opt.description ? `${opt.label} — ${opt.description}` : opt.label,
              );
        const options = fallbackOptions.slice(0, 8);
        const mcpConnectionOptions = Array.isArray(data.mcp_connection_options)
          ? data.mcp_connection_options
              .filter(
                (option): option is Record<string, unknown> =>
                  Boolean(option) && typeof option === "object" && !Array.isArray(option),
              )
              .filter(
                (option) =>
                  typeof option.entry_id === "string" &&
                  typeof option.name === "string" &&
                  typeof option.command === "string" &&
                  Array.isArray(option.args) &&
                  option.args.every((arg) => typeof arg === "string") &&
                  typeof option.permission_notice === "string",
              )
              .slice(0, 5)
              .map((option) => ({
                entry_id: option.entry_id as string,
                name: option.name as string,
                description: typeof option.description === "string" ? option.description : "",
                command: option.command as string,
                args: option.args as string[],
                permission_notice: option.permission_notice as string,
              }))
          : [];
        return {
          messageId: message.id,
          questionId: questionId.trim(),
          question,
          options,
          ...(questions.length > 0 ? { questions } : {}),
          mcpConnectionOptions,
        };
      }
    }
  }
  return null;
}
