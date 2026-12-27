"use client";

import { memo, useEffect, useId, useMemo, useState, type ReactNode } from "react";
import {
  Check,
  ChevronDown,
  Copy,
  Download,
  ExternalLink,
  FileCode,
  GitBranch,
} from "lucide-react";
import type { Components } from "react-markdown";
import ReactMarkdown from "react-markdown";
import { BlockMath } from "react-katex";
import remarkGfm from "remark-gfm";

import {
  normalizeMarkdown,
  normalizeThinkingDisplay,
  splitIncrementalMarkdownBlocks,
} from "../../_lib/modules/markdown";
import { isMermaidErrorSvg } from "../../../query/_lib/mermaid";
import CodeBlock, { sanitizeMermaidSyntax } from "../../../query/_components/blocks/CodeBlock";
import AdaptiveMarkdownTable from "../../../_components/AdaptiveMarkdownTable";
import DeepSpaceChartBlock from "../visuals/DeepSpaceChartBlock";
import GraphBlock from "../../../query/_components/blocks/GraphBlock";
import GalleryBlock, {
  parseGalleryPayload,
  type GalleryAssetRef,
  type GalleryAssetRetention,
} from "../../../query/_components/blocks/GalleryBlock";
import VisualBlockExport from "../visuals/VisualBlockExport";
import {
  parseSharedWidgetPayload,
  SharedRichWidgetCard,
} from "@/app/components/ui/data-display/RichWidgetCards";
import { parseVisualChart } from "../../../query/_lib/chart-parser";
import {
  inferVisualFenceKind,
  normalizePersistedRichContent,
  unwrapPersistedVisualFence,
} from "../../../query/_lib/visual-fences";
import type {
  AgentStep,
  DeepSpacePreviewRequest,
  StreamChartBlock,
  StreamCardBlock,
  StreamDiagramBlock,
  StreamGalleryBlock,
  StructuredBlock,
  TimelineStep,
} from "../../_lib/streaming/deepspace-stream";
import { exportDiagramPdf, exportDiagramPng, exportDiagramSvg } from "@/lib/export/client-export";
import { useTheme } from "../../../../context/ThemeContext";

import { RichInfoCard } from "../visuals/DeepSpaceRichContent";
import DeepSpaceSourcesPanel, { extractDeepSpaceSources } from "../panels/DeepSpaceSourcesPanel";

export const MERMAID_EXPORT_ITEM_CLASS =
  "text-foreground rounded-lg px-3 py-2 text-left text-xs transition-colors duration-150 enabled:hover:bg-primary/10 enabled:hover:text-primary focus-visible:bg-primary/10 focus-visible:text-primary focus-visible:ring-2 focus-visible:ring-primary/30 focus-visible:outline-none motion-reduce:transition-none disabled:cursor-not-allowed disabled:opacity-40";

export function DeepSpaceTableHeader({
  children,
  surface = false,
}: {
  children?: ReactNode;
  surface?: boolean;
}) {
  return (
    <th
      className={`border-b px-4 py-3 text-xs uppercase ${surface ? "border-border bg-muted/50" : "border-teal-600/20 bg-emerald-50/75 text-emerald-950 dark:border-white/10 dark:bg-white/5 dark:text-slate-100"}`}
    >
      {children}
    </th>
  );
}
DeepSpaceTableHeader.displayName = "th";

export function DeepSpaceTableCell({
  children,
  surface = false,
}: {
  children?: ReactNode;
  surface?: boolean;
}) {
  return (
    <td
      className={`border-b px-4 py-3 text-sm ${surface ? "border-border text-foreground/80" : "dark:text-foreground/80 border-slate-200/80 text-slate-700 dark:border-white/5"}`}
    >
      {children}
    </td>
  );
}
DeepSpaceTableCell.displayName = "td";

export function parseCssColorLuminance(raw: string | null | undefined): number | null {
  if (!raw) return null;
  const value = raw.trim().toLowerCase();
  if (!value || value === "none" || value === "transparent") return null;
  let r: number;
  let g: number;
  let b: number;
  const hexMatch = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(value);
  if (hexMatch) {
    const hex = hexMatch[1];
    if (hex.length === 3) {
      r = parseInt(hex[0] + hex[0], 16);
      g = parseInt(hex[1] + hex[1], 16);
      b = parseInt(hex[2] + hex[2], 16);
    } else {
      r = parseInt(hex.slice(0, 2), 16);
      g = parseInt(hex.slice(2, 4), 16);
      b = parseInt(hex.slice(4, 6), 16);
    }
  } else {
    const rgbMatch = /^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})/.exec(value);
    if (!rgbMatch) return null;
    r = Number(rgbMatch[1]);
    g = Number(rgbMatch[2]);
    b = Number(rgbMatch[3]);
  }
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255;
}

