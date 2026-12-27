import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/app/context/AuthContext";
import DeepSpaceChatClient from "@/app/dashboard/deepspace/_components/DeepSpaceChatClient";
import { EMPTY_CONVERSATION_ID } from "@/app/dashboard/deepspace/_components/workspace/DeepSpaceGoalBar";

const fetchWithAuthMock = vi.fn();
const startMock = vi.fn();
const cancelMock = vi.fn();
const queueEventHandler: {
  current: ((event: { data?: Record<string, unknown> }) => void) | null;
} = { current: null };
const metricEventHandler: { current: ((event: { type: string }) => void) | null } = {
  current: null,
};
let realtimeConnectionState = "disconnected";

function renderChat(props: Partial<ComponentProps<typeof DeepSpaceChatClient>> = {}) {
  const { activeConversationId = null, ...rest } = props;
  return render(
    <AuthProvider>
      <DeepSpaceChatClient activeConversationId={activeConversationId} {...rest} />
    </AuthProvider>,
  );
}

async function waitForSelectedConversationReady() {
  await waitFor(() => {
    const composer = screen.getByLabelText("DeepSpace composer draft");
    expect(composer.closest("[aria-busy]")).toHaveAttribute("aria-busy", "false");
  });
}

vi.mock("@/lib/api", () => ({
  fetchWithAuth: (...args: unknown[]) => fetchWithAuthMock(...args),
  isDesktopEnvironment: () => false,
  getAccessTokenExpiry: () => null,
}));

vi.mock("@/lib/domain/providers-api", () => ({
  listProviders: vi.fn(async () => []),
  listProviderModels: vi.fn(async () => []),
  refreshProviderModels: vi.fn(async () => []),
  listAssignments: vi.fn(async () => []),
  createAssignment: vi.fn(),
  updateAssignment: vi.fn(),
}));

vi.mock("@/lib/domain/realtime", () => ({
  useRealtimeEvents: (
    handler: (event: { type?: string; data?: Record<string, unknown> }) => void,
    resources: string[],
  ) => {
    if (resources.length === 1 && resources[0] === "queues") {
      queueEventHandler.current = handler;
    }
    if (resources.length === 1 && resources[0] === "metrics") {
      metricEventHandler.current = handler as (event: { type: string }) => void;
      return realtimeConnectionState;
    }
    return "disconnected";
  },
}));

vi.mock("@/app/dashboard/deepspace/_hooks/useDeepSpaceStream", () => ({
  useDeepSpaceStream: (options: {
    onEvent: (event: Record<string, unknown>) => void;
    onTransportError?: (error: { code: string; message: string }) => void;
    onFinally?: () => void;
    onUserCancel?: () => void;
  }) => ({
    start: (...args: unknown[]) => startMock(options, ...args),
    cancel: (...args: unknown[]) => {
      cancelMock(...args);
      options.onUserCancel?.();
    },
    detach: vi.fn(),
    resume: vi.fn(),
  }),
}));

