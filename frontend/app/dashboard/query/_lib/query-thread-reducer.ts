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
} from "./stream-protocol";
import { normalizeMarkdown } from "./markdown";

import {
  initialQueryThreadState,
  mergeUniqueCitations,
  mergeUniqueBlocks,
  normalizeIncomingBlock,
  normalizeDetail,
  normalizeAgentEvents,
  upsertAgentEvent,
  coerceMetrics,
  normalizeStatusHistory,
  appendStatusEntry,
  createInitialStatusEntry,
  buildMessageIndex,
  parseAssistantContent,
  coerceTrace,
  versionFromHistory,
  applyVersionToMessage,
  fromHistoryMessage,
  captureActiveVersion,
  createUserMessage,
  createAssistantPlaceholder,
  updateMessage,
  updateActiveVersion,
  appendAssistantVersion,
  appendUserVersion,
  activateVersionById,
  resolveTargetAssistantId,
  findLastAssistantId,
  type QueryThreadState,
  type QueryThreadAction,
} from "./query-thread/query-thread-helpers";
export { initialQueryThreadState, type QueryThreadState, type QueryThreadAction };

export function queryThreadReducer(
  state: QueryThreadState,
  action: QueryThreadAction,
): QueryThreadState {
  switch (action.type) {
    case "reset_thread":
      return initialQueryThreadState;

    case "load_history": {
      const messages = action.messages.map(fromHistoryMessage);
      return {
        ...state,
        messages,
        messageIndex: buildMessageIndex(messages),
        currentConversationId: action.conversationId,
        activeAssistantId: null,
        isStreaming: false,
        streamError: null,
        lastModelName:
          (action.messages.findLast((m) => m.role === "assistant")?.metadata_json
            ?.model_name as string) || null,
      };
    }

    case "submit_query": {
      const user = createUserMessage(action.query);
      const assistant = createAssistantPlaceholder();
      const messages = [...state.messages, user, assistant];
      return {
        ...state,
        messages,
        messageIndex: buildMessageIndex(messages),
        activeAssistantId: assistant.id,
        isStreaming: true,
        streamError: null,
      };
    }

    case "start_regenerate":
      return updateMessage(
        {
          ...state,
          activeAssistantId: action.assistantMessageId,
          isStreaming: true,
          streamError: null,
        },
        action.assistantMessageId,
        (message) => appendAssistantVersion(message, "regenerate"),
      );

    case "start_edit":
      return updateMessage(state, action.messageId, (message) => ({
        ...message,
        isEditing: true,
        draftContent: message.content,
      }));

    case "cancel_edit":
      return updateMessage(state, action.messageId, (message) => ({
        ...message,
        isEditing: false,
        draftContent: message.content,
      }));

    case "update_edit_draft":
      return updateMessage(state, action.messageId, (message) => ({
        ...message,
        draftContent: action.value,
      }));

    case "commit_user_edit":
      return updateMessage(state, action.messageId, (message) =>
        appendUserVersion(message, action.content),
      );

    case "activate_version":
      return updateMessage(state, action.messageId, (message) =>
        activateVersionById(message, action.versionId),
      );

    case "delete_message_local": {
      const messages = state.messages.filter((message) => message.id !== action.messageId);
      return {
        ...state,
        messages,
        messageIndex: buildMessageIndex(messages),
        activeAssistantId:
          state.activeAssistantId === action.messageId ? null : state.activeAssistantId,
        isStreaming: state.activeAssistantId === action.messageId ? false : state.isStreaming,
      };
    }

    case "stream_interrupted": {
      const interruptedId = state.activeAssistantId;
      if (!interruptedId) {
        return { ...state, isStreaming: false, activeAssistantId: null, streamError: null };
      }
      return updateMessage(
        { ...state, isStreaming: false, activeAssistantId: null, streamError: null },
        interruptedId,
        (message) => {
          const activeVersion = message.versions.find(
            (item) => item.id === message.activeVersionId,
          );
          const hasContent = Boolean((activeVersion?.content ?? message.content).trim());

          if (!hasContent) {
            if (message.versions.length > 1) {
              const versions = message.versions.slice(0, -1);
              const fallback = versions[versions.length - 1];
              return fallback
                ? applyVersionToMessage(
                    {
                      ...message,
                      versions,
                      versionCount: versions.length,
                    },
                    fallback,
                  )
                : message;
            }
            return message;
          }

          return updateActiveVersion(message, (version) => ({
            ...version,
            status: "ready",
            streamPhase: undefined,
            artifacts: extractArtifactsFromContent(version.content),
            statusHistory: appendStatusEntry(version.statusHistory, {
              label: "Stopped",
              state: "completed",
            }),
          }));
        },
      );
    }

    case "stream_event": {
      const targetAssistantId = resolveTargetAssistantId(state, action.event);
      switch (action.event.event) {
        case "start": {
          const {
            message_id,
            conversation_id,
            started_at,
            operation: op = "new_turn",
          } = action.event.data;

          if (op === "new_turn") {
            return {
              ...state,
              currentConversationId: conversation_id,
              isStreaming: true,
              streamError: null,
            };
          }
          const stateWithTarget = {
            ...state,
            currentConversationId: conversation_id,
            activeAssistantId: message_id,
            isStreaming: true,
            streamError: null,
          };
          return updateMessage(stateWithTarget, message_id, (message) => {
            if (message.status === "streaming") {
              return message;
            }
            const startedAt = started_at;
            const updated = appendAssistantVersion(
              message,
              op === "edit_regenerate" ? "regenerate" : "regenerate",
            );
            return updateActiveVersion(updated, (version) => ({
              ...version,
              metrics: { ...version.metrics, startedAt },
            }));
          });
        }

        case "meta": {
          const {
            conversation_id,
            confidence,
            trace_id,
            cached,
            search_degraded,
            model_name,
            provider_type,
          } = action.event.data;
          if (!targetAssistantId) return state;
          const nextState = {
            ...state,
            currentConversationId: conversation_id,
            activeAssistantId: targetAssistantId,
            lastModelName: (model_name as string) || state.lastModelName,
          };
          return updateMessage(nextState, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              confidence: confidence,
              traceId: trace_id,
              cached: cached,
              searchDegraded: Boolean(search_degraded),
              streamPhase: "grounding",
              metrics: {
                ...version.metrics,
                modelName: model_name,
                providerType: provider_type,
              },
            })),
          );
        }

        case "metrics": {
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              metrics: { ...version.metrics, ...action.event.data },
            })),
          );
        }

        case "thinking": {
          const text = action.event.data.text;
          if (!targetAssistantId || !text) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              thinkingContent: `${version.thinkingContent ?? ""}${text}`.slice(-16000),
            })),
          );
        }

        case "agent_event": {
          const incoming = normalizeAgentEvents([action.event.data])[0];
          if (!targetAssistantId || !incoming) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              agentEvents: upsertAgentEvent(version.agentEvents ?? [], incoming),
              thinkingContent:
                incoming.kind === "thinking" && incoming.detail
                  ? incoming.detail
                  : version.thinkingContent,
            })),
          );
        }

        case "delta": {
          const delta = action.event.data;
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => {
              const raw = (version.rawContent ?? "") + delta.text;
              // Progressive structured answer extraction:
              // During streaming the backend emits raw JSON tokens.  Passing
              // that JSON verbatim to the markdown renderer causes text to be
              // trapped inside CODE blocks (the parser sees backticks/braces
              // in the JSON and misidentifies them).  We try to parse or
              // extract the detailed_analysis field so the user sees clean
              // markdown even while the stream is still in flight.
              let displayContent: string;
              const trimmed = raw.trimStart();
              if (trimmed.startsWith("{")) {
                // Try full JSON parse first (works once the JSON is complete)
                const structured = parseStructuredAnswer(raw);
                if (structured) {
                  displayContent = structuredAnswerToMarkdown(structured);
                } else {
                  // Fallback: regex-extract "detailed_analysis" and "diagram" so far.
                  // Prepending the diagram ensures it stays at the top throughout streaming.
                  const detailMatch = raw.match(
                    /"detailed_analysis"\s*:\s*"([\s\S]*?)(?:"\s*[,}]|$)/,
                  );
                  const diagramMatch = raw.match(
                    /"diagram"\s*:\s*\{"syntax"\s*:\s*"([\s\S]*?)(?:"\s*[,}]|$)/,
                  );

                  let analysisText = "";
                  if (detailMatch) {
                    analysisText = detailMatch[1]
                      .replace(/\\n/g, "\n")
                      .replace(/\\t/g, "\t")
                      .replace(/\\"/g, '"')
                      .replace(/\\\\/g, "\\");
                  }

                  if (diagramMatch) {
                    let diagramSyntax = diagramMatch[1]
                      .replace(/\\n/g, "\n")
                      .replace(/\\t/g, "\t")
                      .replace(/\\"/g, '"')
                      .replace(/\\\\/g, "\\");
                    diagramSyntax = diagramSyntax.trim();

                    if (diagramSyntax) {
                      // STRIP the inline mermaid block from analysisText if it matches diagramSyntax
                      // We use a signature approach to be robust against partial streams
                      const getSignature = (t: string) =>
                        t.replace(/\s+/g, "").replace(/['"]/g, "");
                      const syntaxSig = getSignature(diagramSyntax);

                      const strippedAnalysis = analysisText.replace(
                        /```mermaid\s*([\s\S]*?)(?:```|$)/g,
                        (match, blockContent) => {
                          if (
                            getSignature(blockContent.trim()).startsWith(syntaxSig) ||
                            syntaxSig.startsWith(getSignature(blockContent.trim()))
                          ) {
                            return ""; // Strip the matching or partial matching inline block
                          }
                          return match;
                        },
                      );

                      displayContent = `### Generated Diagram\n\n\`\`\`mermaid\n${diagramSyntax}\n\`\`\`\n\n${strippedAnalysis}`;
                    } else {
                      displayContent = analysisText;
                    }
                  } else {
                    displayContent = analysisText || version.content;
                  }
                }
              } else {
                displayContent = normalizeMarkdown(raw);
              }
              // Metrics calculation
              const now = Date.now();
              const metrics = { ...(version.metrics || {}) };

              if (!metrics.firstTokenAt && delta.text.trim()) {
                metrics.firstTokenAt = new Date(now).toISOString();
                if (metrics.startedAt) {
                  metrics.ttftMs = now - new Date(metrics.startedAt).getTime();
                }
              }

              const totalTokens = estimateTokens(raw);
              metrics.totalTokens = totalTokens;

              if (metrics.firstTokenAt) {
                const durationSec = (now - new Date(metrics.firstTokenAt).getTime()) / 1000;
                if (durationSec > 0.1) {
                  metrics.tokensPerSec = Math.round((totalTokens / durationSec) * 10) / 10;
                }
              }

              return {
                ...version,
                rawContent: raw,
                content: displayContent,
                status: "streaming",
                streamPhase: "answering",
                metrics,
                statusHistory: appendStatusEntry(version.statusHistory, {
                  label: "Answering",
                  state: "running",
                }),
                error: null,
              };
            }),
          );
        }

        case "replace": {
          const replace = action.event.data;
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => {
              const normalized = normalizeMarkdown(replace.content);
              return {
                ...version,
                rawContent: replace.content,
                content: normalized,
                structured: replace.structured ?? null,
                streamPhase: "answering",
              };
            }),
          );
        }

        case "citation": {
          const citation = action.event.data;
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              citations: mergeUniqueCitations(version.citations, citation.item),
            })),
          );
        }

        case "table":
        case "chart":
        case "card":
        case "diagram":
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              blocks: mergeUniqueBlocks(
                version.blocks,
                normalizeIncomingBlock({
                  ...action.event.data,
                  type: action.event.event,
                } as StructuredBlock),
              ),
            })),
          );

        case "status": {
          const status = action.event.data;
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => {
              const labelLower = status.label.toLowerCase();
              let nextPhase: QueryThreadMessage["streamPhase"] = version.streamPhase;
              if (labelLower.includes("search")) nextPhase = "searching";
              else if (labelLower.includes("ground") || labelLower.includes("cit"))
                nextPhase = "grounding";
              else if (labelLower.includes("answer") || labelLower.includes("respond"))
                nextPhase = "answering";
              return {
                ...version,
                streamPhase: nextPhase,
                statusHistory: appendStatusEntry(version.statusHistory, {
                  code: status.code,
                  label: status.label,
                  state: status.state ?? "running",
                  detail: status.detail,
                  timestamp: status.timestamp,
                  durationMs: status.duration_ms,
                  activityKind: status.activity_kind,
                  toolName: status.tool_name,
                  toolRequest: status.tool_request,
                  toolResult: status.tool_result,
                  toolCallId: status.tool_call_id,
                  agentId: status.agent_id,
                  parentToolCallId: status.parent_tool_call_id,
                }),
              };
            }),
          );
        }

        case "files": {
          const files = action.event.data;
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              files: files.items,
            })),
          );
        }

        case "output": {
          const output = action.event.data;
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              output: output.items,
            })),
          );
        }

        case "trace": {
          const trace = action.event.data;
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              trace: trace.trace,
            })),
          );
        }

        case "followups": {
          const followups = action.event.data;
          if (!targetAssistantId) return state;
          return updateMessage(state, targetAssistantId, (message) =>
            updateActiveVersion(message, (version) => ({
              ...version,
              followups: followups.items,
            })),
          );
        }

        case "error": {
          const error = action.event.data;
          if (!targetAssistantId) {
            return {
              ...state,
              isStreaming: false,
              activeAssistantId: null,
              streamError: { code: error.code, message: error.message },
            };
          }
          return updateMessage(
            {
              ...state,
              isStreaming: false,
              activeAssistantId: null,
              streamError: { code: error.code, message: error.message },
            },
            targetAssistantId,
            (message) =>
              updateActiveVersion(message, (version) => ({
                ...version,
                status: "error",
                streamPhase: undefined,
                error: { code: error.code, message: error.message },
                statusHistory: appendStatusEntry(version.statusHistory, {
                  label: "Error",
                  state: "error",
                  detail: error.message,
                }),
              })),
          );
        }

        case "done":
          if (!targetAssistantId) {
            return { ...state, isStreaming: false, activeAssistantId: null };
          }
          return updateMessage(
            { ...state, isStreaming: false, activeAssistantId: null },
            targetAssistantId,
            (message) =>
              updateActiveVersion(message, (version) => ({
                ...version,
                status: "ready",
                streamPhase: undefined,
                artifacts: extractArtifactsFromContent(version.content),
                statusHistory: appendStatusEntry(version.statusHistory, {
                  label: "Completed",
                  state: "completed",
                }),
              })),
          );
      }
      return state;
    }

    case "stream_finished":
      return { ...state, isStreaming: false, activeAssistantId: null };

    case "stream_failed": {
      const failedId = state.activeAssistantId;
      if (!failedId) {
        return { ...state, isStreaming: false, activeAssistantId: null, streamError: action.error };
      }
      return updateMessage(
        { ...state, isStreaming: false, activeAssistantId: null, streamError: action.error },
        failedId,
        (message) =>
          updateActiveVersion(message, (version) => ({
            ...version,
            status: "error",
            streamPhase: undefined,
            error: action.error,
            statusHistory: appendStatusEntry(version.statusHistory, {
              label: "Error",
              state: "error",
              detail: action.error.message,
            }),
          })),
      );
    }
  }

  return state;
}
