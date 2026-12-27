"use client";

import { Fragment, useState, type ReactNode } from "react";
import { MessageSquarePlus, X } from "lucide-react";

import type { LineReviewComment } from "../../_lib/modules/review-comments";

export interface DiffLineItem {
  type: "added" | "removed" | "unchanged";
  text: string;
}

interface InlineDiffCommentTableProps {
  filePath: string;
  diffLines: DiffLineItem[];
  keyPrefix: string;
  lineWrap?: boolean;
  renderLine: (text: string) => ReactNode;
  reviewComments?: LineReviewComment[];
  onAddReviewComment?: (comment: Omit<LineReviewComment, "id">) => void;
}

export default function InlineDiffCommentTable({
  filePath,
  diffLines,
  keyPrefix,
  lineWrap = false,
  renderLine,
  reviewComments = [],
  onAddReviewComment,
}: InlineDiffCommentTableProps) {
  const [anchorLine, setAnchorLine] = useState<number | null>(null);
  const [endLine, setEndLine] = useState<number | null>(null);
  const [draftComment, setDraftComment] = useState("");

  const selectionStart =
    anchorLine !== null && endLine !== null ? Math.min(anchorLine, endLine) : anchorLine;
  const selectionEnd =
    anchorLine !== null && endLine !== null ? Math.max(anchorLine, endLine) : anchorLine;

  const handleLineClick = (lineNum: number, shiftKey: boolean) => {
    if (!onAddReviewComment) return;
    if (shiftKey && anchorLine !== null) {
      setEndLine(lineNum);
      return;
    }
    if (anchorLine === lineNum && endLine === lineNum) {
      setAnchorLine(null);
      setEndLine(null);
      setDraftComment("");
      return;
    }
    setAnchorLine(lineNum);
    setEndLine(lineNum);
  };

  const handleAttach = () => {
    if (!onAddReviewComment || selectionStart === null || selectionEnd === null) return;
    const text = draftComment.trim();
    if (!text) return;

    const selectedLines = diffLines.slice(selectionStart - 1, selectionEnd);
    const snippet = selectedLines.map((l) => l.text).join("\n");
    const firstType = selectedLines[0]?.type;
    const side = firstType === "added" ? "added" : firstType === "removed" ? "removed" : "context";

    onAddReviewComment({
      path: filePath,
      startLine: selectionStart,
      endLine: selectionEnd,
      snippet,
      comment: text,
      side,
    });
    setAnchorLine(null);
    setEndLine(null);
    setDraftComment("");
  };

  const fileComments = reviewComments.filter((c) => c.path === filePath);

  return (
    <table className="w-full border-collapse">
      <tbody>
        {diffLines.map((line, idx) => {
          const lineNum = idx + 1;
          const isAdded = line.type === "added";
          const isRemoved = line.type === "removed";
          const isSelected =
            selectionStart !== null &&
            selectionEnd !== null &&
            lineNum >= selectionStart &&
            lineNum <= selectionEnd;
          const isEditorRow = selectionEnd === lineNum;
          const lineHasComment = fileComments.some(
            (c) => lineNum >= c.startLine && lineNum <= c.endLine,
          );

          return (
            <Fragment key={`${keyPrefix}-${idx}`}>
              <tr
                className={
                  isSelected
                    ? "bg-primary/15"
                    : isAdded
                      ? "bg-emerald-500/[0.12] dark:bg-emerald-500/[0.10]"
                      : isRemoved
                        ? "bg-rose-500/[0.12] dark:bg-rose-500/[0.10]"
                        : ""
                }
              >
                <td className="border-border-subtle/40 w-11 border-r px-1.5 text-right select-none">
                  {onAddReviewComment ? (
                    <button
                      type="button"
                      onClick={(e) => handleLineClick(lineNum, e.shiftKey)}
                      title="Click to comment on line (Shift+Click for range)"
                      aria-label={`Comment on line ${lineNum}`}
                      className={`hover:text-primary inline-flex w-full items-center justify-end gap-1 font-mono text-[11px] transition-colors ${
                        isSelected || lineHasComment
                          ? "text-primary font-bold"
                          : "text-muted-foreground/70"
                      }`}
                    >
                      {lineHasComment && (
                        <span
                          className="bg-primary inline-block h-1.5 w-1.5 rounded-full"
                          aria-hidden="true"
                        />
                      )}
                      <span>{lineNum}</span>
                    </button>
                  ) : (
                    <span className="text-muted-foreground/70">{lineNum}</span>
                  )}
                </td>
                <td
                  className={`w-5 px-1.5 text-center font-semibold select-none ${
                    isAdded
                      ? "text-emerald-700 dark:text-emerald-400"
                      : isRemoved
                        ? "text-rose-700 dark:text-rose-400"
                        : "text-muted-foreground/50"
                  }`}
                >
                  {line.type === "unchanged" ? " " : isAdded ? "+" : "-"}
                </td>
                <td
                  className={`px-3 ${
                    lineWrap ? "break-words whitespace-pre-wrap" : "whitespace-pre"
                  }`}
                >
                  {line.text ? renderLine(line.text) : " "}
                </td>
              </tr>

              {isEditorRow && onAddReviewComment && selectionStart !== null && (
                <tr className="bg-surface-1/90 border-glass-border border-y">
                  <td colSpan={3} className="p-2.5">
                    <div
                      data-testid="inline-review-comment-box"
                      className="border-primary/30 bg-background/85 rounded-xl border p-2.5 shadow-md"
                    >
                      <div className="mb-1.5 flex items-center justify-between text-[11px]">
                        <span className="text-primary flex items-center gap-1.5 font-semibold">
                          <MessageSquarePlus size={12} />
                          Review comment on {filePath}:
                          {selectionStart === selectionEnd
                            ? `L${selectionStart}`
                            : `L${selectionStart}-L${selectionEnd}`}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setAnchorLine(null);
                            setEndLine(null);
                            setDraftComment("");
                          }}
                          aria-label="Cancel review comment"
                          className="text-muted-foreground hover:text-foreground rounded p-0.5"
                        >
                          <X size={12} />
                        </button>
                      </div>
                      <textarea
                        rows={2}
                        value={draftComment}
                        onChange={(e) => setDraftComment(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                            e.preventDefault();
                            handleAttach();
                          }
                        }}
                        placeholder="Write a review comment for DeepSpace... (Ctrl/Cmd+Enter to attach)"
                        className="border-glass-border bg-background text-foreground focus:border-primary/50 w-full rounded-lg border p-2 font-sans text-xs outline-none"
                      />
                      <div className="mt-2 flex justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setAnchorLine(null);
                            setEndLine(null);
                            setDraftComment("");
                          }}
                          className="border-glass-border text-muted-foreground hover:text-foreground rounded-lg border px-2.5 py-1 text-[11px] font-medium"
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          disabled={!draftComment.trim()}
                          onClick={handleAttach}
                          className="bg-primary text-primary-foreground rounded-lg px-3 py-1 text-[11px] font-semibold disabled:opacity-50"
                        >
                          Attach to Composer
                        </button>
                      </div>
                    </div>
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}
