export interface LineReviewComment {
  id: string;
  path: string;
  startLine: number;
  endLine: number;
  snippet: string;
  comment: string;
  side?: "added" | "removed" | "context";
}

export function formatLineRangeLabel(startLine: number, endLine: number): string {
  return startLine === endLine ? `L${startLine}` : `L${startLine}-L${endLine}`;
}

export function formatReviewCommentsPrompt(
  comments: LineReviewComment[],
  userMessage: string,
): string {
  const trimmedMsg = userMessage.trim();
  if (comments.length === 0) return userMessage;

  const blocks = comments.map((c, idx) => {
    const range = formatLineRangeLabel(c.startLine, c.endLine);
    const snippetBlock = c.snippet.trim() ? `\n\`\`\`\n${c.snippet.trimEnd()}\n\`\`\`` : "";
    return `${idx + 1}. **${c.path}:${range}** — ${c.comment.trim()}${snippetBlock}`;
  });

  const header = `Please address the following inline code review ${comments.length === 1 ? "comment" : "comments"}:\n\n${blocks.join("\n\n")}`;
  return trimmedMsg ? `${header}\n\n${trimmedMsg}` : header;
}