vi.mock("@/app/dashboard/deepspace/_components/composer/DeepSpaceComposer", () => ({
  default: ({
    query,
    isStreaming = false,
    stopping = false,
    onQueryChange,
    onSubmit,
    onStop,
    showActiveResponseControls = false,
    queuedTurns = [],
    editingQueuedTurnId = null,
    onEditQueuedTurn,
    onCancelQueueEdit,
    onSaveQueueEdit,
    onSteerQueuedTurn,
    onRetryFailedTurn,
    workspace = null,
    onDeleteWorkspace,
  }: {
    query: string;
    isStreaming?: boolean;
    stopping?: boolean;
    onQueryChange: (value: string) => void;
    onSubmit: () => void;
    onStop: () => void;
    showActiveResponseControls?: boolean;
    queuedTurns?: Array<{ clientRequestId: string; prompt: string; status?: string }>;
    editingQueuedTurnId?: string | null;
    onEditQueuedTurn?: (requestId: string) => void;
    onCancelQueueEdit?: () => void;
    onSaveQueueEdit?: (requestId: string, message: string) => Promise<boolean>;
    onSteerQueuedTurn?: (requestId: string) => void;
    onRetryFailedTurn?: (requestId: string) => void;
    workspace?: { id: string; name: string } | null;
    onDeleteWorkspace?: (workspaceId: string) => void;
  }) => (
    <div>
      <button type="button" onClick={() => onQueryChange("hi")}>
        Set Query
      </button>
      <textarea
        aria-label="DeepSpace composer draft"
        value={query}
        onChange={(event) => onQueryChange(event.target.value)}
      />
      <button type="button" onClick={onSubmit}>
        Submit Query
      </button>
      {isStreaming ? (
        <button
          type="button"
          onClick={onStop}
          disabled={stopping}
          aria-label={stopping ? "Stopping response" : "Stop response"}
        >
          {stopping ? "Stopping response" : "Stop response"}
        </button>
      ) : null}
      <span data-testid="active-response-controls">{String(showActiveResponseControls)}</span>
      <span data-testid="composer-workspace">{workspace?.name ?? ""}</span>
      <button type="button" onClick={() => onDeleteWorkspace?.("billing-service")}>
        Delete workspace billing-service
      </button>
      {editingQueuedTurnId ? (
        <>
          <button type="button" onClick={onCancelQueueEdit}>
            Cancel queue edit
          </button>
          <button type="button" onClick={() => void onSaveQueueEdit?.(editingQueuedTurnId, query)}>
            Save queue edit
          </button>
        </>
      ) : null}
      <div data-testid="composer-queue">{queuedTurns.map((turn) => turn.prompt).join("|")}</div>
      {queuedTurns.map((turn) => (
        <span key={turn.clientRequestId}>
          {turn.status === "failed" ? (
            <button type="button" onClick={() => onRetryFailedTurn?.(turn.clientRequestId)}>
              Retry prompt
            </button>
          ) : null}
          {turn.status === "queued" ? (
            <>
              <button type="button" onClick={() => onEditQueuedTurn?.(turn.clientRequestId)}>
                Edit {turn.clientRequestId}
              </button>
              <button type="button" onClick={() => onSteerQueuedTurn?.(turn.clientRequestId)}>
                Steer {turn.clientRequestId}
              </button>
            </>
          ) : null}
        </span>
      ))}
    </div>
  ),
}));

vi.mock("@/app/dashboard/deepspace/_components/DeepSpaceThread", () => ({
  default: ({
    messages,
    queuedAssistantId,
    onRegenerate,
    onActivateVersion,
    onSubmitUserQuestion,
  }: {
    messages: Array<{
      role: string;
      content: string;
      id: string;
      error?: { message?: string } | null;
      activeVersionIndex?: number;
      versionCount?: number;
      versions?: Array<{ id: string; version_index: number }>;
    }>;
    queuedAssistantId?: string | null;
    onRegenerate?: (messageId: string) => void;
    onActivateVersion?: (messageId: string, versionId: string) => void;
    onSubmitUserQuestion?: (answer: string) => Promise<void>;
  }) => (
    <div data-testid="deepspace-thread" data-queued-assistant={queuedAssistantId ?? ""}>
      {messages.map((message) => `${message.role}:${message.content}`).join("|")}
      {messages
        .map((message) => message.error?.message ?? "")
        .filter(Boolean)
        .join("|")}
      {messages
        .filter((message) => message.role === "assistant" && (message.versionCount ?? 0) > 1)
        .map((message) => {
          const previousVersion = message.versions?.find(
            (version) => version.version_index === (message.activeVersionIndex ?? 1) - 1,
          );
          const nextVersion = message.versions?.find(
            (version) => version.version_index === (message.activeVersionIndex ?? 1) + 1,
          );
          return (
            <span key={message.id}>
              <button
                type="button"
                aria-label="Previous response version"
                disabled={!previousVersion}
                onClick={() =>
                  previousVersion && onActivateVersion?.(message.id, previousVersion.id)
                }
              >
                Previous response version
              </button>
              <span>
                {message.activeVersionIndex} / {message.versionCount}
              </span>
              <button
                type="button"
                aria-label="Next response version"
                disabled={!nextVersion}
                onClick={() => nextVersion && onActivateVersion?.(message.id, nextVersion.id)}
              >
                Next response version
              </button>
            </span>
          );
        })}
      <button type="button" onClick={() => onRegenerate?.(messages[0]?.id ?? "assistant-1")}>
        Regenerate
      </button>
      <button type="button" onClick={() => void onSubmitUserQuestion?.("Markdown")}>
        Answer Clarification
      </button>
    </div>
  ),
}));

