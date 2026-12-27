"use client";

import {
  Bot,
  BookOpen,
  BrainCircuit,
  Check,
  ChevronDown,
  ChevronRight,
  CircleX,
  FileSearch,
  LoaderCircle,
  MessageSquare,
  Search,
  Sparkles,
  Table2,
  Wrench,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
  activityToolLabel,
  AnimatedDisclosure,
  requestSummary,
  ToolPayloadDetails,
} from "./QueryActivityDetails";
import type { MessageMetrics, QueryAgentEvent } from "../../_lib/stream-protocol";

interface QueryAgentTimelineProps {
  events: QueryAgentEvent[];
  isStreaming?: boolean;
  startedAt?: string;
  metrics?: MessageMetrics;
}

function parseTime(value?: string): number | null {
  if (!value) return null;
  const trimmed = value.trim();
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed);
  const normalized = !hasZone && /^\d{4}-\d{2}-\d{2}T/.test(trimmed) ? `${trimmed}Z` : trimmed;
  const parsed = Date.parse(normalized);
  return Number.isNaN(parsed) ? null : parsed;
}

function formatElapsed(milliseconds: number): string {
  const seconds = Math.max(0, milliseconds) / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  return `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;
}

function isSearchTool(toolName?: string): boolean {
  return Boolean(toolName && (toolName.includes("search") || toolName.includes("rerank")));
}

function TimelineIconSlot({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      data-query-timeline-icon
      className={`inline-flex size-3.5 shrink-0 items-center justify-center ${className}`}
    >
      {children}
    </span>
  );
}

function EventIcon({ event }: { event: QueryAgentEvent }) {
  if (event.status === "running") {
    return (
      <LoaderCircle aria-hidden="true" className="text-primary size-3.5 shrink-0 animate-spin" />
    );
  }
  if (event.status === "error" || event.kind === "error") {
    return <CircleX aria-hidden="true" className="size-3.5 shrink-0 text-red-400" />;
  }
  switch (event.kind) {
    case "turn_start":
      return <Sparkles aria-hidden="true" className="text-primary/75 size-3.5 shrink-0" />;
    case "thinking":
      return <BrainCircuit aria-hidden="true" className="text-primary/75 size-3.5 shrink-0" />;
    case "tool_call":
    case "tool_result":
      if (isSearchTool(event.toolName)) {
        return <Search aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
      }
      if (event.toolName?.includes("read")) {
        return <BookOpen aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
      }
      if (event.toolName?.includes("dataset")) {
        return <Table2 aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
      }
      if (event.toolName?.includes("document")) {
        return <FileSearch aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
      }
      return <Wrench aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
    case "agent_start":
    case "agent_end":
      return <Bot aria-hidden="true" className="text-primary/75 size-3.5 shrink-0" />;
    case "answer":
      return <MessageSquare aria-hidden="true" className="size-3.5 shrink-0 text-emerald-400" />;
    default:
      return <Check aria-hidden="true" className="size-3.5 shrink-0 text-emerald-400" />;
  }
}

function stateLabel(event: QueryAgentEvent): string {
  if (event.status === "running") return "running";
  if (event.status === "error") return "failed";
  if (event.status === "completed") {
    if (event.toolName?.includes("search")) return "searched";
    if (event.toolName?.includes("rerank")) return "reranked";
    if (event.toolName?.includes("read")) return "read";
  }
  if (event.durationMs !== undefined) return formatElapsed(event.durationMs);
  return "completed";
}

function publicEventTitle(event: QueryAgentEvent): string {
  if (event.kind === "tool_call" || event.kind === "tool_result") {
    const recordedTitle = event.title.replace(/^Result\s*[·:]\s*/i, "").trim();
    return activityToolLabel(event.toolName, event.toolInput, recordedTitle);
  }
  if (
    event.kind !== "thinking" ||
    (event.metadata?.degraded === true && event.title === "Degraded retrieval mode")
  ) {
    return event.title;
  }
  if (event.metadata?.phase === "synthesis" || /synthesi[sz]/i.test(event.title)) {
    return "Preparing cited answer";
  }
  if (/thinking|planning|step/i.test(event.title)) return "Selecting retrieval action";
  return event.title || "Query activity";
}

function publicEventDetail(event: QueryAgentEvent): string | undefined {
  if (event.kind === "turn_start") {
    return event.detail || "Query tools are limited to this request's authorized document scope.";
  }
  if (event.kind !== "thinking") return event.detail;
  if (event.metadata?.degraded === true && event.title === "Degraded retrieval mode") {
    return event.detail;
  }
  if (event.metadata?.phase === "synthesis" || /synthesi[sz]/i.test(event.title)) {
    return "Composing the answer from retrieved evidence and citations.";
  }
  return event.status === "running"
    ? "The model is selecting the next retrieval action from the request and evidence found so far."
    : "Retrieval action selected.";
}

function TimelineRow({
  event,
  nested = false,
  forceExpanded,
  onManualToggle,
  children,
}: {
  event: QueryAgentEvent;
  nested?: boolean;
  forceExpanded: boolean | null;
  onManualToggle: () => void;
  children?: React.ReactNode;
}) {
  const displayTitle = publicEventTitle(event);
  const displayDetail = publicEventDetail(event);
  const isTool = event.kind === "tool_call" || event.kind === "tool_result";
  const toolRequestSummary = isTool
    ? requestSummary(event.toolInput, event.toolName, event.status === "completed")
    : undefined;
  const hasDetail = Boolean(
    displayDetail || event.toolInput || event.toolOutput || children || isTool,
  );
  const [localOpen, setLocalOpen] = useState(event.status === "running" && hasDetail);
  const open = forceExpanded ?? localOpen;
  const isThinking = event.kind === "thinking";

  return (
    <li className="min-w-0 py-0.5">
      <button
        type="button"
        aria-expanded={hasDetail ? open : undefined}
        onClick={() => {
          if (hasDetail) {
            const nextOpen = !open;
            if (forceExpanded !== null) onManualToggle();
            setLocalOpen(nextOpen);
          }
        }}
        className={`group focus-visible:ring-primary/40 flex w-full min-w-0 items-start gap-2 rounded-md py-0.5 text-left transition-colors focus-visible:ring-2 focus-visible:outline-none ${
          nested ? "text-[11px]" : "text-[12px]"
        } ${event.kind === "error" ? "text-red-400" : "text-foreground/75 hover:text-foreground"}`}
      >
        <TimelineIconSlot className="mt-px">
          <EventIcon event={event} />
        </TimelineIconSlot>
        {hasDetail ? (
          open ? (
            <ChevronDown aria-hidden="true" className="mt-0.5 size-3 shrink-0 opacity-60" />
          ) : (
            <ChevronRight aria-hidden="true" className="mt-0.5 size-3 shrink-0 opacity-60" />
          )
        ) : (
          <span className="mt-0.5 size-3 shrink-0" />
        )}
        <span className="min-w-0 flex-1">
          <span className="block min-w-0">
            <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
              <span
                className={`min-w-0 ${
                  isThinking ? "font-semibold tracking-[0.06em] uppercase" : "font-medium"
                } ${event.status === "running" ? "animate-pulse" : ""}`}
              >
                {displayTitle}
              </span>
              <span className="text-foreground/35 ml-auto shrink-0 text-[10px]">
                {stateLabel(event)}
              </span>
            </span>
            {toolRequestSummary ? (
              <span className="text-foreground/50 mt-0.5 block truncate text-[10px] font-normal normal-case">
                {toolRequestSummary}
              </span>
            ) : null}
          </span>
        </span>
      </button>

      <AnimatedDisclosure open={open} className="ml-6">
        <div className="mt-1.5 min-w-0 border-l border-black/10 pl-3 dark:border-white/10">
          {displayDetail && !isTool ? (
            <p
              className={`text-foreground/75 py-1 leading-relaxed break-words whitespace-pre-wrap ${
                isThinking ? "text-[12px]" : "text-[11px]"
              }`}
            >
              {displayDetail}
            </p>
          ) : null}
          {isTool ? (
            <ToolPayloadDetails
              toolName={event.toolName}
              toolLabel={displayTitle}
              request={event.toolInput}
              result={event.toolOutput}
              resultDetail={displayDetail}
              status={event.status}
              forceExpanded={forceExpanded}
              onManualToggle={onManualToggle}
            />
          ) : null}
          {children}
        </div>
      </AnimatedDisclosure>
    </li>
  );
}

export default function QueryAgentTimeline({
  events,
  isStreaming = false,
  startedAt,
  metrics,
}: QueryAgentTimelineProps) {
  const [panelOpen, setPanelOpen] = useState(isStreaming);
  const [expandAllState, setExpandAllState] = useState<boolean | null>(null);
  const [clock, setClock] = useState(() => Date.now());

  useEffect(() => {
    if (!isStreaming) return undefined;
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [isStreaming]);

  const { roots, childrenByParent, toolCount, agentCount, failed } = useMemo(() => {
    const seenToolResults = new Set(
      events
        .filter((event) => event.kind === "tool_call" && event.toolCallId)
        .map((event) => event.toolCallId),
    );
    const visible = events.filter(
      (event) =>
        !(
          event.kind === "tool_result" &&
          event.toolCallId &&
          seenToolResults.has(event.toolCallId)
        ) &&
        !(
          event.kind === "thinking" &&
          event.metadata?.degraded !== true &&
          event.metadata?.phase !== "synthesis"
        ),
    );
    const rootEvents: QueryAgentEvent[] = [];
    const childMap = new Map<string, QueryAgentEvent[]>();
    for (const event of visible) {
      if (event.parentToolCallId) {
        const list = childMap.get(event.parentToolCallId) ?? [];
        list.push(event);
        childMap.set(event.parentToolCallId, list);
      } else {
        rootEvents.push(event);
      }
    }
    return {
      roots: rootEvents,
      childrenByParent: childMap,
      toolCount: visible.filter((event) => event.kind === "tool_call").length,
      agentCount: visible.filter((event) => event.kind === "agent_start").length,
      failed: visible.some((event) => event.status === "error" || event.kind === "error"),
    };
  }, [events]);

  const eventTimes = events
    .flatMap((event) => [parseTime(event.startedAt), parseTime(event.completedAt)])
    .filter((value): value is number => value !== null);
  const start = parseTime(startedAt) ?? eventTimes[0] ?? clock;
  const lastCompleted = eventTimes[eventTimes.length - 1] ?? start;
  const durationMs =
    metrics?.durationMs !== undefined
      ? metrics.durationMs
      : Math.max(0, (isStreaming ? clock : lastCompleted) - start);
  const duration = formatElapsed(durationMs);

  if (!events.length && !isStreaming) return null;

  const degraded =
    metrics?.agenticMode === "degraded_retrieval" ||
    events.some((event) => event.metadata?.degraded === true);
  const plannerRunning = events.some(
    (event) =>
      event.kind === "thinking" &&
      event.status === "running" &&
      event.metadata?.phase !== "synthesis" &&
      event.metadata?.degraded !== true,
  );

  return (
    <section className="pb-2" aria-label="Query investigation timeline">
      <div className="flex min-w-0 flex-wrap items-center gap-2 pb-1.5">
        <button
          type="button"
          aria-expanded={panelOpen}
          onClick={() => setPanelOpen((current) => !current)}
          className="text-foreground/65 hover:text-foreground focus-visible:ring-primary/40 flex min-w-0 items-center gap-2 py-0.5 text-left text-[11px] font-bold tracking-wider uppercase transition-colors focus-visible:ring-2 focus-visible:outline-none"
        >
          <BrainCircuit aria-hidden="true" className="text-primary/75 size-3.5 shrink-0" />
          <span className="truncate">
            {isStreaming ? "Query investigation…" : "Query investigation"}
          </span>
        </button>
        {panelOpen && roots.length > 0 ? (
          <button
            type="button"
            onClick={() => setExpandAllState((prev) => (prev === true ? false : true))}
            className="text-foreground/70 hover:text-foreground shrink-0 rounded-md border border-black/12 bg-black/[0.03] px-2 py-0.5 text-[11px] font-medium transition dark:border-white/12 dark:bg-white/[0.04]"
          >
            {expandAllState === true ? "Collapse all" : "Expand all"}
          </button>
        ) : null}
        <button
          type="button"
          onClick={() => setPanelOpen((current) => !current)}
          className="text-foreground/45 hover:text-foreground/80 ml-auto flex shrink-0 items-center gap-1.5 text-[11px] font-medium transition"
        >
          <span>
            {failed
              ? `Failed after ${duration}`
              : `${isStreaming ? "Working" : "Worked"} for ${duration}`}
          </span>
          <ChevronDown
            aria-hidden="true"
            className={`size-3.5 shrink-0 transition-transform ${panelOpen ? "rotate-180" : ""}`}
          />
        </button>
      </div>

      {toolCount > 0 || agentCount > 0 ? (
        <p className="text-foreground/40 pt-1 font-mono text-[10px]">
          {toolCount > 0 ? `${toolCount} tool calls` : ""}
          {toolCount > 0 && agentCount > 0 ? " · " : ""}
          {agentCount > 0 ? `${agentCount} research ${agentCount === 1 ? "agent" : "agents"}` : ""}
        </p>
      ) : null}

      {plannerRunning ? (
        <div
          className="border-primary/15 bg-primary/[0.045] text-foreground/70 mt-2 inline-flex items-center gap-2 rounded-full border px-2.5 py-1.5 text-[11px]"
          role="status"
          aria-live="polite"
        >
          <TimelineIconSlot>
            <LoaderCircle aria-hidden="true" className="text-primary size-3.5 animate-spin" />
          </TimelineIconSlot>
          <span>Model selecting the next retrieval action</span>
        </div>
      ) : null}

      {degraded ? (
        <div className="mt-2 rounded-lg border border-amber-500/30 bg-amber-500/[0.08] px-2.5 py-2 text-[11px] leading-relaxed text-amber-700 dark:text-amber-300">
          <span className="font-semibold">Degraded retrieval mode.</span> The selected provider did
          not accept native tool calls, so Query could not run its planner loop. This answer came
          from a single unplanned retrieval pass and the timeline may be incomplete.
        </div>
      ) : null}

      {isStreaming && !panelOpen ? (
        <p className="text-foreground/50 mt-1 flex items-center gap-1.5 truncate text-xs">
          <TimelineIconSlot>
            <LoaderCircle aria-hidden="true" className="text-primary size-3.5 animate-spin" />
          </TimelineIconSlot>
          {[...events].reverse().find((event) => event.status === "running")?.title ??
            "Preparing the next step"}
        </p>
      ) : null}

      <AnimatedDisclosure open={panelOpen}>
        <ol className="mt-2 space-y-1.5" aria-label="Query investigation steps">
          {roots.map((event) => {
            const children = event.toolCallId ? (childrenByParent.get(event.toolCallId) ?? []) : [];
            return (
              <TimelineRow
                key={event.id}
                event={event}
                forceExpanded={expandAllState}
                onManualToggle={() => setExpandAllState(null)}
              >
                {children.length > 0 ? (
                  <div className="border-primary/20 bg-primary/[0.03] my-1 ml-2 min-w-0 rounded-lg border-l-2 py-1 pl-3">
                    <div className="text-foreground/45 flex items-center gap-1.5 pb-1 text-[10px] font-semibold tracking-[0.12em] uppercase">
                      <Bot aria-hidden="true" className="text-primary/70 size-3" />
                      Research subagent
                    </div>
                    <ol className="space-y-1">
                      {children.map((child) => (
                        <TimelineRow
                          key={child.id}
                          event={child}
                          nested
                          forceExpanded={expandAllState}
                          onManualToggle={() => setExpandAllState(null)}
                        />
                      ))}
                    </ol>
                  </div>
                ) : null}
              </TimelineRow>
            );
          })}
        </ol>
      </AnimatedDisclosure>
    </section>
  );
}