export function readFillColor(element: Element): string | null {
  const styleAttr = element.getAttribute("style") || "";
  const styleMatch = /(?:^|;)\s*fill\s*:\s*([^;]+)/i.exec(styleAttr);
  if (styleMatch?.[1]) return styleMatch[1].replace(/!important/gi, "").trim();
  return element.getAttribute("fill");
}

export function ensureDarkMermaidNodeContrast(svg: string): string {
  if (typeof DOMParser === "undefined" || !svg.includes("<svg")) return svg;
  try {
    const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
    if (doc.querySelector("parsererror")) return svg;
    const groups = doc.querySelectorAll("g.node, g.cluster");
    for (const group of groups) {
      const shape = group.querySelector(
        ":scope > rect, :scope > polygon, :scope > path, :scope > circle, :scope > ellipse, :scope > g.basic > rect, :scope > g.basic > polygon, :scope > g.basic > path",
      );
      if (!shape) continue;
      const luminance = parseCssColorLuminance(readFillColor(shape));
      if (luminance === null || luminance <= 0.55) continue;

      const labelScope = group.classList.contains("cluster")
        ? group.querySelector(":scope > g.cluster-label")
        : group;
      if (!labelScope) continue;
      const textElements = labelScope.querySelectorAll("text, tspan");
      for (const textEl of textElements) {
        const existingStyle = textEl.getAttribute("style") || "";
        const cleanedStyle = existingStyle
          .replace(/(?:^|;)\s*(?:fill|color)\s*:[^;]*/gi, "")
          .replace(/^;|;$/g, "")
          .trim();
        textEl.setAttribute(
          "style",
          `${cleanedStyle ? `${cleanedStyle}; ` : ""}fill: #0f172a !important; color: #0f172a !important;`,
        );
        textEl.setAttribute("fill", "#0f172a");
      }
    }
    return new XMLSerializer().serializeToString(doc.documentElement);
  } catch {
    return svg;
  }
}

export function isCardTone(value: unknown): value is NonNullable<StreamCardBlock["tone"]> {
  return (
    value === "info" ||
    value === "success" ||
    value === "warning" ||
    value === "error" ||
    value === "neutral"
  );
}

export function normalizeCardTone(value: unknown): NonNullable<StreamCardBlock["tone"]> {
  const normalized = typeof value === "string" ? value.trim().toLowerCase() : "";
  if (isCardTone(normalized)) return normalized;
  if (normalized === "positive") return "success";
  if (normalized === "caution") return "warning";
  if (normalized === "negative" || normalized === "critical") return "error";
  if (normalized === "informational") return "info";
  return "neutral";
}

export function isCardAction(
  value: unknown,
): value is NonNullable<StreamCardBlock["actions"]>[number]["action"] {
  return value === "open" || value === "copy" || value === "download";
}

export function readChartEquation(source: string): string | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    return typeof payload.equation === "string" && payload.equation.trim()
      ? payload.equation.trim()
      : null;
  } catch {
    return null;
  }
}

export function readPersistedBlockId(source: string): string | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    return typeof payload.id === "string" && payload.id.trim() ? payload.id : null;
  } catch {
    return null;
  }
}

export function inferLanguageFromPath(path: string): string {
  const ext = path.split(".").pop()?.toLowerCase() ?? "";
  const map: Record<string, string> = {
    py: "python",
    ts: "typescript",
    tsx: "tsx",
    js: "javascript",
    jsx: "jsx",
    html: "html",
    htm: "html",
    css: "css",
    json: "json",
    md: "markdown",
    sql: "sql",
    sh: "bash",
    yml: "yaml",
    yaml: "yaml",
    xml: "xml",
  };
  return map[ext] ?? (ext || "text");
}

export function defaultFilenameForLanguage(language: string): string {
  const map: Record<string, string> = {
    typescript: "snippet.ts",
    ts: "snippet.ts",
    tsx: "component.tsx",
    javascript: "snippet.js",
    js: "snippet.js",
    jsx: "component.jsx",
    python: "script.py",
    py: "script.py",
    html: "preview.html",
    css: "styles.css",
    json: "data.json",
    sql: "query.sql",
    bash: "script.sh",
    sh: "script.sh",
    xml: "document.xml",
    diff: "changes.diff",
    patch: "changes.patch",
    yaml: "config.yml",
  };
  return map[language.toLowerCase()] ?? `snippet.${language || "txt"}`;
}

