import type { AgentStep } from "../streaming/deepspace-stream";
import { upsertAgentStep } from "./history-normalization";

export interface DiffLine {
  type: "added" | "removed" | "unchanged";
  text: string;
}

export function computeLineDiff(oldText: string, newText: string) {
  const oldLines = oldText ? oldText.split("\n") : [];
  const newLines = newText ? newText.split("\n") : [];

  let commonPrefixCount = 0;
  while (
    commonPrefixCount < oldLines.length &&
    commonPrefixCount < newLines.length &&
    oldLines[commonPrefixCount] === newLines[commonPrefixCount]
  ) {
    commonPrefixCount++;
  }

  let commonSuffixCount = 0;
  while (
    commonSuffixCount < oldLines.length - commonPrefixCount &&
    commonSuffixCount < newLines.length - commonPrefixCount &&
    oldLines[oldLines.length - 1 - commonSuffixCount] ===
      newLines[newLines.length - 1 - commonSuffixCount]
  ) {
    commonSuffixCount++;
  }

  const prefixLines = oldLines.slice(0, commonPrefixCount);
  const suffixLines = oldLines.slice(oldLines.length - commonSuffixCount);

  const middleOld = oldLines.slice(commonPrefixCount, oldLines.length - commonSuffixCount);
  const middleNew = newLines.slice(commonPrefixCount, newLines.length - commonSuffixCount);

  const dp: number[][] = Array.from({ length: middleOld.length + 1 }, () =>
    new Array(middleNew.length + 1).fill(0),
  );

  for (let i = 1; i <= middleOld.length; i++) {
    for (let j = 1; j <= middleNew.length; j++) {
      if (middleOld[i - 1] === middleNew[j - 1]) {
        dp[i][j] = dp[i - 1][j - 1] + 1;
      } else {
        dp[i][j] = Math.max(dp[i - 1][j], dp[i][j - 1]);
      }
    }
  }

  const middleDiff: DiffLine[] = [];
  let i = middleOld.length;
  let j = middleNew.length;
  let additions = 0;
  let deletions = 0;

  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && middleOld[i - 1] === middleNew[j - 1]) {
      middleDiff.unshift({ type: "unchanged", text: middleOld[i - 1] });
      i--;
      j--;
    } else if (j > 0 && (i === 0 || dp[i][j - 1] >= dp[i - 1][j])) {
      middleDiff.unshift({ type: "added", text: middleNew[j - 1] });
      additions++;
      j--;
    } else {
      middleDiff.unshift({ type: "removed", text: middleOld[i - 1] });
      deletions++;
      i--;
    }
  }

  const diffLines: DiffLine[] = [
    ...prefixLines.map((line) => ({ type: "unchanged" as const, text: line })),
    ...middleDiff,
    ...suffixLines.map((line) => ({ type: "unchanged" as const, text: line })),
  ];

  return { additions, deletions, diffLines };
}

export function extractPartialJsonStringField(
  rawJson: string,
  fieldName: string,
): string | undefined {
  if (!rawJson) return undefined;
  const escapedField = fieldName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = rawJson.match(new RegExp(`"${escapedField}"\\s*:\\s*"`, "m"));
  if (!match || match.index === undefined) return undefined;
  let idx = match.index + match[0].length;
  let result = "";
  while (idx < rawJson.length) {
    const ch = rawJson[idx]!;
    if (ch === '"') break;
    if (ch === "\\") {
      const next = rawJson[idx + 1];
      if (next === undefined) break;
      if (next === "n") result += "\n";
      else if (next === "r") result += "\r";
      else if (next === "t") result += "\t";
      else if (next === '"' || next === "\\" || next === "/") result += next;
      else result += next;
      idx += 2;
      continue;
    }
    result += ch;
    idx += 1;
  }
  return result;
}

export function deriveStreamingDiffStats(
  toolName: string,
  rawArgsStream: string,
  toolInput?: Record<string, unknown>,
  readFilesContents?: Record<string, string>,
): AgentStep["diffStats"] | undefined {
  const explicitPath = typeof toolInput?.path === "string" ? toolInput.path : "";
  const streamPath = extractPartialJsonStringField(rawArgsStream, "path") ?? "";
  const path = (explicitPath || streamPath).trim();
  if (!path) return undefined;

  if (isWriteDiffToolName(toolName)) {
    const content =
      typeof toolInput?.content === "string" && toolInput.content
        ? toolInput.content
        : extractPartialJsonStringField(rawArgsStream, "content");
    if (content === undefined) {
      return { path, additions: 0, deletions: 0, diffLines: [] };
    }
    const oldContent = readFilesContents?.[path] || "";
    return computeDiffStats(path, oldContent, content);
  }

  if (isEditDiffToolName(toolName)) {
    const oldString =
      typeof toolInput?.old_string === "string" && toolInput.old_string
        ? toolInput.old_string
        : (extractPartialJsonStringField(rawArgsStream, "old_string") ?? "");
    const newString =
      typeof toolInput?.new_string === "string" && toolInput.new_string
        ? toolInput.new_string
        : (extractPartialJsonStringField(rawArgsStream, "new_string") ?? "");
    if (!oldString && !newString) {
      return { path, additions: 0, deletions: 0, diffLines: [] };
    }
    const oldContent = readFilesContents?.[path] || "";
    const newContent =
      oldContent && oldString && oldContent.includes(oldString)
        ? oldContent.replace(oldString, newString)
        : newString;
    return computeDiffStats(path, oldContent || oldString, newContent);
  }

  return undefined;
}