vi.mock("@/app/components/dashboard/ChatSidebar", () => ({
  default: () => null,
}));

vi.mock("@/app/dashboard/query/_components/composer/DeepSpaceScrollTracker", () => ({
  default: () => null,
}));

describe("DeepSpaceChatClient queue, diagnostics, and durable replay", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  beforeEach(() => {
    fetchWithAuthMock.mockReset();
    startMock.mockReset();
    cancelMock.mockReset();
    queueEventHandler.current = null;
    metricEventHandler.current = null;
    realtimeConnectionState = "disconnected";

    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-1",
                role: "assistant",
                content: "Saved DeepSpace answer.",
                created_at: new Date().toISOString(),
                metadata_json: {},
              },
            ],
          }),
        };
      }

      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }

      return { ok: true, json: async () => ({}) };
    });

    startMock.mockImplementation(
      async (options: {
        onEvent: (event: Record<string, unknown>) => void;
        onFinally?: () => void;
      }) => {
        options.onEvent({
          event: "start",
          data: {
            message_id: "assistant-1",
            conversation_id: "conv-1",
            started_at: new Date().toISOString(),
          },
        });
        options.onFinally?.();
      },
    );
  });

  it("shows the selected conversation's existing ID in expanded diagnostics", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/operational-summary") {
        return {
          ok: true,
          json: async () => ({
            sample_size: 1,
            failure_rate: 0,
            p50_latency_ms: 220,
            p95_latency_ms: 220,
            providers: [
              {
                provider: "openai:gpt-4.1",
                sample_size: 1,
                failure_rate: 0,
                p50_latency_ms: 220,
                p95_latency_ms: 220,
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });

    const healthButton = await screen.findByRole("button", { name: /Provider health/i });
    fireEvent.click(healthButton);

    expect(await screen.findByText("conv-1")).toBeInTheDocument();
    expect(fetchWithAuthMock).not.toHaveBeenCalledWith(
      "/deepspace/chats",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("does not treat the empty UUID sentinel as the active chat", async () => {
    renderChat({ activeConversationId: EMPTY_CONVERSATION_ID });
    await waitForSelectedConversationReady();

    expect(fetchWithAuthMock).not.toHaveBeenCalledWith(
      `/deepspace/chats/${EMPTY_CONVERSATION_ID}/messages`,
      expect.anything(),
    );
  });

  it("does not display an impossible p95 below p50 from an API snapshot", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/operational-summary") {
        return {
          ok: true,
          json: async () => ({
            sample_size: 1,
            failure_rate: 0,
            p50_latency_ms: 7936,
            p95_latency_ms: 2011,
            providers: [
              {
                provider: "openai:gpt-4.1",
                sample_size: 1,
                failure_rate: 0,
                p50_latency_ms: 7936,
                p95_latency_ms: 2011,
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });

    const healthButton = await screen.findByRole("button", { name: /Provider health/i });
    fireEvent.click(healthButton);

    expect(await screen.findByText(/p50 — · p95 —/)).toBeInTheDocument();
    expect(screen.queryByText(/2011 ms/)).not.toBeInTheDocument();
    expect(screen.getByText("P50 latency").parentElement).toHaveTextContent("—");
    expect(screen.getByText("P95 latency").parentElement).toHaveTextContent("—");
  });

  it("rejects an operational summary whose provider sample counts do not add up", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/operational-summary") {
        return {
          ok: true,
          json: async () => ({
            sample_size: 2,
            failure_rate: 0,
            p50_latency_ms: 220,
            p95_latency_ms: 220,
            providers: [
              {
                provider: "openai:gpt-4.1",
                sample_size: 1,
                failure_rate: 0,
                p50_latency_ms: 220,
                p95_latency_ms: 220,
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });

    await waitFor(() => {
      expect(
        fetchWithAuthMock.mock.calls.some(
          ([url]) => url === "/deepspace/chats/operational-summary",
        ),
      ).toBe(true);
    });
    await waitForSelectedConversationReady();
    expect(screen.queryByText(/Provider health/)).not.toBeInTheDocument();
  });

  it("refreshes provider metrics after a committed metric event", async () => {
    let sampleSize = 1;
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/operational-summary") {
        return {
          ok: true,
          json: async () => ({
            sample_size: sampleSize,
            failure_rate: 0,
            p50_latency_ms: 220,
            p95_latency_ms: 220,
            providers: [
              {
                provider: "openai:gpt-4.1",
                sample_size: sampleSize,
                failure_rate: 0,
                p50_latency_ms: 220,
                p95_latency_ms: 220,
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    fireEvent.click(await screen.findByRole("button", { name: /Provider health/i }));
    expect(await screen.findByText(/1 recent requests/)).toBeInTheDocument();
    expect(metricEventHandler.current).toBeTypeOf("function");

    sampleSize = 2;
    await act(async () => {
      metricEventHandler.current?.({ type: "deepspace.metric.recorded" });
    });

    expect(await screen.findByText(/2 recent requests/)).toBeInTheDocument();
  });

  it("re-reads provider metrics when realtime reconnects", async () => {
    let sampleSize = 1;
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/operational-summary") {
        return {
          ok: true,
          json: async () => ({
            sample_size: sampleSize,
            failure_rate: 0,
            p50_latency_ms: 220,
            p95_latency_ms: 220,
            providers: [
              {
                provider: "openai:gpt-4.1",
                sample_size: sampleSize,
                failure_rate: 0,
                p50_latency_ms: 220,
                p95_latency_ms: 220,
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => [] };
      }
      return { ok: true, json: async () => ({}) };
    });

    const view = renderChat({ activeConversationId: "conv-1" });
    fireEvent.click(await screen.findByRole("button", { name: /Provider health/i }));
    expect(await screen.findByText(/1 recent requests/)).toBeInTheDocument();
    const initialRequestCount = fetchWithAuthMock.mock.calls.filter(
      ([url]) => url === "/deepspace/chats/operational-summary",
    ).length;

    sampleSize = 3;
    realtimeConnectionState = "connected";
    view.rerender(
      <AuthProvider>
        <DeepSpaceChatClient activeConversationId="conv-1" />
      </AuthProvider>,
    );

    expect(await screen.findByText(/3 recent requests/)).toBeInTheDocument();
    expect(
      fetchWithAuthMock.mock.calls.filter(([url]) => url === "/deepspace/chats/operational-summary")
        .length,
    ).toBeGreaterThan(initialRequestCount);
  });

  it("reconnects to an active durable run after a page reload without starting a second run", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "user-running-1",
                role: "user",
                content: "Search recent reports",
                created_at: new Date().toISOString(),
                metadata_json: {},
              },
              {
                id: "assistant-running-1",
                role: "assistant",
                content: "",
                created_at: new Date().toISOString(),
                metadata_json: {
                  status: "streaming",
                  runtime_active: true,
                  client_request_id: "request-running-1",
                },
              },
            ],
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return {
          ok: true,
          json: async () => [
            {
              client_request_id: "request-running-1",
              prompt: "Search recent reports",
              priority: 0,
              sequence: 1,
              status: "queued",
            },
          ],
        };
      }
      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementationOnce(async () => {});

    renderChat({ activeConversationId: "conv-1" });

    await waitFor(() => {
      expect(startMock).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({
          body: expect.objectContaining({
            conversation_id: "conv-1",
            client_request_id: "request-running-1",
            reconnect: true,
          }),
        }),
      );
    });
    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveAttribute(
        "data-queued-assistant",
        "assistant-running-1",
      );
      expect(screen.getByTestId("composer-queue")).not.toHaveTextContent("Search recent reports");
      expect(screen.getByTestId("active-response-controls")).toHaveTextContent("true");
    });
  });

  it("keeps the active queued prompt in the thread instead of listing it twice", async () => {
    let queueRows: Array<Record<string, unknown>> = [];
    let requestId = "";
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => queueRows };
      }
      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementationOnce(
      async (_options: unknown, request: { body: { client_request_id: string } }) => {
        requestId = request.body.client_request_id;
      },
    );

    renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => expect(screen.getByTestId("deepspace-thread")).toBeInTheDocument());
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(startMock).toHaveBeenCalled();
    });
    expect(requestId).toBeTruthy();
    expect(queueEventHandler.current).toBeTypeOf("function");

    queueRows = [
      {
        client_request_id: requestId,
        prompt: "hi",
        priority: 0,
        sequence: 1,
        status: "queued",
      },
      {
        client_request_id: "later-request",
        prompt: "Another queued prompt",
        priority: 0,
        sequence: 2,
        status: "queued",
      },
    ];
    act(() => queueEventHandler.current?.({ data: { conversation_id: "conv-1" } }));

    await waitFor(() => {
      expect(
        screen.getByTestId("deepspace-thread").getAttribute("data-queued-assistant"),
      ).toBeTruthy();
      expect(screen.getByTestId("composer-queue")).toHaveTextContent("Another queued prompt");
    });
    expect(screen.getByTestId("deepspace-thread")).toHaveTextContent("user:hi");
    expect(screen.getByTestId("composer-queue")).not.toHaveTextContent("hi");

    queueRows = [queueRows[1]!];
    act(() => queueEventHandler.current?.({ data: { conversation_id: "conv-1" } }));

    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveAttribute("data-queued-assistant", "");
      expect(screen.getByTestId("composer-queue")).toHaveTextContent("Another queued prompt");
    });
  });

  it("refreshes queue events for a conversation created by the stream", async () => {
    let queueRows: Array<Record<string, unknown>> = [];
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/queue") {
        return { ok: true, json: async () => queueRows };
      }
      return { ok: true, json: async () => ({}) };
    });
    startMock.mockImplementationOnce(
      async (options: { onEvent: (event: Record<string, unknown>) => void }) => {
        options.onEvent({
          event: "start",
          data: {
            message_id: "assistant-created-1",
            conversation_id: "conv-1",
            started_at: new Date().toISOString(),
          },
        });
      },
    );

    renderChat();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(screen.getByTestId("deepspace-thread")).toHaveAttribute("data-queued-assistant", "");
    });
    queueRows = [
      {
        client_request_id: "follow-up-request",
        prompt: "Follow-up while the worker runs",
        priority: 0,
        sequence: 1,
        status: "queued",
      },
    ];
    act(() => queueEventHandler.current?.({ data: { conversation_id: "conv-1" } }));

    await waitFor(() => {
      expect(screen.getByTestId("composer-queue")).toHaveTextContent(
        "Follow-up while the worker runs",
      );
    });
  });

  it("never treats a normal composer message as an answer to an older clarification", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-question-1",
                role: "assistant",
                content: "Which format should I use?",
                created_at: new Date().toISOString(),
                metadata_json: {
                  status: "awaiting_user",
                  pending_user_question: {
                    question_id: "question-1",
                    message: "Which format should I use?",
                  },
                  agent_steps: [
                    {
                      id: "question-step-1",
                      type: "ask_user_question",
                      status: "awaiting_approval",
                      data: {
                        question_id: "question-1",
                        message: "Which format should I use?",
                      },
                    },
                  ],
                },
              },
            ],
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });

    await waitFor(() => expect(screen.getByTestId("deepspace-thread")).toBeInTheDocument());
    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(startMock).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({
          body: expect.objectContaining({ message: "hi", conversation_id: "conv-1" }),
        }),
      );
    });
    const body = startMock.mock.calls.at(-1)?.[1]?.body as Record<string, unknown>;
    expect(body.resume_user_question_id).toBeUndefined();
  });

  it("resumes a clarification only from its explicit answer control", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return {
          ok: true,
          json: async () => ({
            messages: [
              {
                id: "assistant-question-1",
                role: "assistant",
                content: "Which format should I use?",
                created_at: new Date().toISOString(),
                metadata_json: {
                  status: "awaiting_user",
                  pending_user_question: {
                    question_id: "question-1",
                    message: "Which format should I use?",
                  },
                  agent_steps: [
                    {
                      id: "question-step-1",
                      type: "ask_user_question",
                      status: "awaiting_approval",
                      data: { question_id: "question-1", message: "Which format should I use?" },
                    },
                  ],
                },
              },
            ],
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => expect(screen.getByTestId("deepspace-thread")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Answer Clarification" }));

    await waitFor(() => {
      expect(startMock).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({
          body: expect.objectContaining({
            message: "Markdown",
            resume_user_question_id: "question-1",
          }),
        }),
      );
    });
  });

  it("forwards streamed write-tool markdown to the live note preview and commits the saved note", async () => {
    const onAgentNotePreview = vi.fn();
    const onAgentNoteCommitted = vi.fn();
    startMock.mockImplementationOnce(
      async (options: {
        onEvent: (event: Record<string, unknown>) => void;
        onFinally?: () => void;
      }) => {
        options.onEvent({
          event: "start",
          data: { message_id: "assistant-1", conversation_id: "conv-1" },
        });
        options.onEvent({
          event: "tool_delta",
          data: {
            step_id: "tool_stream_1_0",
            tool_name: "write",
            text: '{"markdown":"# Live',
          },
        });
        options.onEvent({
          event: "tool_delta",
          data: {
            step_id: "tool_stream_1_0",
            tool_name: "write",
            text: ' note","mode":"replace"}',
          },
        });
        options.onEvent({
          event: "tool_result",
          data: {
            step_id: "tool_stream_1_0",
            tool_name: "write",
            output: JSON.stringify({ content_html: "<h1>Live note</h1>" }),
          },
        });
        options.onEvent({ event: "done", data: {} });
        options.onFinally?.();
      },
    );

    renderChat({
      activeConversationId: "conv-1",
      onAgentNotePreview,
      onAgentNoteCommitted,
    });

    await waitForSelectedConversationReady();
    fireEvent.click(screen.getByRole("button", { name: "Set Query" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Query" }));

    await waitFor(() => {
      expect(onAgentNotePreview).toHaveBeenLastCalledWith({
        conversationId: "conv-1",
        markdown: "# Live note",
        mode: "replace",
        status: "streaming",
      });
      expect(onAgentNoteCommitted).toHaveBeenCalledWith({
        conversationId: "conv-1",
        contentHtml: "<h1>Live note</h1>",
      });
    });
  });

  it("waits for a worker claim before reconnecting a queued prompt", async () => {
    let queueIsClaimed = false;
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return {
          ok: true,
          json: async () => [
            {
              client_request_id: "queued-next",
              prompt: "Run the first pending prompt",
              priority: 0,
              sequence: 1,
              status: "queued",
            },
          ],
        };
      }
      if (url === "/deepspace/chats/conv-1/queue/state") {
        return {
          ok: true,
          json: async () => ({
            paused: false,
            active_request_id: queueIsClaimed ? "queued-next" : null,
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => {
      expect(
        fetchWithAuthMock.mock.calls.some(([url]) => url === "/deepspace/chats/conv-1/queue/state"),
      ).toBe(true);
    });
    expect(startMock).not.toHaveBeenCalled();

    queueIsClaimed = true;
    await act(async () => {
      queueEventHandler.current?.({ data: { conversation_id: "conv-1" } });
      await Promise.resolve();
    });

    await waitFor(() => {
      expect(startMock).toHaveBeenCalledWith(
        expect.anything(),
        expect.objectContaining({
          body: expect.objectContaining({
            conversation_id: "conv-1",
            client_request_id: "queued-next",
            reconnect: true,
          }),
        }),
      );
    });
    expect(startMock).toHaveBeenCalledTimes(1);
  });

  it("shows failed turns with a retry action and does not reconnect before a worker claims the retry", async () => {
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue" && init?.method === "POST") {
        return {
          ok: true,
          json: async () => ({ client_request_id: "retry-attempt" }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return {
          ok: true,
          json: async () => [
            {
              client_request_id: "failed-attempt",
              prompt: "Failed saved prompt",
              priority: 0,
              sequence: 1,
              status: "failed",
              error: "Provider temporarily unavailable",
            },
            {
              client_request_id: "retry-attempt",
              prompt: "Original saved prompt",
              priority: 1,
              sequence: 2,
              status: "queued",
            },
          ],
        };
      }
      if (url === "/deepspace/chats/conv-1/queue/state") {
        return { ok: true, json: async () => ({ paused: false, active_request_id: null }) };
      }
      if (url === "/deepspace/chats/conv-1/queue/failed-attempt/retry") {
        return {
          ok: true,
          json: async () => ({ client_request_id: "retry-attempt", status: "queued" }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });

    await waitFor(() => {
      expect(screen.getByTestId("composer-queue")).toHaveTextContent("Original saved prompt");
      expect(screen.getByTestId("composer-queue")).toHaveTextContent("Failed saved prompt");
    });
    expect(screen.getByRole("button", { name: "Retry prompt" })).toBeVisible();
    expect(startMock).not.toHaveBeenCalled();
  });

  it("steers a pending turn without reconnecting until its worker claims it", async () => {
    let activeRequestId: string | null = "active-turn";
    let workerClaimed = false;
    const cancellationBodies: Array<Record<string, unknown>> = [];
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue") {
        return {
          ok: true,
          json: async () => [
            {
              client_request_id: "pending-turn",
              prompt: "Prioritize this pending prompt",
              priority: 0,
              sequence: 2,
              status: "queued",
            },
          ],
        };
      }
      if (url === "/deepspace/chats/conv-1/queue/state") {
        return {
          ok: true,
          json: async () => ({
            paused: false,
            active_request_id: workerClaimed ? "pending-turn" : activeRequestId,
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/queue/pending-turn/steer") {
        return {
          ok: true,
          json: async () => ({
            client_request_id: "pending-turn",
            prompt: "Prioritize this pending prompt",
            priority: 1,
            sequence: 2,
            status: "queued",
          }),
        };
      }
      if (url === "/deepspace/chats/conv-1/cancel") {
        cancellationBodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
        activeRequestId = null;
        return {
          ok: true,
          status: 204,
          headers: { get: () => "1" },
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    await waitFor(() => expect(startMock).toHaveBeenCalledTimes(1));
    expect(startMock.mock.calls[0]?.[1]).toMatchObject({
      body: expect.objectContaining({ client_request_id: "active-turn", reconnect: true }),
    });

    fireEvent.click(await screen.findByRole("button", { name: "Steer pending-turn" }));
    await waitFor(() => expect(cancellationBodies).toEqual([{ client_request_id: "active-turn" }]));
    expect(startMock).toHaveBeenCalledTimes(1);

    workerClaimed = true;
    await act(async () => {
      queueEventHandler.current?.({ data: { conversation_id: "conv-1" } });
      await Promise.resolve();
    });
    await waitFor(() => expect(startMock).toHaveBeenCalledTimes(2));
    expect(startMock.mock.calls[1]?.[1]).toMatchObject({
      body: expect.objectContaining({ client_request_id: "pending-turn", reconnect: true }),
    });
  });

  it("edits a queued prompt through PATCH and keeps it in its original FIFO slot", async () => {
    const queueRows = [
      {
        client_request_id: "first-request",
        prompt: "First queued prompt",
        priority: 0,
        sequence: 1,
        status: "queued",
      },
      {
        client_request_id: "middle-request",
        prompt: "Original middle prompt",
        priority: 0,
        sequence: 2,
        status: "queued",
      },
      {
        client_request_id: "last-request",
        prompt: "Last queued prompt",
        priority: 0,
        sequence: 3,
        status: "queued",
      },
    ];
    fetchWithAuthMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/deepspace/chats/conv-1/messages") {
        return { ok: true, json: async () => ({ messages: [] }) };
      }
      if (url === "/deepspace/chats/conv-1/queue" && !init?.method) {
        return { ok: true, json: async () => queueRows };
      }
      if (url === "/deepspace/chats/conv-1/queue/middle-request" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body)) as { message: string; expected_prompt: string };
        expect(body).toEqual({
          message: "Revised middle prompt",
          expected_prompt: "Original middle prompt",
        });
        return {
          ok: true,
          json: async () => ({
            ...queueRows[1],
            prompt: body.message,
          }),
        };
      }
      return { ok: true, json: async () => ({}) };
    });

    renderChat({ activeConversationId: "conv-1" });
    fireEvent.click(await screen.findByRole("button", { name: "Set Query" }));
    fireEvent.click(await screen.findByRole("button", { name: "Edit middle-request" }));

    const composer = screen.getByRole("textbox", { name: "DeepSpace composer draft" });
    expect(composer).toHaveValue("Original middle prompt");
    fireEvent.change(composer, { target: { value: "Revised middle prompt" } });
    fireEvent.click(screen.getByRole("button", { name: "Save queue edit" }));

    await waitFor(() => {
      expect(screen.getByTestId("composer-queue")).toHaveTextContent(
        "First queued prompt|Revised middle prompt|Last queued prompt",
      );
      expect(composer).toHaveValue("hi");
    });
    expect(
      fetchWithAuthMock.mock.calls.some(
        ([url, init]) =>
          url === "/deepspace/chats/conv-1/queue/middle-request" && init?.method === "PATCH",
      ),
    ).toBe(true);
    expect(startMock).not.toHaveBeenCalled();
  });
});
