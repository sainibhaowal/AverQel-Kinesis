"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  Copy,
  Check,
  Eye,
  AlertTriangle,
  Move,
  ZoomIn,
  ZoomOut,
  LocateFixed,
  Download,
  ChevronDown,
  GitBranch,
} from "lucide-react";

import {
  exportDiagramPdf,
  exportDiagramPng,
  exportDiagramSvg,
  safeExportName,
} from "@/lib/export/client-export";

import { isMermaidErrorSvg } from "../../_lib/mermaid";

export interface CodeBlockProps {
  language?: string;
  value: string;
  incomplete?: boolean;
  enableRichPreview?: boolean;
  answerStreaming?: boolean;
  defaultPreviewOpen?: boolean;
  title?: string | null;
  description?: string | null;
  autoHeight?: boolean;
}

export type CodeFileDescriptor = {
  extension: string;
  mimeType: string;
  baseName: string;
};

export type CodeTokenType =
  | "plain"
  | "comment"
  | "string"
  | "number"
  | "keyword"
  | "function"
  | "property"
  | "operator"
  | "punctuation"
  | "bracket";

export type CodeToken = {
  value: string;
  type: CodeTokenType;
  bracketDepth?: number;
};

export type CodeBlockVariant = "plain" | "mermaid" | "preview";

export const COLLAPSED_BODY_MIN_HEIGHT = 260;
export const COLLAPSED_BODY_MAX_HEIGHT = 560;
export const COLLAPSED_MERMAID_MAX_HEIGHT = 640;
export const MERMAID_EXPORT_ITEM_CLASS =
  "text-foreground rounded-md px-3 py-2 text-left text-xs transition-colors duration-150 enabled:hover:bg-primary/10 enabled:hover:text-primary focus-visible:bg-primary/10 focus-visible:text-primary focus-visible:ring-2 focus-visible:ring-primary/30 focus-visible:outline-none motion-reduce:transition-none disabled:cursor-not-allowed disabled:opacity-40";

export const BRACKET_PALETTE = [
  "var(--code-bracket-0, hsl(243, 75%, 70%))",
  "var(--code-bracket-1, hsl(270, 95%, 70%))",
  "var(--code-bracket-2, hsl(210, 100%, 70%))",
  "var(--code-bracket-3, hsl(180, 100%, 70%))",
  "var(--code-bracket-4, hsl(330, 100%, 70%))",
  "var(--code-bracket-5, hsl(20, 100%, 70%))",
] as const;

export const DEFAULT_TOKEN_STYLES: Record<CodeTokenType, string> = {
  plain: "var(--code-token-plain, #e2e8f0)",
  comment: "var(--code-token-comment, #64748b)",
  string: "var(--code-token-string, hsl(142, 70%, 70%))",
  number: "var(--code-token-number, hsl(330, 90%, 70%))",
  keyword: "var(--code-token-keyword, hsl(243, 90%, 75%))",
  function: "var(--code-token-function, hsl(45, 90%, 70%))",
  property: "var(--code-token-property, hsl(270, 90%, 75%))",
  operator: "var(--code-token-operator, hsl(0, 90%, 75%))",
  punctuation: "var(--code-token-punctuation, #94a3b8)",
  bracket: "var(--code-token-bracket, #e2e8f0)",
};

export const JS_TS_KEYWORDS = new Set([
  "as",
  "async",
  "await",
  "break",
  "case",
  "catch",
  "class",
  "const",
  "continue",
  "default",
  "delete",
  "do",
  "else",
  "enum",
  "export",
  "extends",
  "false",
  "finally",
  "for",
  "from",
  "function",
  "if",
  "implements",
  "import",
  "in",
  "instanceof",
  "interface",
  "let",
  "new",
  "null",
  "of",
  "private",
  "protected",
  "public",
  "return",
  "static",
  "super",
  "switch",
  "this",
  "throw",
  "true",
  "try",
  "type",
  "typeof",
  "undefined",
  "var",
  "void",
  "while",
  "with",
  "yield",
]);

