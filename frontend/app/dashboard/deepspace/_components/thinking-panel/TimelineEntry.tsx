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
  formatDetail,
  detailPreview,
  formatElapsed,
  timelineDurationMs,
} from "./thinking-formatters";
import {
  ActivityStep,
  AnimatedActivityDetails,
  DiffBlock,
  SubagentBlock,
  TerminalBlock,
  fileBasename,
  isDiffTool,
  isSubagentTool,
  isTerminalTool,
  stepTitle,
  StepIcon,
  type TimelineExpandSignal,
} from "./ActivityBlocks";

export function BotIcon(props: { size: number; className?: string }) {
  return (
    <svg
      width={props.size}
      height={props.size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={props.className}
    >
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
    </svg>
  );
}

export function TimelineIcon({ step }: { step: TimelineStep }) {
  if (step.status === "running") {
    return <AverQelLoader size={13} className="animate-spin text-cyan-300" />;
  }
  if (step.status === "awaiting_approval") {
    return <ShieldCheck size={13} className="text-amber-300" />;
  }
  if (step.status === "failed") return <XCircle size={13} className="text-red-300" />;
  if (step.type === "thinking") return <BrainCircuit size={13} className="text-violet-300" />;
  if (step.type === "model_message")
    return <MessageCircleQuestion size={13} className="text-cyan-300" />;
  if (step.type === "plan") return <ListChecks size={13} className="text-violet-300" />;
  if (step.type === "observation") return <Eye size={13} className="text-cyan-300" />;
  if (step.type === "testing") return <FlaskConical size={13} className="text-blue-300" />;
  if (step.type === "permission") return <ShieldCheck size={13} className="text-amber-300" />;
  if (step.type === "error") return <CircleAlert size={13} className="text-red-300" />;
  if (step.toolName === "subagent_wait" && step.status === "completed") {
    return <CheckCircle2 size={13} className="text-emerald-400" />;
  }
  return <Wrench size={13} className="text-cyan-300" />;
}

export function shortTargetValue(raw: unknown, maxLen = 72): string | undefined {
  if (typeof raw !== "string") return undefined;
  const compact = raw.replace(/\s+/g, " ").trim();
  if (!compact) return undefined;
  return compact.length > maxLen ? `${compact.slice(0, maxLen - 1)}…` : compact;
}

export function shortUrlLabel(raw: unknown): string | undefined {
  const s = shortTargetValue(raw, 120);
  if (!s) return undefined;
  try {
    const u = new URL(s);
    const path = u.pathname && u.pathname !== "/" ? u.pathname : "";
    const combined = `${u.hostname.replace(/^www\./, "")}${path}`;
    return combined.length > 64 ? `${combined.slice(0, 63)}…` : combined;
  } catch {
    return shortTargetValue(s, 64);
  }
}

export function formatTimelineStepDisplay(step: TimelineStep): {
  title: string;
  target?: string;
  filePath?: string;
  showToolName: boolean;
} {
  const providedTitle = step.title.trim();
  if (step.type === "thinking") {
    return { title: providedTitle || "Internal thought", showToolName: false };
  }
  if (step.type === "model_message") {
    return { title: providedTitle || "Model message", showToolName: false };
  }
  if (step.type === "permission") {
    const input = step.toolInput ?? {};
    const target = shortTargetValue(
      input.command ?? input.cmd ?? input.path ?? input.url ?? input.query,
    );
    return {
      title:
        providedTitle ||
        (step.toolName === "ask_user" ? "Clarification Needed" : "Clearance Required"),
      target,
      showToolName: false,
    };
  }
  const toolName = (step.toolName ?? "").trim();
  const normalized = toolName.toLowerCase();
  const input = step.toolInput ?? {};
  const isRunning = step.status === "running";
  const isFailed = step.status === "failed";

  if (normalized === "subagent_wait") {
    return { title: providedTitle || "Waiting for subagent", showToolName: false };
  }
  if (normalized === "get_agent") {
    return {
      title:
        providedTitle ||
        (isRunning
          ? "Checking subagent status"
          : isFailed
            ? "Subagent check failed"
            : "Checked subagent status"),
      showToolName: false,
    };
  }
  if (normalized === "web_search" || normalized === "searxng_search") {
    const query = shortTargetValue(input.query ?? input.q);
    return {
      title:
        providedTitle ||
        (isRunning ? "Searching the web" : isFailed ? "Web search failed" : "Searched the web"),
      target: query ? `"${query}"` : undefined,
      showToolName: false,
    };
  }
  if (normalized === "web_fetch" || normalized === "url_read" || normalized === "crawl_url") {
    const target = shortUrlLabel(input.url ?? input.target);
    return {
      title:
        providedTitle || (isRunning ? "Fetching page" : isFailed ? "Fetch failed" : "Fetched page"),
      target,
      showToolName: false,
    };
  }
  if (normalized === "read" || normalized === "fs_read" || normalized === "read_file") {
    const rawPath = String(input.path ?? input.filename ?? input.target ?? "").trim();
    const target = shortTargetValue(rawPath || input.query);
    return {
      title: providedTitle || (isRunning ? "Reading" : isFailed ? "Read failed" : "Read"),
      target,
      filePath: rawPath || undefined,
      showToolName: false,
    };
  }
  if (
    normalized === "write" ||
    normalized === "fs_write" ||
    normalized === "write_file" ||
    normalized === "file_write" ||
    normalized === "edit" ||
    normalized === "fs_edit" ||
    normalized === "edit_file" ||
    normalized === "file_edit" ||
    normalized === "fs_str_replace"
  ) {
    const rawPath = String(
      step.diffStats?.path ?? input.path ?? input.filename ?? input.target ?? "",
    ).trim();
    const target = shortTargetValue(rawPath);
    const isEdit = normalized.includes("edit") || normalized.includes("str_replace");
    return {
      title:
        providedTitle ||
        (isRunning
          ? isEdit
            ? "Editing"
            : "Writing"
          : isFailed
            ? isEdit
              ? "Edit failed"
              : "Write failed"
            : isEdit
              ? "Edited"
              : "Wrote"),
      target,
      filePath: rawPath || undefined,
      showToolName: false,
    };
  }
  if (normalized === "bash" || normalized === "pwsh" || normalized === "powershell") {
    const cmd = shortTargetValue(input.command ?? input.cmd);
    return {
      title:
        (providedTitle && !/shell command/i.test(providedTitle) ? providedTitle : undefined) ||
        (isRunning ? "Running command" : isFailed ? "Command failed" : "Ran command"),
      target: cmd ? `$ ${cmd}` : undefined,
      showToolName: false,
    };
  }
  const titleClean = providedTitle;
  const titleMatchesTool =
    Boolean(toolName) &&
    titleClean.toLowerCase().includes(toolName.replace(/_/g, " ").toLowerCase());
  return {
    title: titleClean || (toolName ? toolName.replace(/_/g, " ") : "Tool call"),
    showToolName: Boolean(toolName) && !titleMatchesTool,
  };
}

export function timelineStatus(step: TimelineStep): string {
  if (step.status === "awaiting_approval") {
    return step.type === "ask_user_question" || step.toolName === "ask_user"
      ? "awaiting your answer"
      : "awaiting approval";
  }
  if (step.status === "running") return "live";
  return step.status;
}

export const TimelineEntry = memo(function TimelineEntry({
  step,
  index,
  isLast,
  onOpenFileDiff,
  expandSignal,
}: {
  step: TimelineStep;
  index: number;
  isLast: boolean;
  onOpenFileDiff?: (path: string) => void;
  expandSignal?: TimelineExpandSignal;
}) {
  const [open, setOpen] = useState(
    step.status === "running" || step.status === "awaiting_approval",
  );
  const [expandFull, setExpandFull] = useState(false);
  const previousStatus = useRef(step.status);
  const lastSignalSeq = useRef(0);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const detailsRef = useRef<HTMLDivElement>(null);
  // Thinking is intentionally contained in a scrollable panel, but it must
  // remain complete for users who explicitly open an Internal Thought entry.
  // Keep redaction and structural sanitization; remove only the display-length
  // cap for this user-visible diagnostic stream.
  const details = formatDetail(
    step.details,
    step.type === "thinking" || expandFull ? Number.MAX_SAFE_INTEGER : MAX_EXPANDED_DETAIL_LENGTH,
  );
  const inputStream = formatDetail(step.toolInputStream);
  const input = formatDetail(
    step.toolInput,
    expandFull ? Number.MAX_SAFE_INTEGER : MAX_EXPANDED_DETAIL_LENGTH,
  );
  const output = formatDetail(
    step.toolOutput,
    expandFull ? Number.MAX_SAFE_INTEGER : MAX_EXPANDED_DETAIL_LENGTH,
  );
  const outputPreview = detailPreview(output);
  const toolName = step.toolName?.trim();
  const display = formatTimelineStepDisplay(step);

  useEffect(() => {
    if (!expandSignal || expandSignal.seq === 0 || expandSignal.seq === lastSignalSeq.current) {
      return;
    }
    lastSignalSeq.current = expandSignal.seq;
    setOpen(expandSignal.expanded);
    setExpandFull(expandSignal.expanded);
  }, [expandSignal]);

  useEffect(() => {
    const wasActive =
      previousStatus.current === "running" || previousStatus.current === "awaiting_approval";
    const isActive = step.status === "running" || step.status === "awaiting_approval";

    // A newly active entry is the current working turn. When it finishes,
    // collapse it into its banner automatically. Do not override a user's
    // manual choice while the entry remains in the same state.
    if (isActive) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setOpen(true);
    } else if (wasActive && step.status === "completed") {
      // A completed entry hides its contents. A nested disclosure button can
      // still own focus at this point, so return focus to the visible trigger
      // before setting aria-hidden on its ancestor.
      if (detailsRef.current?.contains(document.activeElement)) {
        triggerRef.current?.focus();
      }
      setOpen(false);
    }
    previousStatus.current = step.status;
  }, [step.status]);

  // Persisted event streams can contain repeated ids when a provider emits a
  // lifecycle update without a distinct step id. The list position keeps the
  // disclosure target unique while preserving the event id in the DOM id.
  const detailsId = `deepspace-timeline-details-${step.id.replace(/[^a-zA-Z0-9_-]/g, "-")}-${index}`;

  return (
    <li
      className="motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-1 relative pl-7 motion-safe:duration-300 motion-safe:ease-out"
      data-testid="deepspace-timeline-step"
    >
      {!isLast ? (
        <span className="deepspace-timeline-connector absolute top-0 bottom-[-0.75rem] left-[0.4rem] w-px bg-white/8" />
      ) : null}
      <div className="border-b border-white/8 pb-3">
        <button
          ref={triggerRef}
          type="button"
          aria-expanded={open}
          aria-controls={detailsId}
          onClick={() => setOpen((value) => !value)}
          className="text-foreground/65 hover:text-foreground/85 relative flex w-full cursor-pointer items-center gap-2 rounded-sm text-left text-[10px] font-semibold tracking-[0.12em] uppercase transition-colors duration-200 focus-visible:ring-2 focus-visible:ring-cyan-300/40 focus-visible:outline-none"
        >
          <span className="deepspace-timeline-icon pointer-events-none absolute top-1/2 -left-7 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded-full border border-white/10 bg-[#101713]">
            <TimelineIcon step={step} />
          </span>
          <ChevronDown
            size={12}
            className={`shrink-0 transition-transform duration-300 ease-out motion-reduce:transition-none ${open ? "rotate-0" : "-rotate-90"}`}
          />
          <span className="text-foreground/30 tabular-nums">
            {String(index + 1).padStart(2, "0")}
          </span>
          <span className="shrink-0">{display.title}</span>
          {display.target ? (
            display.filePath && onOpenFileDiff ? (
              <span
                role="button"
                tabIndex={0}
                onClick={(event) => {
                  event.stopPropagation();
                  onOpenFileDiff(display.filePath!);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    event.stopPropagation();
                    onOpenFileDiff(display.filePath!);
                  }
                }}
                title={`Open ${display.filePath}`}
                className="min-w-0 truncate rounded border border-teal-700/20 bg-teal-500/10 px-1.5 py-0.5 font-mono text-[10px] font-medium tracking-normal text-teal-800 normal-case transition hover:bg-teal-500/20 hover:text-teal-950 dark:border-transparent dark:bg-white/[0.06] dark:font-normal dark:text-cyan-300/90 dark:hover:bg-white/10 dark:hover:text-cyan-200"
              >
                {display.target}
              </span>
            ) : (
              <span
                className={`text-foreground/80 min-w-0 font-mono font-normal tracking-normal normal-case ${
                  open && expandFull ? "break-words whitespace-pre-wrap" : "truncate"
                }`}
              >
                {display.target}
              </span>
            )
          ) : display.showToolName && toolName ? (
            <span className="text-foreground/85 min-w-0 truncate font-mono normal-case">
              {toolName}
            </span>
          ) : null}
          {step.diffStats ? (
            <span className="flex shrink-0 items-center gap-1.5 font-mono text-[10px] font-semibold tracking-normal normal-case tabular-nums">
              <span className="text-emerald-700 dark:text-emerald-400">
                +{step.diffStats.additions}
              </span>
              <span className="text-rose-700 dark:text-rose-400">-{step.diffStats.deletions}</span>
            </span>
          ) : null}
          <span className="text-foreground/40 ml-auto shrink-0 text-[9px] tracking-normal normal-case">
            {timelineStatus(step)}
          </span>
        </button>
        <div
          id={detailsId}
          ref={detailsRef}
          aria-hidden={!open}
          className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none ${open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"}`}
        >
          <div className="min-h-0 overflow-hidden">
            {details ? (
              <div
                className={`text-foreground/70 mt-2 ${
                  step.type === "thinking"
                    ? expandFull
                      ? ""
                      : "max-h-64 overflow-auto overscroll-contain"
                    : "leading-5 whitespace-pre-wrap"
                }`}
                data-thinking-scroll={step.type === "thinking" ? "true" : undefined}
              >
                {step.type === "thinking" || step.type === "model_message" ? (
                  <DeepSpaceMarkdownRenderer
                    content={details}
                    streaming={step.status === "running"}
                    compact
                  />
                ) : (
                  details
                )}
              </div>
            ) : null}
            {inputStream && (step.status === "running" || !input) ? (
              <div className="deepspace-tool-arguments mt-2 border-l py-1 pl-3">
                <div className="deepspace-tool-arguments-label mb-1 text-[9px] font-semibold tracking-[0.12em] uppercase">
                  Live tool arguments
                </div>
                <pre
                  className={`deepspace-tool-arguments-text text-[10px] leading-5 break-words whitespace-pre-wrap ${
                    expandFull ? "" : "max-h-40 overflow-auto overscroll-contain"
                  }`}
                >
                  {inputStream}
                </pre>
              </div>
            ) : null}
            {input ? (
              <AnimatedActivityDetails label="Request details" forceSignal={expandSignal}>
                <pre
                  className={`text-foreground/60 py-2 text-[10px] leading-5 break-words whitespace-pre-wrap ${
                    expandFull ? "" : "max-h-48 overflow-auto overscroll-contain"
                  }`}
                >
                  {input}
                </pre>
              </AnimatedActivityDetails>
            ) : null}
            {step.type !== "permission" && isTerminalTool(toolName ?? "") ? (
              <TerminalBlock
                toolName={toolName}
                status={step.status}
                toolInput={step.toolInput}
                rawOutput={step.toolOutput}
                input={input}
                output={output}
                forceExpand={expandFull}
              />
            ) : null}
            {step.type !== "permission" && isDiffTool(toolName ?? "") && step.diffStats ? (
              <DiffBlock
                diffStats={step.diffStats}
                onOpenDiff={onOpenFileDiff}
                forceExpand={expandFull}
              />
            ) : null}
            {output &&
            (step.type === "permission" ||
              (!isTerminalTool(toolName ?? "") &&
                !(isDiffTool(toolName ?? "") && step.diffStats))) ? (
              <AnimatedActivityDetails
                label={step.status === "running" ? "Live tool output" : "Tool result"}
                preview={outputPreview}
                defaultOpen={step.status === "running" || step.status === "failed"}
                forceSignal={expandSignal}
              >
                <pre
                  className={`text-foreground/60 py-2 text-[10px] leading-5 break-words whitespace-pre-wrap ${
                    expandFull ? "" : "max-h-56 overflow-auto overscroll-contain"
                  }`}
                >
                  {output}
                </pre>
              </AnimatedActivityDetails>
            ) : null}
          </div>
        </div>
      </div>
    </li>
  );
});
