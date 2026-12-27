"use client";

import {
  BookOpen,
  Bot,
  BrainCircuit,
  Check,
  ChevronDown,
  ChevronRight,
  CircleX,
  FileSearch,
  FileText,
  LoaderCircle,
  Search,
  SlidersHorizontal,
  Sparkles,
  Table2,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import type { QueryStatusEntry } from "../../_lib/stream-protocol";
import {
  activityToolLabel,
  AnimatedDisclosure,
  requestSummary,
  ToolPayloadDetails,
} from "./QueryActivityDetails";

interface StatusHistoryPanelProps {
  entries: QueryStatusEntry[];
  isStreaming?: boolean;
  startedAt?: string;
}

function parseTime(value?: string): number | null {
  if (!value) return null;
  const trimmed = value.trim();
  // Backend timestamps can arrive as naive UTC ISO strings without a trailing Z.
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed);
  const normalized = !hasZone && /^\d{4}-\d{2}-\d{2}T/.test(trimmed) ? `${trimmed}Z` : trimmed;
  const parsed = Date.parse(normalized);
  return Number.isNaN(parsed) ? null : parsed;
}

function formatElapsed(milliseconds: number): string {
  const seconds = Math.max(0, milliseconds) / 1000;
  return seconds < 60
    ? `${seconds.toFixed(1)}s`
    : `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;
}

function mergeTimelineEntries(entries: QueryStatusEntry[]): QueryStatusEntry[] {
  const merged: QueryStatusEntry[] = [];
  for (const entry of entries) {
    const previous = merged[merged.length - 1];
    if (previous && (previous.code ?? previous.label) === (entry.code ?? entry.label)) {
      merged[merged.length - 1] = { ...previous, ...entry };
    } else {
      merged.push(entry);
    }
  }
  return merged;
}

function requestChip(entry: QueryStatusEntry): string {
  return requestSummary(entry.toolRequest, entry.toolName, entry.state === "completed");
}

function ActivityIcon({ entry }: { entry: QueryStatusEntry }) {
  if (entry.state === "running") {
    return (
      <LoaderCircle aria-hidden="true" className="text-primary size-3.5 shrink-0 animate-spin" />
    );
  }
  if (entry.state === "error") {
    return <CircleX aria-hidden="true" className="size-3.5 shrink-0 text-red-400" />;
  }
  if (entry.activityKind === "commentary") {
    return <BrainCircuit aria-hidden="true" className="text-primary/75 size-3.5 shrink-0" />;
  }
  if (entry.activityKind === "agent") {
    return <Bot aria-hidden="true" className="text-primary/75 size-3.5 shrink-0" />;
  }
  if (entry.activityKind === "tool") {
    if (entry.toolName === "read_retrieved_chunks" || entry.toolName === "read_document_pages") {
      return <BookOpen aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
    }
    if (entry.toolName === "list_scope_documents") {
      return <FileText aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
    }
    if (entry.toolName === "rerank_candidates") {
      return <Sparkles aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
    }
    if (entry.toolName === "inspect_dataset_schema" || entry.toolName === "analyze_dataset") {
      return <Table2 aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
    }
    if (entry.toolName === "search_bm25_keyword") {
      return <FileSearch aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
    }
    if (entry.toolName === "set_retrieval_depth") {
      return <SlidersHorizontal aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
    }
    return <Search aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
  }
  if (entry.label.toLowerCase().includes("planning")) {
    return <BrainCircuit aria-hidden="true" className="text-primary/70 size-3.5 shrink-0" />;
  }
  return <Check aria-hidden="true" className="size-3.5 shrink-0 text-emerald-400" />;
}

const PLUMBING_STATUS_CODES = new Set([
  "context",
  "dataset_query",
  "grounding",
  "trace",
  "synthesis",
  "followups",
  "complete",
]);

function filterDisplayTimeline(entries: QueryStatusEntry[]): QueryStatusEntry[] {
  return entries.filter((entry) => {
    const label = entry.label.trim().toLowerCase();
    if (
      entry.activityKind === "commentary" &&
      /\b(internal thinking|reasoning|thought process)\b/.test(label)
    ) {
      return false;
    }
    if (
      entry.activityKind === "tool" ||
      entry.activityKind === "commentary" ||
      entry.activityKind === "agent"
    ) {
      return true;
    }
    const code = entry.code ?? "";
    const activeSynthesis = code === "synthesis" && entry.state === "running";
    if (label === "grounding" || label === "thinking" || label.includes("thought process")) {
      return false;
    }
    if (entry.detail === "Starting query pipeline") {
      return false;
    }
    if (PLUMBING_STATUS_CODES.has(code) && !activeSynthesis) {
      return false;
    }
    if (code.startsWith("query_rag_planner_")) {
      return false;
    }
    return true;
  });
}

function formatStepIndex(index: number): string {
  return String(index + 1).padStart(2, "0");
}

function CommentaryActivity({
  entry,
  index,
  forceExpanded,
  onManualToggle,
}: {
  entry: QueryStatusEntry;
  index: number;
  forceExpanded: boolean | null;
  onManualToggle: () => void;
}) {
  const [localOpen, setLocalOpen] = useState(true);
  const open = forceExpanded ?? localOpen;
  return (
    <div className="min-w-0 py-1">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => {
          const nextOpen = !open;
          if (forceExpanded !== null) onManualToggle();
          setLocalOpen(nextOpen);
        }}
        className="text-foreground/60 hover:text-foreground/90 flex w-full min-w-0 items-center gap-2 py-0.5 text-left text-[11px] font-semibold tracking-[0.08em] uppercase transition-colors"
      >
        <BrainCircuit aria-hidden="true" className="text-primary/75 size-3.5 shrink-0" />
        {open ? (
          <ChevronDown aria-hidden="true" className="size-3 shrink-0 opacity-60" />
        ) : (
          <ChevronRight aria-hidden="true" className="size-3 shrink-0 opacity-60" />
        )}
        <span className="text-foreground/45 font-mono text-[10px]">{formatStepIndex(index)}</span>
        <span className="truncate">{entry.label || "Query plan"}</span>
        <span className="text-foreground/40 ml-auto shrink-0 text-[10px] font-normal tracking-normal normal-case">
          {entry.state === "running" ? "running" : "completed"}
        </span>
      </button>
      <AnimatedDisclosure open={open} className="pl-6">
        {entry.detail ? (
          <p className="text-foreground/75 mt-1.5 text-[12px] leading-relaxed">{entry.detail}</p>
        ) : null}
      </AnimatedDisclosure>
    </div>
  );
}

function ToolActivity({
  entry,
  index,
  forceExpanded,
  onManualToggle,
}: {
  entry: QueryStatusEntry;
  index: number;
  forceExpanded: boolean | null;
  onManualToggle: () => void;
}) {
  const [localOpen, setLocalOpen] = useState(entry.state === "error");
  const open = forceExpanded ?? localOpen;

  return (
    <div className="min-w-0 py-1">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => {
          const nextOpen = !open;
          if (forceExpanded !== null) onManualToggle();
          setLocalOpen(nextOpen);
        }}
        className="group text-foreground/70 hover:text-foreground focus-visible:ring-primary/40 flex w-full min-w-0 items-center gap-2 rounded-md py-0.5 text-left text-[11px] tracking-[0.06em] uppercase transition-colors focus-visible:ring-2 focus-visible:outline-none"
      >
        <ActivityIcon entry={entry} />
        {open ? (
          <ChevronDown aria-hidden="true" className="size-3 shrink-0 opacity-60" />
        ) : (
          <ChevronRight aria-hidden="true" className="size-3 shrink-0 opacity-60" />
        )}
        <span className="text-foreground/45 font-mono text-[10px]">{formatStepIndex(index)}</span>
        <span className={`font-semibold ${entry.state === "running" ? "animate-pulse" : ""}`}>
          {activityToolLabel(entry.toolName, entry.toolRequest, entry.label, true)}
        </span>
        <span className="bg-foreground/[0.06] text-foreground/75 min-w-0 truncate rounded-md px-1.5 py-0.5 font-mono text-[11px] tracking-normal normal-case">
          {requestChip(entry)}
        </span>
        <span className="text-foreground/40 ml-auto shrink-0 text-[10px] font-normal tracking-normal normal-case">
          {entry.state === "running"
            ? "running"
            : entry.state === "error"
              ? "failed"
              : entry.toolName?.includes("search")
                ? "searched"
                : entry.toolName?.includes("rerank")
                  ? "reranked"
                  : entry.toolName?.includes("read")
                    ? "read"
                    : "completed"}
        </span>
      </button>
      <AnimatedDisclosure open={open} className="ml-6">
        <div className="mt-2 min-w-0 border-l border-black/10 pl-3 dark:border-white/10">
          <ToolPayloadDetails
            toolName={entry.toolName}
            toolLabel={entry.label}
            request={entry.toolRequest}
            result={entry.toolResult}
            resultDetail={entry.toolResult || entry.detail}
            status={entry.state}
            forceExpanded={forceExpanded}
            onManualToggle={onManualToggle}
          />
        </div>
      </AnimatedDisclosure>
    </div>
  );
}

function PhaseActivity({
  entry,
  index,
  forceExpanded,
  onManualToggle,
}: {
  entry: QueryStatusEntry;
  index: number;
  forceExpanded: boolean | null;
  onManualToggle: () => void;
}) {
  const hasDetail = Boolean(entry.detail);
  const [localOpen, setLocalOpen] = useState(entry.state === "running" && hasDetail);
  const open = forceExpanded ?? localOpen;

  return (
    <div className="min-w-0 py-1">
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
        className="text-foreground/65 hover:text-foreground focus-visible:ring-primary/40 flex w-full min-w-0 items-start gap-2 rounded-md py-0.5 text-left text-[12px] transition-colors focus-visible:ring-2 focus-visible:outline-none"
      >
        <ActivityIcon entry={entry} />
        {hasDetail ? (
          open ? (
            <ChevronDown aria-hidden="true" className="mt-0.5 size-3 shrink-0 opacity-60" />
          ) : (
            <ChevronRight aria-hidden="true" className="mt-0.5 size-3 shrink-0 opacity-60" />
          )
        ) : (
          <span className="size-3 shrink-0" />
        )}
        <span className="text-foreground/45 font-mono text-[10px]">{formatStepIndex(index)}</span>
        <span className="min-w-0 flex-1">
          <span className={entry.state === "running" ? "animate-pulse" : ""}>{entry.label}</span>
        </span>
        <span className="text-foreground/40 ml-auto shrink-0 text-[10px] font-normal">
          {entry.state === "running" ? "running" : entry.state === "error" ? "failed" : "completed"}
        </span>
      </button>
      <AnimatedDisclosure open={open} className="ml-6">
        {entry.detail ? (
          <div className="text-foreground/75 mt-1 border-l border-black/10 pl-3 text-[11px] leading-relaxed dark:border-white/10">
            {entry.detail}
          </div>
        ) : null}
      </AnimatedDisclosure>
    </div>
  );
}

export default function StatusHistoryPanel({
  entries,
  isStreaming = false,
  startedAt,
}: StatusHistoryPanelProps) {
  const merged = useMemo(() => mergeTimelineEntries(entries), [entries]);
  const timeline = useMemo(() => filterDisplayTimeline(merged), [merged]);
  const [panelOpen, setPanelOpen] = useState(isStreaming);
  const [expandAllState, setExpandAllState] = useState<boolean | null>(null);
  const [clock, setClock] = useState(() => Date.now());

  useEffect(() => {
    if (!isStreaming) return undefined;
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [isStreaming]);

  const eventTimes = merged
    .map((entry) => parseTime(entry.timestamp))
    .filter((value): value is number => value !== null);
  const start = parseTime(startedAt) ?? eventTimes[0] ?? clock;
  const end = eventTimes[eventTimes.length - 1] ?? start;
  const duration = formatElapsed(Math.max(0, (isStreaming ? clock : end) - start));
  const toolCount = timeline.filter((entry) => entry.activityKind === "tool").length;
  const agentCount = timeline.filter((entry) => entry.activityKind === "agent").length;
  const planCount = timeline.filter((entry) => entry.activityKind === "commentary").length;
  const latest = timeline[timeline.length - 1];
  const activeStep = [...timeline].reverse().find((entry) => entry.state === "running");
  const failed = timeline.some((entry) => entry.state === "error");

  if (!timeline.length && !isStreaming) return null;

  return (
    <section className="pb-2" aria-label="Query activity">
      <div className="flex min-w-0 items-center gap-2 pb-1.5">
        <button
          type="button"
          aria-expanded={panelOpen}
          onClick={() => setPanelOpen((current) => !current)}
          className="text-foreground/65 hover:text-foreground focus-visible:ring-primary/40 flex min-w-0 flex-1 items-center gap-2 py-0.5 text-left text-[11px] font-bold tracking-wider uppercase transition-colors focus-visible:ring-2 focus-visible:outline-none"
        >
          <BrainCircuit aria-hidden="true" className="text-primary/75 size-3.5 shrink-0" />
          <span className="truncate">{isStreaming ? "Query activity…" : "Query activity"}</span>
        </button>
        {panelOpen && timeline.length > 0 ? (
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
          className="text-foreground/45 hover:text-foreground/80 flex shrink-0 items-center gap-1.5 text-[11px] font-medium transition"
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

      {planCount > 0 || toolCount > 0 || agentCount > 0 ? (
        <div className="text-foreground/45 pt-1.5 font-mono text-[11px]">
          {planCount > 0 ? `${planCount} ${planCount === 1 ? "plan" : "plans"}` : null}
          {toolCount ? ` · ${toolCount} ${toolCount === 1 ? "tool" : "tools"}` : ""}
          {agentCount ? ` · ${agentCount} ${agentCount === 1 ? "agent" : "agent steps"}` : ""}
        </div>
      ) : null}

      {isStreaming ? (
        <div
          className="border-primary/15 bg-primary/[0.045] text-foreground/70 mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border px-2.5 py-2 text-[11px]"
          role="status"
          aria-live="polite"
        >
          <span className="text-primary inline-flex items-center gap-1.5 font-semibold">
            <Bot aria-hidden="true" className="size-3.5" />
            Query active
          </span>
          <span>{activeStep?.label ?? "Working on the query"}</span>
        </div>
      ) : null}

      {!panelOpen && latest ? (
        <p className="text-foreground/50 mt-1 truncate text-xs">{latest.label}</p>
      ) : null}

      <AnimatedDisclosure open={panelOpen}>
        <ol className="mt-2 space-y-2" aria-label="Query activity steps">
          {timeline.map((entry, index) => (
            <li key={`${entry.code ?? entry.label}-${index}`}>
              {entry.activityKind === "tool" ? (
                <ToolActivity
                  entry={entry}
                  index={index}
                  forceExpanded={expandAllState}
                  onManualToggle={() => setExpandAllState(null)}
                />
              ) : entry.activityKind === "agent" ? (
                <ToolActivity
                  entry={entry}
                  index={index}
                  forceExpanded={expandAllState}
                  onManualToggle={() => setExpandAllState(null)}
                />
              ) : entry.activityKind === "commentary" ? (
                <CommentaryActivity
                  entry={entry}
                  index={index}
                  forceExpanded={expandAllState}
                  onManualToggle={() => setExpandAllState(null)}
                />
              ) : (
                <PhaseActivity
                  entry={entry}
                  index={index}
                  forceExpanded={expandAllState}
                  onManualToggle={() => setExpandAllState(null)}
                />
              )}
            </li>
          ))}
        </ol>
      </AnimatedDisclosure>
    </section>
  );
}
