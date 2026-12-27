"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { memo, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { BrainCircuit } from "lucide-react";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  Copy,
  Eye,
  FileText,
  FlaskConical,
  ListChecks,
  Maximize2,
  MessageCircleQuestion,
  Minimize2,
  ShieldCheck,
  Terminal,
  Wrench,
  XCircle,
} from "lucide-react";
import { renderHighlightedLineTokens } from "../../../query/_components/blocks/CodeBlock";
import DeepSpaceMarkdownRenderer from "../visuals/DeepSpaceMarkdownRenderer";
import {
  parseTimestampMs,
  type AgentStep,
  type SubagentActivityTimeline,
  type TimelineStep,
} from "../../_lib/streaming/deepspace-stream";

import { truncateDetail, formatElapsed, timelineDurationMs } from "./thinking-formatters";
import {
  BotIcon,
  TimelineEntry,
  TimelineIcon,
  formatTimelineStepDisplay,
  timelineStatus,
} from "./TimelineEntry";
import type { TimelineExpandSignal } from "./ActivityBlocks";

export function subagentDurationMs(subagent: SubagentActivityTimeline, now: number): number | null {
  const startedTs = parseTimestampMs(subagent.startedAt);
  if (!Number.isFinite(startedTs)) return null;
  if (subagent.status === "running") {
    return Math.max(0, now - startedTs);
  }
  const completedTs = subagent.completedAt ? parseTimestampMs(subagent.completedAt) : Number.NaN;
  if (Number.isFinite(completedTs)) {
    return Math.max(0, completedTs - startedTs);
  }
  return null;
}

export function subagentMetricsLine(subagent: SubagentActivityTimeline): string {
  const parts: string[] = [];
  if (subagent.mode) parts.push(subagent.mode);
  const rounds = subagent.rounds || 0;
  if (rounds > 0) parts.push(`${rounds} ${rounds === 1 ? "round" : "rounds"}`);
  const thoughts = subagent.steps.filter((s) => s.type === "thinking").length;
  if (thoughts > 0) parts.push(`${thoughts} ${thoughts === 1 ? "thought" : "thoughts"}`);
  const hasToolSteps = subagent.steps.some((s) => s.type === "tool_call");
  const tools = hasToolSteps
    ? subagent.steps.filter((s) => s.type === "tool_call").length
    : subagent.toolCount;
  parts.push(`${tools} ${tools === 1 ? "tool" : "tools"}`);
  if (subagent.status !== "running") parts.push(subagent.status);
  return parts.join(" · ");
}

export function subagentLatestHeadline(subagent: SubagentActivityTimeline): {
  label: string;
  isLive: boolean;
} {
  const runningStep = [...subagent.steps].reverse().find((s) => s.status === "running");
  const latestStep = runningStep ?? subagent.steps[subagent.steps.length - 1];
  if (latestStep) {
    const display = formatTimelineStepDisplay(latestStep);
    const label = display.target ? `${display.title} · ${display.target}` : display.title;
    return { label, isLive: latestStep.status === "running" };
  }
  if (subagent.status === "running") {
    return { label: "Starting autonomous worker…", isLive: true };
  }
  if (subagent.summary) {
    return { label: "Subagent outcome ready", isLive: false };
  }
  return {
    label: subagent.status === "failed" ? "Subagent stopped with an error" : "Completed",
    isLive: false,
  };
}

export function SubagentRailIcon({ status }: { status: SubagentActivityTimeline["status"] }) {
  if (status === "running") {
    return <AverQelLoader size={13} className="animate-spin text-cyan-300" />;
  }
  if (status === "failed") return <XCircle size={13} className="text-red-300" />;
  if (status === "cancelled") return <CircleAlert size={13} className="text-amber-400" />;
  return <CheckCircle2 size={13} className="text-emerald-400" />;
}