export const PYTHON_KEYWORDS = new Set([
  "and",
  "as",
  "assert",
  "async",
  "await",
  "break",
  "class",
  "continue",
  "def",
  "del",
  "elif",
  "else",
  "except",
  "False",
  "finally",
  "for",
  "from",
  "global",
  "if",
  "import",
  "in",
  "is",
  "lambda",
  "None",
  "nonlocal",
  "not",
  "or",
  "pass",
  "raise",
  "return",
  "True",
  "try",
  "while",
  "with",
  "yield",
]);

export const SQL_KEYWORDS = new Set([
  "add",
  "alter",
  "and",
  "as",
  "asc",
  "by",
  "case",
  "create",
  "delete",
  "desc",
  "distinct",
  "drop",
  "else",
  "end",
  "from",
  "group",
  "having",
  "in",
  "inner",
  "insert",
  "into",
  "join",
  "left",
  "limit",
  "not",
  "null",
  "on",
  "or",
  "order",
  "outer",
  "right",
  "select",
  "set",
  "table",
  "then",
  "union",
  "update",
  "values",
  "when",
  "where",
]);

export const BASH_KEYWORDS = new Set([
  "case",
  "do",
  "done",
  "elif",
  "else",
  "esac",
  "export",
  "fi",
  "for",
  "function",
  "if",
  "in",
  "local",
  "readonly",
  "return",
  "select",
  "then",
  "time",
  "until",
  "while",
]);

export const CSS_KEYWORDS = new Set([
  "@media",
  "@keyframes",
  "@supports",
  "@layer",
  "@import",
  "@font-face",
  "from",
  "to",
]);

export const JSON_KEYWORDS = new Set(["true", "false", "null"]);

export function getKeywordSet(language: string): Set<string> {
  switch (language) {
    case "javascript":
    case "js":
    case "typescript":
    case "ts":
    case "jsx":
    case "tsx":
      return JS_TS_KEYWORDS;
    case "python":
    case "py":
      return PYTHON_KEYWORDS;
    case "sql":
      return SQL_KEYWORDS;
    case "bash":
    case "sh":
      return BASH_KEYWORDS;
    case "css":
      return CSS_KEYWORDS;
    case "json":
      return JSON_KEYWORDS;
    default:
      return new Set();
  }
}

export function isIdentifierStart(char: string): boolean {
  return /[A-Za-z_$@]/.test(char);
}

export function isIdentifierPart(char: string): boolean {
  return /[A-Za-z0-9_$.-]/.test(char);
}

export function isNumberStart(value: string, index: number): boolean {
  const char = value[index] ?? "";
  if (!/[0-9]/.test(char)) {
    return false;
  }
  const prev = value[index - 1] ?? "";
  return !/[A-Za-z0-9_$]/.test(prev);
}