export function computeDiffStats(
  path: string,
  oldContent: string,
  newContent: string,
): AgentStep["diffStats"] {
  const diffResult = computeLineDiff(oldContent, newContent);
  return {
    path,
    additions: diffResult.additions,
    deletions: diffResult.deletions,
    diffLines: diffResult.diffLines,
  };
}

export function parseServerDiff(
  data: Record<string, unknown>,
  path: string,
): AgentStep["diffStats"] | undefined {
  let rawDiff = data["diff"];
  if (!(rawDiff && typeof rawDiff === "object")) {
    const rawOutput =
      typeof data["output"] === "string"
        ? data["output"]
        : typeof data["toolOutput"] === "string"
          ? data["toolOutput"]
          : "";
    if (rawOutput.trim().startsWith("{")) {
      try {
        const parsed = JSON.parse(rawOutput) as Record<string, unknown>;
        if (parsed && typeof parsed.diff === "object" && parsed.diff !== null) {
          rawDiff = parsed.diff;
        }
      } catch {
        // Ignore malformed or truncated JSON tool outputs.
      }
    }
  }
  if (!(rawDiff && typeof rawDiff === "object")) return undefined;
  const diff = rawDiff as Record<string, unknown>;
  const lines = Array.isArray(diff["lines"]) ? diff["lines"] : undefined;
  if (!lines) return undefined;
  const diffPath = typeof diff["path"] === "string" && diff["path"].trim() ? diff["path"] : path;
  return {
    path: diffPath,
    additions: typeof diff["additions"] === "number" ? (diff["additions"] as number) : 0,
    deletions: typeof diff["deletions"] === "number" ? (diff["deletions"] as number) : 0,
    diffLines: lines.map((line) => {
      if (line && typeof line === "object") {
        const l = line as Record<string, unknown>;
        return {
          type: (l["type"] ?? "unchanged") as "added" | "removed" | "unchanged",
          text: typeof l["text"] === "string" ? (l["text"] as string) : "",
        };
      }
      return { type: "unchanged" as const, text: "" };
    }),
  };
}

export function isWriteDiffToolName(toolName: string): boolean {
  return (
    toolName === "write" ||
    toolName === "fs_write" ||
    toolName === "write_file" ||
    toolName === "file_write"
  );
}

export function isEditDiffToolName(toolName: string): boolean {
  return (
    toolName === "edit" ||
    toolName === "fs_edit" ||
    toolName === "fs_str_replace" ||
    toolName === "edit_file" ||
    toolName === "file_edit"
  );
}

export function deriveDiffStatsForTool(
  toolName: string,
  toolInput: Record<string, unknown>,
  data: Record<string, unknown>,
  path: string,
  readFilesContents?: Record<string, string>,
): AgentStep["diffStats"] | undefined {
  const fromServer = parseServerDiff(data, path);
  if (fromServer) return fromServer;
  if (!path) return undefined;
  if (isWriteDiffToolName(toolName)) {
    const newContent = typeof toolInput.content === "string" ? toolInput.content : "";
    const oldContent = readFilesContents?.[path] || "";
    if (!newContent && !oldContent) return undefined;
    return computeDiffStats(path, oldContent, newContent);
  }
  if (isEditDiffToolName(toolName)) {
    const oldString = typeof toolInput.old_string === "string" ? toolInput.old_string : "";
    const newString =
      typeof toolInput.new_string === "string"
        ? toolInput.new_string
        : typeof toolInput.content === "string"
          ? toolInput.content
          : "";
    const oldContent = readFilesContents?.[path] || "";
    if (!oldContent && !oldString && !newString) return undefined;
    const newContent =
      oldContent && oldString && oldContent.includes(oldString)
        ? oldContent.replace(oldString, newString)
        : newString;
    if (readFilesContents && newContent) {
      readFilesContents[path] = newContent;
    }
    return computeDiffStats(path, oldContent || oldString, newContent);
  }
  return undefined;
}

export function compactAgentSteps(rawSteps: AgentStep[]): AgentStep[] {
  return rawSteps.reduce<AgentStep[]>((acc, step) => upsertAgentStep(acc, step), []);
}