export const SubagentTimelineNode = memo(function SubagentTimelineNode({
  subagent,
  index,
  isLast,
  clock,
  expandSignal,
}: {
  subagent: SubagentActivityTimeline;
  index: number;
  isLast: boolean;
  clock: number;
  expandSignal?: TimelineExpandSignal;
}) {
  const [open, setOpen] = useState(
    () => subagent.status === "running" || subagent.status === "failed",
  );
  const previousStatus = useRef(subagent.status);
  const lastSignalSeq = useRef(0);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const detailsRef = useRef<HTMLDivElement>(null);
  const detailsId = `deepspace-subagent-tree-${subagent.id.replace(/[^a-zA-Z0-9_-]/g, "-")}-${index}`;

  useEffect(() => {
    if (!expandSignal || expandSignal.seq === 0 || expandSignal.seq === lastSignalSeq.current) {
      return;
    }
    lastSignalSeq.current = expandSignal.seq;
    setOpen(expandSignal.expanded);
  }, [expandSignal]);

  useEffect(() => {
    const wasRunning = previousStatus.current === "running";
    if (subagent.status === "running") {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setOpen(true);
    } else if (wasRunning && subagent.status === "completed") {
      if (detailsRef.current?.contains(document.activeElement)) {
        triggerRef.current?.focus();
      }
      setOpen(false);
    }
    previousStatus.current = subagent.status;
  }, [subagent.status]);

  const durationMs = subagentDurationMs(subagent, clock);
  const durationLabel = durationMs !== null ? formatElapsed(durationMs) : null;
  const metricsText = subagentMetricsLine(subagent);
  const latest = subagentLatestHeadline(subagent);

  return (
    <li
      className="motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-1 relative pl-7 motion-safe:duration-300 motion-safe:ease-out"
      data-testid={`subagent-node-${subagent.id}`}
    >
      {!isLast ? (
        <span className="deepspace-timeline-connector absolute top-0 bottom-[-0.75rem] left-[0.4rem] w-px bg-white/8" />
      ) : null}
      <div className="rounded-lg border border-white/8 bg-white/[0.03] px-3 py-2.5">
        <button
          ref={triggerRef}
          type="button"
          aria-expanded={open}
          aria-controls={detailsId}
          data-testid={`subagent-trigger-${subagent.id}`}
          onClick={() => setOpen((value) => !value)}
          className="text-foreground/75 hover:text-foreground/95 relative flex w-full cursor-pointer items-center gap-2 rounded-sm text-left text-[10px] font-semibold tracking-[0.12em] uppercase transition-colors duration-200 focus-visible:ring-2 focus-visible:ring-cyan-300/40 focus-visible:outline-none"
        >
          <span className="deepspace-timeline-icon pointer-events-none absolute top-1/2 -left-10 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded-full border border-white/10 bg-[#101713]">
            <SubagentRailIcon status={subagent.status} />
          </span>
          <ChevronDown
            size={12}
            className={`shrink-0 transition-transform duration-300 ease-out motion-reduce:transition-none ${open ? "rotate-0" : "-rotate-90"}`}
          />
          <span className="text-foreground/30 tabular-nums">
            {String(index + 1).padStart(2, "0")}
          </span>
          <span
            className={
              subagent.status === "running"
                ? "shrink-0 text-cyan-300/90"
                : subagent.status === "failed"
                  ? "shrink-0 text-red-300/90"
                  : subagent.status === "cancelled"
                    ? "shrink-0 text-amber-300/90"
                    : "shrink-0 text-emerald-300/90"
            }
          >
            Subagent
          </span>
          <span className="text-foreground/90 min-w-0 truncate font-mono tracking-normal normal-case">
            {subagent.label}
          </span>
          <span className="text-foreground/45 ml-auto shrink-0 font-mono text-[9px] tracking-normal normal-case">
            {durationLabel ? `${durationLabel} · ` : ""}
            {subagent.status}
          </span>
        </button>

        {!open ? (
          <div className="mt-1.5 space-y-1 pl-5">
            {subagent.mission ? (
              <div className="text-foreground/55 line-clamp-2 text-[11px] leading-relaxed">
                {subagent.mission}
              </div>
            ) : null}
            <div className="flex items-center gap-2 text-[10px]">
              <span
                className={
                  latest.isLive ? "truncate text-cyan-300/85" : "text-foreground/45 truncate"
                }
              >
                {latest.isLive ? "Live: ↳ " : "Last: ↳ "}
                {latest.label}
              </span>
              <span className="text-foreground/35 ml-auto shrink-0 font-mono text-[9px]">
                {metricsText}
              </span>
            </div>
          </div>
        ) : (
          <div className="text-foreground/40 mt-1 pl-5 font-mono text-[9px]">{metricsText}</div>
        )}

        <div
          id={detailsId}
          ref={detailsRef}
          aria-hidden={!open}
          className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none ${open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"}`}
        >
          <div className="min-h-0 overflow-hidden">
            <div
              data-testid={`subagent-tab-panel-${subagent.id}`}
              className="mt-2.5 ml-2 space-y-3 border-l border-white/10 pl-4"
            >
              {subagent.mission ? (
                <div className="border-b border-white/8 pb-2">
                  <div className="text-foreground/45 mb-1 text-[9px] font-semibold tracking-[0.12em] uppercase">
                    Task
                  </div>
                  <div className="text-foreground/70 text-xs leading-relaxed">
                    {subagent.mission}
                  </div>
                </div>
              ) : null}
              {subagent.steps.length ? (
                <ol className="space-y-3 pl-2" aria-label={`Subagent ${subagent.label} timeline`}>
                  {subagent.steps.map((childStep, childIdx) => (
                    <TimelineEntry
                      key={`subagent-${subagent.id}-${childStep.id}-${childIdx}`}
                      step={childStep}
                      index={childIdx}
                      isLast={childIdx === subagent.steps.length - 1}
                      expandSignal={expandSignal}
                    />
                  ))}
                </ol>
              ) : subagent.status === "running" ? (
                <div className="text-foreground/45 text-[11px]">
                  Subagent is starting autonomous execution…
                </div>
              ) : (
                <div className="text-foreground/45 text-[11px]">
                  Subagent finished without issuing child tool calls.
                </div>
              )}
              {subagent.summary && subagent.status !== "running" ? (
                <div className="border-t border-white/8 pt-2.5">
                  <div className="text-foreground/45 mb-1 text-[9px] font-semibold tracking-[0.12em] uppercase">
                    Subagent outcome
                  </div>
                  <div
                    className="text-foreground/80 text-xs leading-relaxed"
                    data-testid={`subagent-outcome-${subagent.id}`}
                  >
                    <DeepSpaceMarkdownRenderer content={subagent.summary} compact />
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </li>
  );
});

export type UnifiedTimelineNode =
  | { kind: "step"; step: TimelineStep }
  | { kind: "subagent"; subagent: SubagentActivityTimeline; sourceStep?: TimelineStep };

export function extractAgentIdFromOutput(toolOutput?: string): string | null {
  if (!toolOutput) return null;
  try {
    const parsed = JSON.parse(toolOutput) as Record<string, unknown>;
    if (typeof parsed.agent_id === "string" && parsed.agent_id.trim()) {
      return parsed.agent_id.trim();
    }
    const member = parsed.member as Record<string, unknown> | undefined;
    if (member && typeof member.child_id === "string" && member.child_id.trim()) {
      return member.child_id.trim();
    }
  } catch {
    const match = toolOutput.match(/"agent_id"\s*:\s*"([^"]+)"/);
    if (match?.[1]) return match[1].trim();
  }
  return null;
}

export function buildUnifiedTimelineNodes(
  orderedTimeline: TimelineStep[],
  subagents: SubagentActivityTimeline[],
): UnifiedTimelineNode[] {
  if (!subagents.length) {
    return orderedTimeline.map((step) => ({ kind: "step", step }));
  }

  const byId = new Map(subagents.map((s) => [s.id, s]));
  const byParentToolId = new Map<string, SubagentActivityTimeline>();
  for (const sub of subagents) {
    if (sub.parentToolId) byParentToolId.set(sub.parentToolId, sub);
  }
  const usedSubagentIds = new Set<string>();
  const nodes: UnifiedTimelineNode[] = [];

  for (const step of orderedTimeline) {
    const toolName = (step.toolName ?? "").toLowerCase();
    const isDelegation =
      step.type === "tool_call" &&
      (toolName === "subagent" ||
        toolName === "subagent_fork" ||
        toolName === "spawn_teammate" ||
        toolName === "task");
    if (isDelegation) {
      let matched = step.toolId ? byParentToolId.get(step.toolId) : undefined;
      if (!matched) {
        const agentId = extractAgentIdFromOutput(step.toolOutput);
        if (agentId) matched = byId.get(agentId);
      }
      if (!matched) {
        const stepLabel = String(step.toolInput?.description ?? step.toolInput?.name ?? "").trim();
        if (stepLabel) {
          matched = subagents.find(
            (s) => !usedSubagentIds.has(s.id) && s.label.trim() === stepLabel,
          );
        }
      }
      if (matched && !usedSubagentIds.has(matched.id)) {
        usedSubagentIds.add(matched.id);
        nodes.push({ kind: "subagent", subagent: matched, sourceStep: step });
        continue;
      }
    }
    nodes.push({ kind: "step", step });
  }

  const unmatched = subagents.filter((s) => !usedSubagentIds.has(s.id));
  if (unmatched.length) {
    const firstWaitIdx = nodes.findIndex(
      (n) => n.kind === "step" && n.step.toolName === "subagent_wait",
    );
    const orphanNodes: UnifiedTimelineNode[] = unmatched.map((subagent) => ({
      kind: "subagent",
      subagent,
    }));
    if (firstWaitIdx >= 0) {
      nodes.splice(firstWaitIdx, 0, ...orphanNodes);
    } else {
      nodes.push(...orphanNodes);
    }
  }
  return nodes;
}