export function isFunctionNameToken(
  source: string,
  start: number,
  end: number,
  language: string,
  previousSignificantToken: CodeToken | null,
): boolean {
  const identifier = source.slice(start, end);
  const after = source.slice(end);
  const before = source.slice(0, start);
  const nextNonSpace = after.match(/^\s*([(<])/);
  const previousWord = before.match(/([A-Za-z_][\w$-]*)\s*$/)?.[1] ?? "";
  const languageIsPython = language === "python" || language === "py";

  if (previousWord === "function" || previousWord === "def" || previousWord === "class") {
    return true;
  }
  if (previousSignificantToken?.type === "property") {
    return false;
  }
  if (nextNonSpace?.[1] === "(") {
    return true;
  }
  if (languageIsPython && nextNonSpace?.[1] === "(") {
    return true;
  }
  return identifier[0] === identifier[0]?.toUpperCase() && nextNonSpace?.[1] === "(";
}

export function tokenizeCode(value: string, language: string): CodeToken[] {
  const tokens: CodeToken[] = [];
  const keywords = getKeywordSet(language);
  let index = 0;
  let bracketDepth = 0;
  let previousSignificantToken: CodeToken | null = null;
  let previousSignificantValue = "";

  const pushToken = (token: CodeToken) => {
    tokens.push(token);
    if (token.type !== "plain" || token.value.trim()) {
      previousSignificantToken = token.value.trim() ? token : previousSignificantToken;
      if (token.value.trim()) {
        previousSignificantValue = token.value.trim();
      }
    }
  };

  while (index < value.length) {
    const char = value[index] ?? "";
    const next = value[index + 1] ?? "";

    if (char === "\n") {
      tokens.push({ value: "\n", type: "plain" });
      index += 1;
      continue;
    }

    if (/\s/.test(char)) {
      let end = index + 1;
      while (end < value.length && /\s/.test(value[end] ?? "") && value[end] !== "\n") {
        end += 1;
      }
      tokens.push({ value: value.slice(index, end), type: "plain" });
      index = end;
      continue;
    }

    if (char === "<" && value.slice(index, index + 4) === "<!--") {
      const closeComment = value.indexOf("-->", index + 4);
      const end = closeComment === -1 ? value.length : closeComment + 3;
      pushToken({ value: value.slice(index, end), type: "comment" });
      index = end;
      continue;
    }

    if (
      (char === "/" && next === "/") ||
      (char === "#" && !(language === "css" && value.slice(index).startsWith("#")))
    ) {
      let end = index + 1;
      while (end < value.length && value[end] !== "\n") {
        end += 1;
      }
      pushToken({ value: value.slice(index, end), type: "comment" });
      index = end;
      continue;
    }

    if (char === "/" && next === "*") {
      let end = index + 2;
      while (end < value.length && !(value[end] === "*" && value[end + 1] === "/")) {
        end += 1;
      }
      end = Math.min(value.length, end + 2);
      pushToken({ value: value.slice(index, end), type: "comment" });
      index = end;
      continue;
    }

    if (char === "'" || char === '"' || char === "`") {
      const quote = char;
      let end = index + 1;
      let escaped = false;
      while (end < value.length) {
        const current = value[end] ?? "";
        if (escaped) {
          escaped = false;
          end += 1;
          continue;
        }
        if (current === "\\") {
          escaped = true;
          end += 1;
          continue;
        }
        if (current === quote) {
          end += 1;
          break;
        }
        end += 1;
      }
      pushToken({ value: value.slice(index, end), type: "string" });
      index = end;
      continue;
    }

    if (isNumberStart(value, index)) {
      let end = index + 1;
      while (end < value.length && /[0-9._xXa-fA-F]/.test(value[end] ?? "")) {
        end += 1;
      }
      pushToken({ value: value.slice(index, end), type: "number" });
      index = end;
      continue;
    }

    if ("([{".includes(char)) {
      pushToken({
        value: char,
        type: "bracket",
        bracketDepth: bracketDepth++,
      });
      index += 1;
      continue;
    }

    if (")]}".includes(char)) {
      bracketDepth = Math.max(0, bracketDepth - 1);
      pushToken({
        value: char,
        type: "bracket",
        bracketDepth,
      });
      index += 1;
      continue;
    }

    if (isIdentifierStart(char)) {
      let end = index + 1;
      while (end < value.length && isIdentifierPart(value[end] ?? "")) {
        end += 1;
      }
      const identifier = value.slice(index, end);
      const normalizedIdentifier = language === "sql" ? identifier.toLowerCase() : identifier;
      const before = value[index - 1] ?? "";
      const after = value[end] ?? "";
      let type: CodeTokenType = "plain";

      if (keywords.has(normalizedIdentifier)) {
        type = "keyword";
      } else if (previousSignificantValue === "<" || previousSignificantValue === "</") {
        type = "keyword";
      } else if (after === "=" && ["xml", "html", "svg", "tsx", "jsx"].includes(language)) {
        type = "property";
      } else if (before === ".") {
        type = "property";
      } else if (after === ":") {
        type =
          language === "json" || language === "yaml" || language === "yml" ? "property" : "plain";
      } else if (isFunctionNameToken(value, index, end, language, previousSignificantToken)) {
        type = "function";
      }

      pushToken({ value: identifier, type });
      index = end;
      continue;
    }

    if (/[=+\-*/%<>!&|^~?:;,.[\]]/.test(char)) {
      let end = index + 1;
      while (end < value.length && /[=+\-*/%<>!&|^~?:]/.test(value[end] ?? "")) {
        end += 1;
      }
      pushToken({
        value: value.slice(index, end),
        type: /[;,:.]/.test(char) ? "punctuation" : "operator",
      });
      index = end;
      continue;
    }

    pushToken({ value: char, type: "plain" });
    index += 1;
  }

  return tokens;
}

export function getTokenColor(token: CodeToken): string {
  if (token.type === "bracket") {
    return (
      BRACKET_PALETTE[(token.bracketDepth ?? 0) % BRACKET_PALETTE.length] ??
      DEFAULT_TOKEN_STYLES.bracket
    );
  }
  return DEFAULT_TOKEN_STYLES[token.type] ?? DEFAULT_TOKEN_STYLES.plain;
}

/** Render syntax-highlighted tokens for a single line without wrapping block height. */
export function renderHighlightedLineTokens(line: string, language: string) {
  const tokens = tokenizeCode(line, language);
  return tokens.map((token, tokenIndex) => (
    <span
      key={`line-token-${tokenIndex}`}
      style={{ color: getTokenColor(token) }}
      className={
        token.type === "function"
          ? "font-semibold"
          : token.type === "comment"
            ? "italic"
            : undefined
      }
    >
      {token.value}
    </span>
  ));
}

export function renderHighlightedCode(value: string, language: string, compactLines = false) {
  const tokens = tokenizeCode(value, language);
  const lines: CodeToken[][] = [[]];

  for (const token of tokens) {
    if (token.value === "\n") {
      lines.push([]);
      continue;
    }
    lines[lines.length - 1]?.push(token);
  }

  return lines.map((line, lineIndex) => (
    <div
      key={`code-line-${lineIndex}`}
      className={compactLines ? "min-h-[1.35rem]" : "min-h-[1.75rem]"}
    >
      {line.length === 0 ? <span>&nbsp;</span> : null}
      {line.map((token, tokenIndex) => (
        <span
          key={`code-token-${lineIndex}-${tokenIndex}`}
          style={{ color: getTokenColor(token) }}
          className={
            token.type === "function"
              ? "font-semibold"
              : token.type === "comment"
                ? "italic"
                : undefined
          }
        >
          {token.value}
        </span>
      ))}
    </div>
  ));
}

export function getCodeBlockVariant(
  language: string,
  supportsRichPreview: boolean,
): CodeBlockVariant {
  if (language === "mermaid") {
    return "mermaid";
  }
  if (supportsRichPreview) {
    return "preview";
  }
  return "plain";
}

export function getShellClasses(variant: CodeBlockVariant) {
  switch (variant) {
    case "mermaid":
      return {
        shell:
          "my-6 overflow-hidden rounded-[1.35rem] border border-primary/20 bg-card shadow-[0_20px_60px_-34px_rgba(var(--primary),0.32)]",
        header:
          "flex flex-wrap items-center justify-between gap-3 border-b border-border/70 bg-muted/45 px-4 py-3",
        label: "text-primary text-[10px] font-semibold tracking-[0.24em] uppercase",
        button:
          "inline-flex items-center gap-1 rounded-md border border-primary/30 bg-primary/10 px-2.5 py-1.5 text-[11px] font-medium text-primary transition hover:border-primary/50 hover:bg-primary/20 disabled:cursor-not-allowed disabled:opacity-40",
        codeSurface: "overflow-auto bg-muted/20 px-4 py-4 text-sm leading-7",
      };
    case "preview":
      return {
        shell:
          "my-6 overflow-hidden rounded-[1.2rem] border border-border bg-card shadow-[0_18px_44px_-32px_rgba(15,23,42,0.18)]",
        header:
          "flex flex-wrap items-center justify-between gap-3 border-b border-border bg-muted/45 px-4 py-3",
        label: "text-muted-foreground text-[10px] font-semibold tracking-[0.22em] uppercase",
        button:
          "inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2.5 py-1.5 text-[11px] font-medium text-foreground transition hover:bg-muted hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40",
        codeSurface: "overflow-auto bg-card px-4 py-4 text-sm leading-7",
      };
    case "plain":
    default:
      return {
        shell:
          "my-6 overflow-hidden rounded-[0.95rem] border border-border bg-card shadow-[0_12px_30px_-26px_rgba(15,23,42,0.18)]",
        header:
          "flex flex-wrap items-center justify-between gap-3 border-b border-border bg-muted/45 px-4 py-3",
        label: "text-muted-foreground text-[10px] font-medium tracking-[0.18em] uppercase",
        button:
          "inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2.5 py-1.5 text-[11px] font-medium text-foreground transition hover:border-primary/40 hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40",
        codeSurface: "overflow-auto bg-card px-4 py-4 text-sm leading-7",
      };
  }
}

export function getCollapsedBodyHeightLimit(language: string): number {
  if (language === "mermaid") {
    return COLLAPSED_MERMAID_MAX_HEIGHT;
  }
  return COLLAPSED_BODY_MAX_HEIGHT;
}

export function getCodeFileDescriptor(
  language: string,
  mermaidFamily?: string,
): CodeFileDescriptor {
  switch (language) {
    case "svg":
      return { extension: "svg", mimeType: "image/svg+xml", baseName: "diagram" };
    case "html":
      return { extension: "html", mimeType: "text/html", baseName: "report" };
    case "xml":
      return { extension: "xml", mimeType: "application/xml", baseName: "document" };
    case "json":
      return { extension: "json", mimeType: "application/json", baseName: "data" };
    case "markdown":
    case "md":
      return { extension: "md", mimeType: "text/markdown", baseName: "notes" };
    case "python":
    case "py":
      return { extension: "py", mimeType: "text/x-python", baseName: "snippet" };
    case "javascript":
    case "js":
      return { extension: "js", mimeType: "text/javascript", baseName: "snippet" };
    case "typescript":
    case "ts":
      return { extension: "ts", mimeType: "text/typescript", baseName: "snippet" };
    case "jsx":
      return { extension: "jsx", mimeType: "text/javascript", baseName: "snippet" };
    case "tsx":
      return { extension: "tsx", mimeType: "text/typescript", baseName: "snippet" };
    case "css":
      return { extension: "css", mimeType: "text/css", baseName: "styles" };
    case "sql":
      return { extension: "sql", mimeType: "application/sql", baseName: "query" };
    case "yaml":
    case "yml":
      return { extension: "yaml", mimeType: "application/yaml", baseName: "config" };
    case "bash":
    case "sh":
      return { extension: "sh", mimeType: "text/x-shellscript", baseName: "script" };
    case "mermaid":
      return {
        extension: "mmd",
        mimeType: "text/plain",
        baseName: mermaidFamily === "classdiagram" ? "class-diagram" : "diagram",
      };
    case "vega":
      return { extension: "vega.json", mimeType: "application/json", baseName: "chart" };
    case "vega-lite":
      return { extension: "vl.json", mimeType: "application/json", baseName: "chart" };
    default:
      return { extension: language || "txt", mimeType: "text/plain", baseName: "snippet" };
  }
}

export function createObjectUrl(content: string, mimeType: string): string {
  return URL.createObjectURL(new Blob([content], { type: `${mimeType};charset=utf-8` }));
}

// FIX: Stable random ID — generated once per mount, never on re-render.
// Mermaid caches renders by ID. The old code used Math.random() on every
// effect run which broke the cache and leaked orphaned SVG elements into the DOM.