export function extractCodeBlockFilename(_language: string, value: string): string | null {
  const firstLine = value.split("\n")[0]?.trim() ?? "";
  const commentFile = firstLine.match(
    /^(?:\/\/|#|\/\*|<!--)\s*([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8})\b/,
  );
  if (commentFile?.[1]) {
    return commentFile[1].split(/[\\/]/).pop() ?? commentFile[1];
  }
  return null;
}

export function parseXmlFileToolCall(raw: string): {
  path: string;
  basename: string;
  language: string;
  content: string;
  diffStats: NonNullable<AgentStep["diffStats"]>;
} | null {
  if (
    !/<tool_call/i.test(raw) ||
    !/<function\s*=\s*(?:write|fs_write|write_file|edit|fs_edit|edit_file)\b/i.test(raw)
  ) {
    return null;
  }
  const pathMatch = raw.match(
    /<parameter\s*=\s*(?:path|file_path)\b[^>]*>([\s\S]*?)<\/parameter>/i,
  );
  const path = pathMatch?.[1]?.trim() ?? "";
  if (!path) return null;
  const contentMatch = raw.match(
    /<parameter\s*=\s*(?:content|new_string)\b[^>]*>([\s\S]*?)(?:<\/parameter>|$)/i,
  );
  const oldMatch = raw.match(/<parameter\s*=\s*old_string\b[^>]*>([\s\S]*?)<\/parameter>/i);
  const content = (contentMatch?.[1] ?? "").replace(/^\r?\n/, "").replace(/\r?\n$/, "");
  const oldText = (oldMatch?.[1] ?? "").replace(/^\r?\n/, "").replace(/\r?\n$/, "");
  const basename = path.split(/[\\/]/).filter(Boolean).at(-1) ?? path;
  const addedLines = content ? content.split("\n") : [];
  const removedLines = oldText ? oldText.split("\n") : [];
  return {
    path,
    basename,
    language: inferLanguageFromPath(basename),
    content,
    diffStats: {
      path,
      additions: addedLines.length,
      deletions: removedLines.length,
      diffLines: [
        ...removedLines.map((text) => ({ type: "removed" as const, text })),
        ...addedLines.map((text) => ({ type: "added" as const, text })),
      ],
    },
  };
}

export function SidePanelArtifactPill({
  icon,
  title,
  subtitle,
  additions,
  deletions,
  streaming,
  testId,
  onClick,
}: {
  icon: "file" | "preview";
  title: string;
  subtitle?: string;
  additions?: number;
  deletions?: number;
  streaming?: boolean;
  testId: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      data-testid={testId}
      className="my-2 flex w-full cursor-pointer items-center justify-between gap-3 rounded-xl border border-teal-700/25 bg-gradient-to-r from-white via-teal-50/55 to-cyan-50/75 px-3.5 py-2 text-left font-mono text-[12px] text-slate-900 shadow-xs transition hover:border-teal-600/45 hover:bg-teal-50/90 focus-visible:ring-2 focus-visible:ring-teal-500/40 focus-visible:outline-none dark:border-white/10 dark:bg-[#141514] dark:bg-none dark:text-slate-100 dark:shadow-none dark:hover:border-cyan-400/35 dark:hover:bg-white/[0.04]"
    >
      <span className="flex min-w-0 items-center gap-2.5">
        {icon === "file" ? (
          <FileCode size={14} className="shrink-0 text-teal-700 dark:text-cyan-300/80" />
        ) : (
          <GitBranch size={14} className="shrink-0 text-violet-700 dark:text-violet-300/85" />
        )}
        <span className="truncate font-semibold text-slate-900 dark:font-medium dark:text-slate-100">
          {title}
        </span>
        {subtitle ? (
          <span className="shrink-0 rounded border border-teal-700/15 bg-teal-600/10 px-1.5 py-0.5 text-[10px] font-medium text-teal-900 dark:border-transparent dark:bg-white/[0.06] dark:text-slate-400">
            {subtitle}
          </span>
        ) : null}
      </span>
      <span className="flex shrink-0 items-center gap-2 text-[11px] font-semibold tabular-nums">
        {streaming ? (
          <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-teal-600 dark:bg-cyan-400" />
        ) : null}
        {typeof additions === "number" && typeof deletions === "number" ? (
          <>
            <span className="text-emerald-700 dark:text-emerald-400">+{additions}</span>
            <span className="text-rose-700 dark:text-rose-400">-{deletions}</span>
          </>
        ) : (
          <span className="inline-flex items-center gap-1 text-teal-800 dark:text-slate-400">
            Preview
            <ExternalLink size={11} />
          </span>
        )}
      </span>
    </button>
  );
}

export function readPersistedBlockMetadata(
  source: string,
): Pick<StreamChartBlock, "block_id" | "revision" | "schema_version"> {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    return {
      block_id:
        typeof payload.block_id === "string"
          ? payload.block_id
          : typeof payload.id === "string"
            ? payload.id
            : undefined,
      revision:
        typeof payload.revision === "number" && Number.isInteger(payload.revision)
          ? Math.max(0, payload.revision)
          : undefined,
      schema_version:
        typeof payload.schema_version === "number" && Number.isInteger(payload.schema_version)
          ? Math.max(1, payload.schema_version)
          : undefined,
    };
  } catch {
    return {};
  }
}

export function stableBlockId(prefix: string, source: string): string {
  let hash = 0;
  for (let index = 0; index < source.length; index += 1) {
    hash = (hash * 31 + source.charCodeAt(index)) | 0;
  }
  return `${prefix}-${Math.abs(hash).toString(36)}`;
}
