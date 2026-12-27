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
import { renderHighlightedLineTokens } from "../../query/_components/blocks/CodeBlock";
import DeepSpaceMarkdownRenderer from "./visuals/DeepSpaceMarkdownRenderer";
import {
  parseTimestampMs,
  type AgentStep,
  type SubagentActivityTimeline,
  type TimelineStep,
} from "../_lib/streaming/deepspace-stream";

import {
  formatElapsed,
  timelineDurationMs,
  truncateDetail,
  sanitizeDetail,
  formatDetail,
} from "./thinking-panel/thinking-formatters";
import {
  ActivityStep,
  AnimatedActivityDetails,
  fileBasename,
  type TimelineExpandSignal,
} from "./thinking-panel/ActivityBlocks";
import { BotIcon, TimelineEntry, timelineStatus } from "./thinking-panel/TimelineEntry";
import { SubagentTimelineNode, buildUnifiedTimelineNodes } from "./thinking-panel/SubagentTimeline";

export { formatElapsed, BotIcon, TimelineEntry };

export default function DeepSpaceThinkingPanel({
  content = "",
  isStreaming,
  isQueued = false,
  agentSteps = [],
  timeline = [],
  subagents = [],
  startedAt,
  onOpenFileDiff,
}: {
  content?: string;
  isStreaming: boolean;
  isQueued?: boolean;
  agentSteps?: AgentStep[];
  timeline?: TimelineStep[];
  subagents?: SubagentActivityTimeline[];
  startedAt?: string;
  onOpenFileDiff?: (path: string) => void;
}) {
  const hasRunningSubagent = subagents.some((s) => s.status === "running");
  const [panelOpen, setPanelOpen] = useState(
    () =>
      isStreaming ||
      Boolean(content.trim()) ||
      agentSteps.length > 0 ||
      timeline.length > 0 ||
      hasRunningSubagent,
  );
  const activityPanelId = `deepspace-activity-${useId().replace(/:/g, "")}`;
  const wasStreaming = useRef(isStreaming);
  const [clock, setClock] = useState(() => Date.now());
  const [expandSignal, setExpandSignal] = useState<TimelineExpandSignal>({
    expanded: false,
    seq: 0,
  });

  // Opening a newly active run should remain automatic, but completion must
  // not forcibly collapse the panel or override a user's expand/collapse
  // choice during reconciliation.
  useEffect(() => {
    if (isStreaming || hasRunningSubagent) {
      const timer = window.setTimeout(() => setPanelOpen(true), 0);
      wasStreaming.current = isStreaming;
      return () => window.clearTimeout(timer);
    }
    wasStreaming.current = false;
  }, [hasRunningSubagent, isStreaming]);

  useEffect(() => {
    if ((!isStreaming || isQueued) && !hasRunningSubagent) return;
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [hasRunningSubagent, isQueued, isStreaming]);

  // Providers may emit argument fragments before the function name. The
  // backend labels that transient fragment `pending_tool`; it is not a
  // second execution and must not appear as a failed duplicate row.
  const isHiddenProviderLifecycle = (step: { data?: Record<string, unknown> }) =>
    step.data?.phase === "resolving_provider" || step.data?.phase === "provider_ready";
  const activitySteps = agentSteps.filter(
    (step) =>
      step.type !== "thinking" &&
      step.toolName !== "pending_tool" &&
      !isHiddenProviderLifecycle(step),
  );
  const questionToolIds = new Set(
    timeline
      .filter(
        (step) =>
          step.type === "permission" &&
          step.toolName === "ask_user" &&
          typeof step.data?.question_id === "string",
      )
      .map((step) => step.toolId || step.stepId)
      .filter(Boolean),
  );
  // `ask_user` has one durable tool-result event and one question event. They
  // are the same interaction, not two requests for input. Keep the question
  // as the single visible timeline row; the durable tool record remains in
  // history for diagnostics.
  const orderedTimeline = timeline.filter(
    (step) =>
      step.toolName !== "pending_tool" &&
      !isHiddenProviderLifecycle(step) &&
      !(
        step.toolName === "ask_user" &&
        step.type !== "permission" &&
        questionToolIds.has(step.toolId || step.stepId)
      ),
  );
  const unifiedNodes = buildUnifiedTimelineNodes(orderedTimeline, subagents);
  const syntheticDurationSteps: TimelineStep[] = [
    ...orderedTimeline,
    ...subagents.map((sub) => ({
      id: `dur_${sub.id}`,
      stepId: `dur_${sub.id}`,
      turnIndex: 0,
      phase: "exploring" as const,
      type: "tool_call" as const,
      title: sub.label,
      status: sub.status === "running" ? ("running" as const) : ("completed" as const),
      startedAt: sub.startedAt,
      completedAt: sub.completedAt,
    })),
  ];
  const elapsedMs = timelineDurationMs(
    syntheticDurationSteps,
    clock,
    startedAt,
    isStreaming || hasRunningSubagent,
  );
  const hasNarrativeTimeline = orderedTimeline.some(
    (step) => step.type === "thinking" || step.type === "model_message",
  );
  const activityMetricsLine = (() => {
    let commands = 0;
    let edits = 0;
    let thoughts = 0;
    let reads = 0;
    let tools = 0;
    for (const node of unifiedNodes) {
      if (node.kind === "subagent") continue;
      const step = node.step;
      if (step.type === "thinking") {
        thoughts += 1;
        continue;
      }
      if (step.type === "model_message" || step.type === "permission") {
        continue;
      }
      const name = String(step.toolName ?? "").toLowerCase();
      if (!name || name === "subagent_wait") continue;
      if (
        name === "bash" ||
        name === "powershell" ||
        name.startsWith("terminal_") ||
        name.startsWith("ssh_")
      ) {
        commands += 1;
      } else if (
        name === "write" ||
        name === "edit" ||
        name === "write_file" ||
        name === "edit_file" ||
        name === "patch_file" ||
        name === "delete_file" ||
        name === "create_file" ||
        name === "apply_patch"
      ) {
        edits += 1;
      } else if (
        name === "read" ||
        name === "read_file" ||
        name === "list_files" ||
        name === "find_files" ||
        name === "grep_search" ||
        name === "search_files" ||
        name === "web_fetch" ||
        name === "url_read" ||
        name === "web_search" ||
        name.startsWith("inspect_")
      ) {
        reads += 1;
      } else {
        tools += 1;
      }
    }
    if (thoughts === 0 && content.trim()) {
      thoughts = 1;
    }
    const parts: string[] = [];
    if (commands > 0) parts.push(`${commands} ${commands === 1 ? "command" : "commands"}`);
    if (edits > 0) parts.push(`${edits} ${edits === 1 ? "edit" : "edits"}`);
    if (thoughts > 0) parts.push(`${thoughts} ${thoughts === 1 ? "thought" : "thoughts"}`);
    if (subagents.length > 0) {
      parts.push(`${subagents.length} ${subagents.length === 1 ? "subagent" : "subagents"}`);
    }
    if (reads > 0) parts.push(`${reads} ${reads === 1 ? "read" : "reads"}`);
    if (tools > 0) parts.push(`${tools} ${tools === 1 ? "tool" : "tools"}`);
    return parts.join(", ");
  })();
  const durationLabel = elapsedMs === null ? null : formatElapsed(elapsedMs);
  const isActivelyStreaming = isStreaming || hasRunningSubagent;

  if (!content.trim() && activitySteps.length === 0 && unifiedNodes.length === 0 && !isStreaming) {
    return null;
  }

  return (
    <div className="motion-safe:animate-in motion-safe:fade-in mb-4 motion-safe:duration-300 motion-safe:ease-out">
      <div className="flex w-full items-center gap-2 border-b border-white/8">
        <button
          type="button"
          aria-expanded={panelOpen}
          aria-controls={activityPanelId}
          onClick={() => setPanelOpen((open) => !open)}
          className="text-foreground/50 hover:text-foreground/80 flex flex-1 cursor-pointer items-center gap-2 py-2 text-left text-[11px] font-bold tracking-wider uppercase transition-colors duration-200 focus-visible:ring-2 focus-visible:ring-cyan-300/40 focus-visible:outline-none"
        >
          <BrainCircuit size={13} className="text-primary/60 shrink-0" />
          <span>
            {isQueued
              ? "Queued"
              : isActivelyStreaming
                ? "Thinking & activity…"
                : "Thinking & activity"}
          </span>
        </button>
        {unifiedNodes.length > 0 ? (
          <button
            type="button"
            aria-label={
              expandSignal.expanded ? "Collapse all timeline steps" : "Expand all timeline steps"
            }
            onClick={() => {
              const nextExpanded = !expandSignal.expanded;
              if (nextExpanded) setPanelOpen(true);
              setExpandSignal((prev) => ({ expanded: nextExpanded, seq: prev.seq + 1 }));
            }}
            className="dark:text-foreground/45 dark:hover:text-foreground/85 shrink-0 cursor-pointer rounded-md border border-teal-700/25 bg-teal-500/[0.07] px-2 py-0.5 text-[10px] font-semibold text-teal-800 transition hover:border-teal-600/40 hover:bg-teal-500/15 dark:border-white/10 dark:bg-white/[0.03] dark:font-medium dark:hover:border-white/20 dark:hover:bg-white/[0.07]"
          >
            {expandSignal.expanded ? "Collapse all" : "Expand all"}
          </button>
        ) : null}
        <button
          type="button"
          aria-expanded={panelOpen}
          aria-controls={activityPanelId}
          aria-label={panelOpen ? "Collapse activity timeline" : "Expand activity timeline"}
          onClick={() => setPanelOpen((open) => !open)}
          className="text-foreground/40 hover:text-foreground/75 ml-auto flex shrink-0 cursor-pointer items-center gap-2 py-2 text-[11px] font-bold tracking-normal normal-case transition-colors duration-200 focus-visible:ring-2 focus-visible:ring-cyan-300/40 focus-visible:outline-none"
        >
          {isQueued ? (
            <span className="text-foreground/35">Waiting for your turn to start</span>
          ) : durationLabel ? (
            <span className="text-foreground/35">
              {isActivelyStreaming ? `Working for ${durationLabel}` : `Worked for ${durationLabel}`}
            </span>
          ) : null}
          <ChevronDown
            size={12}
            className={`transition-transform duration-200 ${panelOpen ? "rotate-180" : ""}`}
          />
        </button>
      </div>
      {activityMetricsLine ? (
        <div
          data-testid="thinking-activity-metrics"
          className="text-foreground/45 pt-1.5 pb-1 font-mono text-[11px]"
        >
          {activityMetricsLine}
        </div>
      ) : null}
      <div
        id={activityPanelId}
        aria-hidden={!panelOpen}
        className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none ${panelOpen ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"}`}
      >
        <div className="min-h-0 overflow-hidden">
          <div
            className="text-foreground/60 space-y-3 overscroll-contain py-3 text-xs"
            data-thinking-activity="true"
          >
            {/*
              `content` is a legacy, message-wide thinking fallback. Once a
              durable timeline exists, rendering it above the timeline makes
              reloads look like all thought was merged into one block. The
              ordered timeline is authoritative whenever present; retain the
              fallback only for older messages that have no timeline at all.
            */}
            {content.trim() && !hasNarrativeTimeline ? (
              <div className="border-b border-white/8 pb-3" data-testid="deepspace-thinking-stream">
                <div className="text-foreground/45 mb-2 text-[10px] font-semibold tracking-[0.12em] uppercase">
                  Model thinking
                </div>
                <DeepSpaceMarkdownRenderer content={content} streaming={isStreaming} compact />
              </div>
            ) : null}
            {unifiedNodes.length ? (
              <ol className="space-y-3" aria-label="Live agent timeline">
                {unifiedNodes.map((node, index) =>
                  node.kind === "subagent" ? (
                    <SubagentTimelineNode
                      key={`subagent-node-${node.subagent.id}-${index}`}
                      subagent={node.subagent}
                      index={index}
                      isLast={index === unifiedNodes.length - 1}
                      clock={clock}
                      expandSignal={expandSignal}
                    />
                  ) : (
                    <TimelineEntry
                      key={`timeline-${node.step.id}-${index}`}
                      step={node.step}
                      index={index}
                      isLast={index === unifiedNodes.length - 1}
                      onOpenFileDiff={onOpenFileDiff}
                      expandSignal={expandSignal}
                    />
                  ),
                )}
              </ol>
            ) : null}
            {!unifiedNodes.length && activitySteps.length ? (
              <div className="space-y-2" aria-label="Tool and agent activity">
                {activitySteps.map((step, index) => (
                  <ActivityStep
                    key={`activity-${step.id}-${index}`}
                    step={step}
                    onOpenFileDiff={onOpenFileDiff}
                  />
                ))}
              </div>
            ) : null}
            {isQueued &&
            !content.trim() &&
            activitySteps.length === 0 &&
            unifiedNodes.length === 0 ? (
              <div className="text-foreground/45">Your message is saved and waiting to start.</div>
            ) : null}
            {isStreaming &&
            !isQueued &&
            !content.trim() &&
            activitySteps.length === 0 &&
            unifiedNodes.length === 0 ? (
              <div className="text-foreground/45">Waiting for the model and tools…</div>
            ) : null}
            {(() => {
              const changedFilesMap = new Map<
                string,
                { path: string; additions: number; deletions: number }
              >();
              for (const s of orderedTimeline) {
                if (s.status === "failed" || !s.diffStats?.path) continue;
                if (
                  s.diffStats.additions === 0 &&
                  s.diffStats.deletions === 0 &&
                  (!s.diffStats.diffLines || s.diffStats.diffLines.length === 0)
                ) {
                  continue;
                }
                const existing = changedFilesMap.get(s.diffStats.path) ?? {
                  path: s.diffStats.path,
                  additions: 0,
                  deletions: 0,
                };
                existing.additions += s.diffStats.additions;
                existing.deletions += s.diffStats.deletions;
                changedFilesMap.set(s.diffStats.path, existing);
              }
              const changedFilePills = [...changedFilesMap.values()];
              if (!changedFilePills.length) return null;
              return (
                <div
                  className="flex flex-wrap items-center gap-1.5 pt-1"
                  data-testid="deepspace-timeline-changed-files"
                >
                  {changedFilePills.map((file) => (
                    <button
                      key={file.path}
                      type="button"
                      onClick={() => onOpenFileDiff?.(file.path)}
                      disabled={!onOpenFileDiff}
                      title={file.path}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-teal-700/25 bg-gradient-to-r from-white to-teal-50/70 px-2.5 py-1 font-mono text-[11px] font-medium shadow-xs transition hover:border-teal-600/45 hover:bg-teal-50 disabled:cursor-default dark:border-white/10 dark:bg-[#141514] dark:bg-none dark:font-normal dark:shadow-none dark:hover:border-cyan-400/30 dark:hover:bg-white/[0.06]"
                    >
                      <span className="dark:text-foreground/90 text-slate-900">
                        {fileBasename(file.path)}
                      </span>
                      <span className="font-semibold text-emerald-700 tabular-nums dark:text-emerald-400">
                        +{file.additions}
                      </span>
                      <span className="font-semibold text-rose-700 tabular-nums dark:text-rose-400">
                        -{file.deletions}
                      </span>
                    </button>
                  ))}
                </div>
              );
            })()}
          </div>
        </div>
      </div>
    </div>
  );
}
