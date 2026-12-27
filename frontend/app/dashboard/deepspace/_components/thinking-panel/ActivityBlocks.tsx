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

import {
  MAX_EXPANDED_DETAIL_LENGTH,
  truncateDetail,
  sanitizeDetail,
  humanizeKey,
  readableValue,
  readablePartialStructuredText,
  formatDetail,
  detailPreview,
  formatElapsed,
  timelineDurationMs,
} from "./thinking-formatters";
import { BotIcon } from "./TimelineEntry";

export type TimelineExpandSignal = {
  expanded: boolean;
  seq: number;
};

export function AnimatedActivityDetails({
  label,
  preview,
  defaultOpen = false,
  forceSignal,
  children,
}: {
  label: string;
  preview?: string | null;
  defaultOpen?: boolean;
  forceSignal?: TimelineExpandSignal;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const lastSignalSeq = useRef(0);
  const id = `deepspace-detail-${useId().replace(/:/g, "")}`;

  useEffect(() => {
    if (!forceSignal || forceSignal.seq === 0 || forceSignal.seq === lastSignalSeq.current) {
      return;
    }
    lastSignalSeq.current = forceSignal.seq;
    setOpen(forceSignal.expanded);
  }, [forceSignal]);

  return (
    <div className="mt-2 border-t border-white/6 pt-1">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((value) => !value)}
        className="text-foreground/45 hover:text-foreground/75 flex w-full cursor-pointer items-center gap-1 py-1 text-left text-[10px] transition-colors duration-200 focus-visible:ring-2 focus-visible:ring-cyan-300/40 focus-visible:outline-none"
      >
        <ChevronDown
          size={12}
          className={`shrink-0 transition-transform duration-300 ease-out motion-reduce:transition-none ${open ? "rotate-0" : "-rotate-90"}`}
        />
        <span>{label}</span>
        {preview ? <span className="normal-case">— {preview}</span> : null}
      </button>
      <div
        id={id}
        aria-hidden={!open}
        className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none ${open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"}`}
      >
        <div className="min-h-0 overflow-hidden">{children}</div>
      </div>
    </div>
  );
}

export function stepTitle(step: AgentStep): string {
  if (step.data?.phase === "resolving_provider") return "Model Selection";
  if (step.data?.phase === "provider_ready") return "Provider Connection";
  if (step.data?.phase === "provider_unavailable") return "Provider Unavailable";
  if (step.data?.phase === "finalizing") return "Turn Finalization";
  if (step.type === "plan") return "Plan";
  if (step.type === "permission_request" || step.type === "ask_user_question")
    return "Approval or input required";
  if (step.type === "observing") return "Observation";
  if (step.type === "agent_testing") return "Testing";
  if (step.type === "agent_verifying") return "Verification";
  if (step.type === "agent_self_correct") return "Self-correction";
  if (step.type === "tool_error") return "Tool error";
  if (step.type === "tool_result") return "Tool result";
  return "Tool call";
}

export function StepIcon({ step }: { step: AgentStep }) {
  if (step.status === "running")
    return <AverQelLoader size={13} className="animate-spin text-cyan-300" />;
  if (step.status === "awaiting_approval")
    return <ShieldCheck size={13} className="text-amber-300" />;
  if (step.status === "failed") return <XCircle size={13} className="text-red-300" />;
  if (step.data?.phase === "resolving_provider")
    return <BrainCircuit size={13} className="text-violet-300" />;
  if (step.data?.phase === "provider_ready")
    return <CheckCircle2 size={13} className="text-emerald-400" />;
  if (step.type === "plan") return <ListChecks size={13} className="text-violet-300" />;
  if (step.type === "observing") return <Eye size={13} className="text-cyan-300" />;
  if (step.type === "agent_testing" || step.type === "agent_verifying") {
    return <FlaskConical size={13} className="text-blue-300" />;
  }
  if (step.type === "permission_request" || step.type === "ask_user_question") {
    return <MessageCircleQuestion size={13} className="text-amber-300" />;
  }
  if (step.type === "tool_error") return <CircleAlert size={13} className="text-red-300" />;
  if (step.status === "completed") return <CheckCircle2 size={13} className="text-emerald-300" />;
  return <Wrench size={13} className="text-cyan-300" />;
}

export const ActivityStep = memo(function ActivityStep({
  step,
  onOpenFileDiff,
}: {
  step: AgentStep;
  onOpenFileDiff?: (path: string) => void;
}) {
  const input = formatDetail(step.toolInput ?? step.data?.tool_input);
  const output = formatDetail(
    step.toolOutput ?? step.plan ?? step.data?.message,
    MAX_EXPANDED_DETAIL_LENGTH,
  );
  const outputPreview = detailPreview(output);
  const diffStats = step.diffStats;
  const toolName = step.toolName?.trim() ?? "";
  const isUserQuestion = step.type === "ask_user_question" || toolName === "ask_user";
  const statusLabel =
    step.status === "awaiting_approval"
      ? isUserQuestion
        ? "awaiting your answer"
        : "awaiting approval"
      : step.status === "running"
        ? "running"
        : step.status;

  return (
    <div
      className="motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-1 border-b border-white/8 pb-3 motion-safe:duration-300 motion-safe:ease-out"
      data-testid="deepspace-activity-step"
    >
      <div className="text-foreground/65 flex items-center gap-2 text-[10px] font-semibold tracking-[0.12em] uppercase">
        <StepIcon step={step} />
        <span>{stepTitle(step)}</span>
        {toolName ? (
          <span className="text-foreground/85 min-w-0 truncate font-mono normal-case">
            {toolName}
          </span>
        ) : null}
        <span className="text-foreground/40 ml-auto shrink-0 text-[9px] tracking-normal normal-case">
          {statusLabel}
        </span>
      </div>
      {input ? (
        <AnimatedActivityDetails label="Input">
          <pre className="text-foreground/60 max-h-48 overflow-auto py-2 text-[10px] leading-5 break-words whitespace-pre-wrap">
            {input}
          </pre>
        </AnimatedActivityDetails>
      ) : null}
      {isTerminalTool(toolName) ? (
        <TerminalBlock
          toolName={toolName}
          status={step.status}
          toolInput={step.toolInput}
          rawOutput={step.toolOutput}
          input={input}
          output={output}
        />
      ) : null}
      {isSubagentTool(toolName) ? <SubagentBlock step={step} /> : null}
      {isDiffTool(toolName) && diffStats ? (
        <DiffBlock diffStats={diffStats} onOpenDiff={onOpenFileDiff} />
      ) : null}
      {output &&
      !isTerminalTool(toolName) &&
      !isSubagentTool(toolName) &&
      !(isDiffTool(toolName) && diffStats) ? (
        <AnimatedActivityDetails
          label="Output / progress"
          preview={outputPreview}
          defaultOpen={step.status === "running"}
        >
          <pre className="text-foreground/60 max-h-56 overflow-auto py-2 text-[10px] leading-5 break-words whitespace-pre-wrap">
            {output}
          </pre>
        </AnimatedActivityDetails>
      ) : null}
    </div>
  );
});

export function isTerminalTool(toolName: string): boolean {
  const normalized = toolName.trim().toLowerCase();
  return (
    [
      "bash",
      "pwsh",
      "powershell",
      "ssh_run",
      "terminal_open",
      "terminal_read",
      "terminal_write",
      "terminal_close",
      "terminal_list",
      "terminal_signal",
      "terminal_job",
    ].includes(normalized) ||
    normalized.startsWith("terminal_") ||
    normalized.startsWith("ssh_")
  );
}

export function fileBasename(path: string): string {
  const parts = path.split(/[\\/]/).filter(Boolean);
  return parts[parts.length - 1] ?? path;
}

export function formatTerminalBody(
  rawToolOutput: string | null | undefined,
  formattedOutput: string | null | undefined,
): string {
  const raw = typeof rawToolOutput === "string" ? rawToolOutput.trim() : "";
  if (raw.startsWith("{")) {
    try {
      const parsed = JSON.parse(raw) as Record<string, unknown>;
      const text =
        typeof parsed.output === "string"
          ? parsed.output
          : typeof parsed.stdout === "string"
            ? [parsed.stdout, typeof parsed.stderr === "string" ? parsed.stderr : ""]
                .filter(Boolean)
                .join("\n")
            : null;
      if (text !== null) return text;
    } catch {
      // Keep raw string when output is truncated JSON or plain text.
    }
  }
  return formattedOutput ?? raw;
}

export function isSubagentTool(toolName: string): boolean {
  return ["subagent", "subagent_fork", "send_message", "interrupt_agent"].includes(toolName);
}

export function isDiffTool(toolName: string): boolean {
  return [
    "write",
    "fs_write",
    "edit",
    "fs_edit",
    "fs_str_replace",
    "write_file",
    "file_write",
    "edit_file",
    "file_edit",
  ].includes(toolName);
}

export function terminalCommand(input: Record<string, unknown> | undefined): string {
  if (!input) return "";
  const command = input["command"] ?? input["cmd"] ?? input["text"] ?? input["content"] ?? "";
  return typeof command === "string" ? command : "";
}

export function extractTerminalExitCode(rawToolOutput: string | null | undefined): number | null {
  const raw = typeof rawToolOutput === "string" ? rawToolOutput.trim() : "";
  if (raw.startsWith("{")) {
    try {
      const parsed = JSON.parse(raw) as Record<string, unknown>;
      if (typeof parsed.exit_code === "number") return parsed.exit_code;
      if (typeof parsed.returncode === "number") return parsed.returncode;
    } catch {
      // Ignore partial JSON while streaming.
    }
  }
  return null;
}

/** Render a terminal/shell block matching assistant-ui terminal-block inside the timeline. */
export function TerminalBlock({
  toolName,
  status,
  toolInput,
  rawOutput,
  input,
  output,
  forceExpand = false,
}: {
  toolName?: string;
  status: string;
  toolInput?: Record<string, unknown>;
  rawOutput?: string;
  input: string | null | undefined;
  output: string | null | undefined;
  forceExpand?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [expanded, setExpanded] = useState(forceExpand);
  const command = toolInput ? terminalCommand(toolInput) : (input ?? "");
  const bodyText = formatTerminalBody(rawOutput, output);
  const exitCode = extractTerminalExitCode(rawOutput);
  const isRunning = status === "running";
  const isFailed = status === "failed" || (exitCode !== null && exitCode !== 0);
  const isClosed =
    toolName === "terminal_close" || (typeof output === "string" && output.includes("closed"));
  const isFullExpanded = expanded || forceExpand;

  const handleCopy = () => {
    const payload = [command, bodyText].filter(Boolean).join("\n");
    if (!payload || typeof navigator === "undefined" || !navigator.clipboard?.writeText) return;
    void navigator.clipboard.writeText(payload).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  };

  return (
    <div
      className="my-2 overflow-hidden rounded-xl border border-teal-700/25 bg-gradient-to-br from-white via-slate-50/90 to-teal-50/55 dark:border-white/10 dark:bg-[#141514] dark:bg-none"
      data-testid="deepspace-activity-terminal"
    >
      <div className="flex items-start gap-2 border-b border-teal-700/15 bg-teal-50/60 px-3.5 py-2 dark:border-white/[0.07] dark:bg-transparent">
        <Terminal size={12} className="dark:text-foreground/45 mt-0.5 shrink-0 text-teal-700" />
        <span
          className={`dark:text-foreground/90 min-w-0 flex-1 font-mono text-[11.5px] font-semibold text-slate-900 dark:font-medium ${
            isFullExpanded ? "break-words whitespace-pre-wrap" : "truncate"
          }`}
        >
          {command || toolName || "terminal"}
        </span>
        {isRunning ? (
          <span className="inline-flex shrink-0 items-center gap-1.5 font-mono text-[11px] font-semibold text-emerald-700 dark:text-emerald-400">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-600 dark:bg-emerald-400" />
            running
          </span>
        ) : isClosed ? (
          <span className="dark:text-foreground/45 shrink-0 font-mono text-[11px] text-slate-500">
            closed
          </span>
        ) : isFailed ? (
          <span className="inline-flex shrink-0 items-center gap-1 font-mono text-[11px] font-semibold text-rose-700 tabular-nums dark:text-rose-400">
            <XCircle size={11} />
            exit {exitCode ?? 1}
          </span>
        ) : (
          <span className="inline-flex shrink-0 items-center gap-1 font-mono text-[11px] font-semibold text-emerald-700 tabular-nums dark:text-emerald-400">
            <Check size={11} />
            exit {exitCode ?? 0}
          </span>
        )}
        <button
          type="button"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={isFullExpanded}
          aria-label={isFullExpanded ? "Compact terminal view" : "Expand terminal end to end"}
          title={isFullExpanded ? "Compact terminal view" : "Expand end to end"}
          className="dark:text-foreground/45 dark:hover:text-foreground/90 inline-flex shrink-0 cursor-pointer items-center rounded p-1 text-slate-600 transition hover:bg-teal-500/10 hover:text-slate-950 dark:hover:bg-white/[0.08]"
        >
          {isFullExpanded ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
        </button>
        <button
          type="button"
          onClick={handleCopy}
          aria-label={copied ? "Copied terminal output" : "Copy terminal output"}
          title={copied ? "Copied" : "Copy"}
          className="dark:text-foreground/45 dark:hover:text-foreground/90 inline-flex shrink-0 cursor-pointer items-center rounded p-1 text-slate-600 transition hover:bg-teal-500/10 hover:text-slate-950 dark:hover:bg-white/[0.08]"
        >
          {copied ? (
            <Check size={12} className="text-emerald-700 dark:text-emerald-400" />
          ) : (
            <Copy size={12} />
          )}
        </button>
      </div>
      {bodyText ? (
        <pre
          className={`deepspace-code-scroll dark:text-foreground/80 overscroll-contain px-3.5 py-2.5 font-mono text-[11.5px] leading-relaxed break-words whitespace-pre-wrap text-slate-800 ${
            isFullExpanded ? "" : "max-h-56 overflow-auto"
          }`}
        >
          {bodyText}
        </pre>
      ) : null}
    </div>
  );
}

/** Render a green/red code-diff card matching assistant-ui elements/code-diff. */
export function DiffBlock({
  diffStats,
  onOpenDiff,
  forceExpand = false,
}: {
  diffStats: NonNullable<AgentStep["diffStats"]>;
  onOpenDiff?: (path: string) => void;
  forceExpand?: boolean;
}) {
  const additions = diffStats.additions ?? 0;
  const deletions = diffStats.deletions ?? 0;
  const diffLines = diffStats.diffLines ?? [];

  return (
    <div
      className="my-2 overflow-hidden rounded-xl border border-teal-700/25 bg-gradient-to-r from-white via-teal-50/45 to-cyan-50/55 dark:border-white/10 dark:bg-[#141514] dark:bg-none"
      data-testid="deepspace-activity-diff"
    >
      <div className="flex items-center gap-2 px-3.5 py-2">
        <FileText size={12} className="dark:text-foreground/45 shrink-0 text-teal-700" />
        {onOpenDiff && diffStats.path ? (
          <button
            type="button"
            onClick={() => onOpenDiff(diffStats.path)}
            className="dark:text-foreground/90 min-w-0 cursor-pointer truncate font-mono text-[11.5px] font-semibold text-slate-900 transition hover:text-teal-700 dark:font-medium dark:hover:text-cyan-300"
            title={`Open ${diffStats.path} in review panel`}
          >
            {diffStats.path}
          </button>
        ) : diffStats.path ? (
          <span className="dark:text-foreground/90 min-w-0 truncate font-mono text-[11.5px] font-semibold text-slate-900 dark:font-medium">
            {diffStats.path}
          </span>
        ) : null}
        <span className="ml-auto flex shrink-0 items-center gap-2 font-mono text-[11px] font-semibold tabular-nums">
          <span className="text-emerald-700 dark:text-emerald-400">+{additions}</span>
          <span className="text-rose-700 dark:text-rose-400">-{deletions}</span>
          {onOpenDiff && diffStats.path ? (
            <button
              type="button"
              onClick={() => onOpenDiff(diffStats.path)}
              className="dark:text-foreground/55 dark:hover:text-foreground rounded-md px-1.5 py-0.5 text-[10px] font-semibold text-teal-800 transition hover:bg-teal-500/15 hover:text-teal-950 dark:hover:bg-white/[0.08]"
            >
              Review
            </button>
          ) : null}
        </span>
      </div>
      {diffLines.length > 0 ? (
        <div
          className={`deepspace-code-scroll overscroll-contain border-t border-teal-700/15 dark:border-white/[0.07] ${
            forceExpand ? "overflow-x-auto" : "max-h-64 overflow-auto"
          }`}
        >
          <table className="w-full font-mono text-[11.5px] leading-5">
            <tbody>
              {diffLines.map((line, idx) => {
                const isAdded = line.type === "added";
                const isRemoved = line.type === "removed";
                return (
                  <tr
                    key={`${diffStats.path}-${idx}`}
                    className={
                      isAdded
                        ? "bg-emerald-500/[0.12] dark:bg-emerald-500/[0.13]"
                        : isRemoved
                          ? "bg-rose-500/[0.12] dark:bg-rose-500/[0.13]"
                          : ""
                    }
                  >
                    <td
                      className={`w-7 px-2 text-center font-semibold select-none ${
                        isAdded
                          ? "text-emerald-700 dark:text-emerald-400"
                          : isRemoved
                            ? "text-rose-700 dark:text-rose-400"
                            : "dark:text-foreground/30 text-slate-400"
                      }`}
                    >
                      {line.type === "unchanged" ? " " : isAdded ? "+" : "-"}
                    </td>
                    <td className="pr-3.5 whitespace-pre">
                      <span>
                        {renderHighlightedLineTokens(
                          line.text,
                          diffStats.path.split(".").pop()?.toLowerCase() ?? "typescript",
                        )}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}

/** Render a subagent delegation block. */
export function SubagentBlock({ step }: { step: AgentStep }) {
  const input = step.toolInput ?? {};
  const agentName =
    typeof input["description"] === "string"
      ? (input["description"] as string)
      : typeof input["agent_name"] === "string"
        ? (input["agent_name"] as string)
        : "";
  const mission =
    typeof input["task"] === "string"
      ? (input["task"] as string)
      : typeof input["mission"] === "string"
        ? (input["mission"] as string)
        : "";
  const mode =
    typeof input["mode"] === "string"
      ? (input["mode"] as string)
      : input["continuable"] === true
        ? "continuable"
        : "one-shot";
  const isRunning = step.status === "running";
  const liveProgress =
    typeof step.toolOutput === "string" && step.toolOutput.trim() ? step.toolOutput.trim() : "";

  return (
    <div
      className="mb-2 rounded-lg border border-white/8 bg-white/5 p-3"
      data-testid="deepspace-activity-subagent"
    >
      <div className="mb-1 flex items-center gap-2">
        <BotIcon size={11} className="text-amber-300" />
        <span className="text-foreground/60 text-[9px] font-semibold tracking-[0.12em] uppercase">
          Sub-agent
        </span>
        {isRunning ? (
          <span className="ml-auto h-1.5 w-1.5 animate-pulse rounded-full bg-amber-400" />
        ) : null}
      </div>
      {agentName ? (
        <div className="text-foreground/80 mb-1 text-[10px] leading-5">{agentName}</div>
      ) : null}
      {mission ? (
        <div className="text-foreground/60 max-h-48 overflow-auto overscroll-contain text-[10px] leading-5 break-words whitespace-pre-wrap">
          {mission}
        </div>
      ) : null}
      {liveProgress ? (
        <div
          className="mt-1.5 truncate font-mono text-[10px] text-cyan-200/75"
          data-testid="deepspace-activity-subagent-progress"
        >
          {liveProgress}
        </div>
      ) : null}
      <div className="text-foreground/40 mt-2 flex items-center gap-2 text-[9px]">
        <span>{mode === "continuable" ? "Continuable" : "One-shot"}</span>
        <span className="w-px bg-white/8" />
        <span>{step.durationMs ? `${step.durationMs}ms` : "—"}</span>
      </div>
    </div>
  );
}
