"use client";

import { AlertCircle, Bot, Check, Copy, RefreshCcw, Trash2 } from "lucide-react";
import { useState } from "react";

import FeedbackActions from "@/app/dashboard/query/_components/composer/FeedbackActions";
import type { QueryThreadMessage } from "../../_lib/stream-protocol";

import QueryAssistantAvatar from "../composer/QueryAssistantAvatar";
import RichMessageRenderer from "./RichMessageRenderer";
import StreamingTypingIndicator from "./StreamingTypingIndicator";

interface AssistantMessageProps {
  mode?: "query" | "deepspace";
  message: QueryThreadMessage;
  isStreaming: boolean;
  canRegenerate?: boolean;
  onRetry?: () => void;
  onRegenerate?: (assistantMessageId: string) => void;
  onActivateVersion?: (messageId: string, versionId: string) => void;
  onDelete?: (messageId: string) => void;
  onPreviewDocument: (payload: {
    id: string;
    name: string;
    page?: number;
    sourceType?: string;
    rowNumbers?: number[];
    matchedRowCount?: number;
  }) => void;
  onFollowupSelect: (query: string) => void;
  onQuoteSelect?: (quote: string) => void;
  onOpenReasoningTrace?: (messageId: string) => void;
}

export default function AssistantMessage({
  mode = "query",
  message,
  isStreaming,
  canRegenerate = false,
  onRegenerate,
  onActivateVersion,
  onDelete,
  onPreviewDocument,
  onFollowupSelect,
  onQuoteSelect,
  onOpenReasoningTrace,
}: AssistantMessageProps) {
  const [copied, setCopied] = useState(false);
  const showWorkflowMeta = mode !== "deepspace";
  const hasRenderablePayload =
    message.content.trim().length > 0 ||
    message.blocks.length > 0 ||
    message.citations.length > 0 ||
    (message.agentEvents?.length ?? 0) > 0 ||
    Boolean(message.trace) ||
    (showWorkflowMeta && message.followups.length > 0) ||
    Boolean(message.error);

  if (!isStreaming && !hasRenderablePayload) {
    return null;
  }

  const versions = message.versions ?? [];
  const versionCount = message.versionCount ?? versions.length;
  const activeVersionPosition = Math.max(
    0,
    versions.findIndex((version) => version.id === message.activeVersionId),
  );
  const responseMetrics: Array<{ label: string; value: string }> = [];
  if (mode === "query" && message.metrics) {
    const estimated = message.metrics.tokenUsageSource === "estimated";
    const answerTokens = message.metrics.completionTokens;
    const totalTokens = message.metrics.totalTokens;
    if (answerTokens !== undefined && answerTokens > 0) {
      responseMetrics.push({
        label: "Answer",
        value: `${estimated ? "~" : ""}${answerTokens.toLocaleString()} tokens`,
      });
    }
    if (totalTokens !== undefined && totalTokens > 0) {
      responseMetrics.push({
        label: "Total",
        value: `${estimated ? "~" : ""}${totalTokens.toLocaleString()} tokens`,
      });
    }
    if (message.metrics.contextUsage !== undefined && message.metrics.contextUsage >= 0) {
      responseMetrics.push({
        label: "Context",
        value: `${Math.round(message.metrics.contextUsage * 100)}%`,
      });
    }
    if (message.metrics.ttftMs !== undefined && message.metrics.ttftMs > 0) {
      const ttft =
        message.metrics.ttftMs < 1000
          ? `${Math.round(message.metrics.ttftMs)} ms`
          : `${(message.metrics.ttftMs / 1000).toFixed(1)} s`;
      responseMetrics.push({ label: "TTFT", value: ttft });
    }
    if (message.metrics.tokensPerSec !== undefined && message.metrics.tokensPerSec > 0) {
      responseMetrics.push({ label: "Speed", value: `${message.metrics.tokensPerSec} tok/s` });
    }
  }

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1200);
    } catch {
      setCopied(false);
    }
  };

  return (
    <article className="mx-auto max-w-[74rem] px-2 py-5 sm:px-3 sm:py-6">
      <div className="flex items-start gap-3 sm:gap-4">
        {mode === "query" ? (
          <QueryAssistantAvatar />
        ) : (
          <div className="theme-accent-pill mt-1.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-[1.35rem] shadow-[0_18px_42px_-28px_rgba(99,102,241,0.35)] sm:h-11 sm:w-11 sm:rounded-[1.5rem]">
            <Bot size={18} className="text-primary" />
          </div>
        )}

        <div className="w-full flex-1">
          <div className="text-muted-foreground mb-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[10px] tracking-[0.24em] uppercase sm:mb-4 sm:text-[11px]">
            <span className="text-foreground font-semibold">AverQel AI</span>
            {message.cached ? <span className="text-foreground/34">cached</span> : null}
            {message.traceId ? (
              <span className="text-foreground/28 font-mono text-[10px] tracking-normal normal-case sm:text-[11px]">
                {message.traceId}
              </span>
            ) : null}
          </div>

          <div className="text-foreground/90 min-w-0">
            {isStreaming && !message.content.trim() && !message.error ? (
              <div className="mb-4">
                <StreamingTypingIndicator phase={message.streamPhase} />
              </div>
            ) : null}

            {message.error ? (
              <div className="border-danger/20 bg-danger/5 text-danger mb-5 flex items-start gap-3 rounded-[1.4rem] border px-4 py-3.5 text-sm">
                <AlertCircle size={16} className="mt-0.5 shrink-0" />
                <div>
                  <p className="font-semibold">{message.error.message}</p>
                  <p className="text-danger/60 mt-1 text-xs">{message.error.code}</p>
                </div>
              </div>
            ) : null}

            <RichMessageRenderer
              mode={mode}
              message={message}
              isStreaming={isStreaming}
              onPreviewDocument={onPreviewDocument}
              onFollowupSelect={onFollowupSelect}
              onQuoteSelect={onQuoteSelect}
              onOpenReasoningTrace={onOpenReasoningTrace}
            />

            {mode !== "query" && message.metrics && (
              <div className="border-glass-border/30 text-foreground/30 mt-5 flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t pt-3 text-[10px] font-medium tracking-tight">
                {message.metrics.modelName && (
                  <span className="border-glass-border/30 flex items-center gap-1.5 border-r pr-4 tracking-[0.1em] uppercase">
                    <Bot size={11} className="opacity-40" />
                    {message.metrics.modelName}
                  </span>
                )}
                {message.metrics.tokensPerSec !== undefined && message.metrics.tokensPerSec > 0 && (
                  <span className="flex items-center gap-1.5">
                    <span className="bg-primary/40 h-1 w-1 rounded-full" />
                    {message.metrics.tokensPerSec} Tok/s
                  </span>
                )}
                {message.metrics.totalTokens !== undefined && message.metrics.totalTokens > 0 && (
                  <span className="flex items-center gap-1.5">
                    <span className="bg-primary/40 h-1 w-1 rounded-full" />
                    {message.metrics.totalTokens} Tokens
                  </span>
                )}
                {message.metrics.ttftMs !== undefined && message.metrics.ttftMs > 0 && (
                  <span className="flex items-center gap-1.5">
                    <span className="bg-primary/40 h-1 w-1 rounded-full" />
                    TTFT: {message.metrics.ttftMs}ms
                  </span>
                )}
              </div>
            )}

            {responseMetrics.length > 0 ? (
              <div
                role="group"
                aria-label="Response metrics"
                className="border-glass-border/40 scrollbar-hide mt-5 flex w-full min-w-0 flex-nowrap items-center gap-2 overflow-x-auto border-y py-2"
              >
                {responseMetrics.map((metric) => (
                  <span
                    key={metric.label}
                    className="border-glass-border bg-surface-1/55 text-foreground/65 inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[10px] leading-none whitespace-nowrap"
                  >
                    <span className="text-foreground/40 font-sans font-medium">{metric.label}</span>
                    <span>{metric.value}</span>
                  </span>
                ))}
              </div>
            ) : null}
          </div>

          {!isStreaming ? (
            <div className="text-muted-foreground mt-4 flex flex-wrap items-center justify-between gap-2 pb-1 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                {mode !== "query" &&
                message.metrics?.tokensPerSec !== undefined &&
                message.metrics.tokensPerSec > 0 ? (
                  <span className="border-glass-border bg-surface-1/60 inline-flex items-center gap-1 rounded-full border px-2.5 py-1 font-mono text-[10px]">
                    {message.metrics.tokensPerSec} tok/s
                  </span>
                ) : null}
                {mode !== "query" &&
                message.metrics?.ttftMs !== undefined &&
                message.metrics.ttftMs > 0 ? (
                  <span className="border-glass-border bg-surface-1/60 inline-flex items-center gap-1 rounded-full border px-2.5 py-1 font-mono text-[10px]">
                    TTFT {(message.metrics.ttftMs / 1000).toFixed(2)}s
                  </span>
                ) : null}
                {versionCount > 1 && onActivateVersion ? (
                  <div className="border-glass-border inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5">
                    <button
                      type="button"
                      onClick={() =>
                        onActivateVersion(
                          message.id,
                          versions[Math.max(0, activeVersionPosition - 1)]!.id,
                        )
                      }
                      disabled={activeVersionPosition === 0}
                      aria-label="Previous version"
                      title="Previous version"
                      className="hover:text-foreground inline-flex h-6 w-6 items-center justify-center rounded-full transition disabled:opacity-40"
                    >
                      ←
                    </button>
                    <span className="px-1 font-mono text-[10px]">
                      {activeVersionPosition + 1} / {versionCount}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        onActivateVersion(
                          message.id,
                          versions[Math.min(versionCount - 1, activeVersionPosition + 1)]!.id,
                        )
                      }
                      disabled={activeVersionPosition >= versionCount - 1}
                      aria-label="Next version"
                      title="Next version"
                      className="hover:text-foreground inline-flex h-6 w-6 items-center justify-center rounded-full transition disabled:opacity-40"
                    >
                      →
                    </button>
                  </div>
                ) : null}
              </div>

              <div className="border-glass-border bg-surface-1/60 inline-flex flex-nowrap items-center gap-0.5 rounded-xl border px-1.5 py-1">
                {mode !== "deepspace" &&
                (message.content.trim().length > 0 || message.blocks.length > 0) ? (
                  <>
                    <FeedbackActions messageId={message.id} content={message.content} compact />
                    <span className="bg-glass-border mx-1 h-4 w-px shrink-0" />
                  </>
                ) : null}
                <button
                  type="button"
                  onClick={handleCopy}
                  aria-label={copied ? "Copied" : "Copy"}
                  title={copied ? "Copied" : "Copy"}
                  className="hover:bg-surface-2 hover:text-foreground inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg transition"
                >
                  {copied ? <Check size={14} className="text-emerald-400" /> : <Copy size={14} />}
                </button>
                {onDelete ? (
                  <button
                    type="button"
                    onClick={() => onDelete(message.id)}
                    aria-label="Delete"
                    title="Delete"
                    className="hover:bg-surface-2 hover:text-foreground inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg transition"
                  >
                    <Trash2 size={14} />
                  </button>
                ) : null}
                {canRegenerate ? (
                  <button
                    type="button"
                    onClick={() => onRegenerate?.(message.id)}
                    aria-label="Regenerate"
                    title="Regenerate"
                    className="hover:bg-surface-2 hover:text-primary inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg transition"
                  >
                    <RefreshCcw size={14} />
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </article>
  );
}
