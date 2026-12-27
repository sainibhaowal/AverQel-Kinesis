import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import DeepSpaceThinkingPanel from "@/app/dashboard/deepspace/_components/DeepSpaceThinkingPanel";
import DeepSpaceTaskPlanDrawer from "@/app/dashboard/deepspace/_components/panels/DeepSpaceTaskPlanDrawer";

describe("DeepSpace verified task progress", () => {
  it("keeps the active task and its running indicator visible when collapsed", () => {
    render(
      <DeepSpaceTaskPlanDrawer
        isStreaming
        progress={{
          completed: 1,
          verified: false,
          tasks: [
            { id: "research", content: "Research sources", status: "completed" },
            {
              id: "read",
              content: "Read primary sources",
              active_form: "Reading the official papers",
              status: "in_progress",
            },
            { id: "write", content: "Write the case study", status: "pending" },
          ],
        }}
      />,
    );

    const toggle = screen.getByRole("button", { name: /task plan/i });
    if (toggle.getAttribute("aria-expanded") === "true") fireEvent.click(toggle);

    expect(toggle).toHaveAttribute("aria-expanded", "false");
    const activeSummary = screen.getByTestId("deepspace-active-task-summary");
    expect(activeSummary).toHaveTextContent("Active");
    expect(within(activeSummary).getByLabelText("In progress")).toBeInTheDocument();
    expect(screen.getAllByText("Reading the official papers").length).toBeGreaterThan(0);
  });

  it("stays collapsed when stopped and can be dismissed", () => {
    render(
      <DeepSpaceTaskPlanDrawer
        isStreaming={false}
        progress={{
          completed: 0,
          verified: false,
          tasks: [{ id: "1", content: "Research", status: "pending" }],
        }}
      />,
    );

    const toggle = screen.getByRole("button", { name: /task plan/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    const dismiss = screen.getByRole("button", { name: "Hide plan" });
    fireEvent.click(dismiss);
    expect(screen.queryByTestId("deepspace-task-plan-drawer")).not.toBeInTheDocument();
  });

  it("shows live activity metrics summary right under Thinking & activity without expanding", () => {
    render(
      <DeepSpaceThinkingPanel
        content=""
        isStreaming={false}
        timeline={[
          {
            id: "t1",
            stepId: "t1",
            turnIndex: 0,
            phase: "thinking",
            startedAt: "2026-11-25T00:00:00Z",
            type: "thinking",
            title: "Think 1",
            status: "completed",
          },
          {
            id: "t2",
            stepId: "t2",
            turnIndex: 0,
            phase: "thinking",
            startedAt: "2026-11-25T00:00:01Z",
            type: "tool_call",
            toolName: "bash",
            title: "Run",
            status: "completed",
          },
          {
            id: "t3",
            stepId: "t3",
            turnIndex: 0,
            phase: "thinking",
            startedAt: "2026-11-25T00:00:02Z",
            type: "tool_call",
            toolName: "bash",
            title: "Run 2",
            status: "completed",
          },
          {
            id: "t4",
            stepId: "t4",
            turnIndex: 0,
            phase: "thinking",
            startedAt: "2026-11-25T00:00:03Z",
            type: "tool_call",
            toolName: "edit_file",
            title: "Edit",
            status: "completed",
          },
          {
            id: "t5",
            stepId: "t5",
            turnIndex: 0,
            phase: "thinking",
            startedAt: "2026-11-25T00:00:04Z",
            type: "tool_call",
            toolName: "read_file",
            title: "Read",
            status: "completed",
          },
          {
            id: "t6",
            stepId: "t6",
            turnIndex: 0,
            phase: "thinking",
            startedAt: "2026-11-25T00:00:05Z",
            type: "tool_call",
            toolName: "browser_screenshot",
            title: "Shot",
            status: "completed",
          },
        ]}
      />,
    );

    expect(screen.getByTestId("thinking-activity-metrics")).toHaveTextContent(
      "2 commands, 1 edit, 1 thought, 1 read, 1 tool",
    );
  });

  it("shows a queued turn as waiting until the worker starts it", () => {
    const { rerender } = render(<DeepSpaceThinkingPanel content="" isStreaming isQueued />);

    expect(screen.getByText("Queued")).toBeInTheDocument();
    expect(screen.getByText("Waiting for your turn to start")).toBeInTheDocument();
    expect(screen.getByText("Your message is saved and waiting to start.")).toBeInTheDocument();
    expect(screen.queryByText(/Working for/)).not.toBeInTheDocument();
    expect(screen.queryByText("Waiting for the model and tools…")).not.toBeInTheDocument();

    rerender(<DeepSpaceThinkingPanel content="" isStreaming />);

    expect(screen.getByText("Thinking & activity…")).toBeInTheDocument();
    expect(screen.getByText("Waiting for the model and tools…")).toBeInTheDocument();
    expect(screen.queryByText("Queued")).not.toBeInTheDocument();
  });

  it("starts the active timer from the resumed answer instead of old timeline history", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-10T03:15:00.000Z"));
    const { unmount } = render(
      <DeepSpaceThinkingPanel
        content=""
        isStreaming
        startedAt="2026-11-10T03:14:55.000Z"
        timeline={[
          {
            id: "old-question",
            stepId: "old-question",
            turnIndex: 1,
            phase: "exploring",
            type: "permission",
            title: "Clarification Needed",
            status: "completed",
            startedAt: "2026-11-10T02:14:00.000Z",
            completedAt: "2026-11-10T02:14:02.000Z",
            toolName: "ask_user",
            toolId: "question-1",
          },
        ]}
      />,
    );

    expect(screen.getByText("Working for 5 seconds")).toBeInTheDocument();
    expect(screen.queryByText(/Working for 61m/)).not.toBeInTheDocument();
    unmount();
    vi.useRealTimers();
  });

  it("shows a persisted active task as paused after a failed stream", () => {
    render(
      <DeepSpaceTaskPlanDrawer
        isStreaming={false}
        progress={{
          completed: 1,
          verified: false,
          tasks: [
            { id: "research", content: "Research sources", status: "completed" },
            { id: "write", content: "Write the report", status: "in_progress" },
          ],
        }}
      />,
    );

    const toggle = screen.getByRole("button", { name: /task plan/i });
    expect(toggle).toHaveTextContent("Paused");
    expect(
      within(screen.getByTestId("deepspace-active-task-summary")).getByLabelText("Paused"),
    ).toBeInTheDocument();
    expect(screen.getByText("Paused · retry to continue")).toBeInTheDocument();
  });

  it("keeps persisted model thinking visible when tool steps are restored", () => {
    render(
      <DeepSpaceThinkingPanel
        content="I checked the sources and will summarize the verified findings."
        isStreaming={false}
        timeline={[
          {
            id: "search-result",
            stepId: "search-result",
            turnIndex: 1,
            phase: "exploring",
            type: "tool_call",
            title: "Searching the web",
            status: "completed",
            startedAt: "2026-08-09T00:00:00Z",
            completedAt: "2026-08-09T00:00:01Z",
            toolName: "web_search",
            toolId: "call-1",
          },
        ]}
      />,
    );

    expect(screen.getByTestId("deepspace-thinking-stream")).toHaveTextContent(
      "I checked the sources",
    );
    expect(screen.getByText("Searching the web")).toBeInTheDocument();
  });

  it("opens saved reasoning content by default and still allows it to be collapsed", () => {
    render(
      <DeepSpaceThinkingPanel
        content="Reasoning completed (42 reasoning tokens)."
        isStreaming={false}
      />,
    );

    const toggle = screen.getByRole("button", { name: /thinking & activity/i });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("deepspace-thinking-stream")).toHaveTextContent(
      "Reasoning completed (42 reasoning tokens).",
    );

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("keeps task progress out of Thinking & activity", () => {
    render(
      <DeepSpaceThinkingPanel
        content=""
        isStreaming={false}
        timeline={[
          {
            id: "todo-result",
            stepId: "todo-result",
            turnIndex: 1,
            phase: "verifying",
            type: "tool_call",
            title: "Check Task Ledger",
            status: "completed",
            startedAt: new Date().toISOString(),
            completedAt: new Date().toISOString(),
            toolName: "todo_write",
            toolId: "call-1",
            toolInput: { operation: "check" },
            toolOutput: JSON.stringify({
              completed_count: 1,
              tasks: [
                { id: "task-1", content: "Research sources", status: "completed" },
                { id: "task-2", content: "Write the report", status: "in_progress" },
              ],
            }),
          },
        ]}
      />,
    );

    expect(screen.queryByTestId("deepspace-task-progress")).not.toBeInTheDocument();
    expect(screen.getByText("Check Task Ledger")).toBeInTheDocument();
  });

  it("keeps duplicate provider step ids as separate timeline entries", () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined);

    render(
      <DeepSpaceThinkingPanel
        content=""
        isStreaming={false}
        timeline={[
          {
            id: "discover_tools-completed-0",
            stepId: "discover_tools-completed-0",
            turnIndex: 0,
            phase: "exploring",
            type: "tool_call",
            title: "Discover tools",
            status: "completed",
            startedAt: "2026-08-09T00:00:00Z",
            completedAt: "2026-08-09T00:00:01Z",
            toolName: "discover_tools",
          },
          {
            id: "discover_tools-completed-0",
            stepId: "discover_tools-completed-0",
            turnIndex: 0,
            phase: "exploring",
            type: "tool_call",
            title: "Discover tools again",
            status: "completed",
            startedAt: "2026-08-09T00:00:02Z",
            completedAt: "2026-08-09T00:00:03Z",
            toolName: "discover_tools",
          },
        ]}
      />,
    );

    expect(screen.getAllByTestId("deepspace-timeline-step")).toHaveLength(2);
    expect(consoleError.mock.calls.some(([message]) => String(message).includes("same key"))).toBe(
      false,
    );
    consoleError.mockRestore();
  });

  it("collapses completed timeline entries while keeping the live entry open", () => {
    const { rerender } = render(
      <DeepSpaceThinkingPanel
        content=""
        isStreaming
        timeline={[
          {
            id: "finished-step",
            stepId: "finished-step",
            turnIndex: 1,
            phase: "exploring",
            type: "thinking",
            title: "Completed thought",
            details: "The completed details remain available when expanded.",
            status: "completed",
            startedAt: "2026-08-09T00:00:00Z",
            completedAt: "2026-08-09T00:00:01Z",
          },
          {
            id: "live-step",
            stepId: "live-step",
            turnIndex: 1,
            phase: "testing",
            type: "tool_call",
            title: "Live tool call",
            status: "running",
            startedAt: "2026-08-09T00:00:02Z",
            toolName: "web_search",
          },
        ]}
      />,
    );

    const completedBanner = screen.getByRole("button", { name: /Completed thought/i });
    const liveBanner = screen.getByRole("button", { name: /Live tool call/i });
    expect(completedBanner).toHaveAttribute("aria-expanded", "false");
    expect(liveBanner).toHaveAttribute("aria-expanded", "true");

    fireEvent.click(completedBanner);
    expect(completedBanner).toHaveAttribute("aria-expanded", "true");

    rerender(
      <DeepSpaceThinkingPanel
        content=""
        isStreaming={false}
        timeline={[
          {
            id: "finished-step",
            stepId: "finished-step",
            turnIndex: 1,
            phase: "exploring",
            type: "thinking",
            title: "Completed thought",
            details: "The completed details remain available when expanded.",
            status: "completed",
            startedAt: "2026-08-09T00:00:00Z",
            completedAt: "2026-08-09T00:00:01Z",
          },
          {
            id: "live-step",
            stepId: "live-step",
            turnIndex: 1,
            phase: "testing",
            type: "tool_call",
            title: "Live tool call",
            status: "completed",
            startedAt: "2026-08-09T00:00:02Z",
            completedAt: "2026-08-09T00:00:03Z",
            toolName: "web_search",
          },
        ]}
      />,
    );

    expect(screen.getByRole("button", { name: /Completed thought/i })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(screen.getByRole("button", { name: /Live tool call/i })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
  });

  it("keeps the complete internal thought available in its scrollable detail panel", () => {
    const fullThought = `${"reasoning ".repeat(3000)}END-OF-INTERNAL-THOUGHT`;
    render(
      <DeepSpaceThinkingPanel
        content=""
        isStreaming={false}
        timeline={[
          {
            id: "complete-thought",
            stepId: "complete-thought",
            turnIndex: 1,
            phase: "thinking",
            type: "thinking",
            title: "Internal Thought",
            details: fullThought,
            status: "completed",
            startedAt: "2026-08-09T00:00:00Z",
            completedAt: "2026-08-09T00:00:01Z",
          },
        ]}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /internal thought/i }));
    expect(screen.getByText(/END-OF-INTERNAL-THOUGHT/)).toBeInTheDocument();
    expect(screen.queryByText(/more characters/)).not.toBeInTheDocument();
  });

  it("returns focus to the timeline trigger before an active entry is hidden", () => {
    const runningStep = {
      id: "focus-safe-step",
      stepId: "focus-safe-step",
      turnIndex: 1,
      phase: "exploring" as const,
      type: "tool_call" as const,
      title: "Read document",
      status: "running" as const,
      startedAt: "2026-08-09T00:00:00Z",
      toolName: "document_read",
      toolOutput: "Reading the selected document.",
    };
    const { rerender } = render(
      <DeepSpaceThinkingPanel content="" isStreaming timeline={[runningStep]} />,
    );

    const detailsButton = screen.getByRole("button", { name: /live tool output/i });
    detailsButton.focus();
    expect(detailsButton).toHaveFocus();

    rerender(
      <DeepSpaceThinkingPanel
        content=""
        isStreaming
        timeline={[{ ...runningStep, status: "completed", completedAt: "2026-08-09T00:00:01Z" }]}
      />,
    );

    expect(screen.getByRole("button", { name: /read document/i })).toHaveFocus();
  });
});
