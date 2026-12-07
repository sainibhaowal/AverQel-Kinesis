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
} from "../_lib/markdown";
import { isMermaidErrorSvg } from "../../query/_lib/mermaid";
import CodeBlock, { sanitizeMermaidSyntax } from "../../query/_components/CodeBlock";
import AdaptiveMarkdownTable from "../../_components/AdaptiveMarkdownTable";
import DeepSpaceChartBlock from "./DeepSpaceChartBlock";
import GraphBlock from "../../query/_components/GraphBlock";
import GalleryBlock, {
  parseGalleryPayload,
  type GalleryAssetRef,
  type GalleryAssetRetention,
} from "../../query/_components/GalleryBlock";
import VisualBlockExport from "./VisualBlockExport";
import {
  parseSharedWidgetPayload,
  SharedRichWidgetCard,
} from "@/app/components/ui/RichWidgetCards";
import { parseVisualChart } from "../../query/_lib/chart-parser";
import {
  inferVisualFenceKind,
  normalizePersistedRichContent,
  unwrapPersistedVisualFence,
} from "../../query/_lib/visual-fences";
import type {
  AgentStep,
  DeepSpacePreviewRequest,
  StreamChartBlock,
  StreamCardBlock,
  StreamDiagramBlock,
  StreamGalleryBlock,
  StructuredBlock,
  TimelineStep,
} from "../_lib/deepspace-stream";
import { exportDiagramPdf, exportDiagramPng, exportDiagramSvg } from "@/lib/client-export";
import { useTheme } from "../../../context/ThemeContext";

import { RichInfoCard } from "./DeepSpaceRichContent";
import DeepSpaceSourcesPanel, { extractDeepSpaceSources } from "./DeepSpaceSourcesPanel";

const MERMAID_EXPORT_ITEM_CLASS =
  "text-foreground rounded-lg px-3 py-2 text-left text-xs transition-colors duration-150 enabled:hover:bg-primary/10 enabled:hover:text-primary focus-visible:bg-primary/10 focus-visible:text-primary focus-visible:ring-2 focus-visible:ring-primary/30 focus-visible:outline-none motion-reduce:transition-none disabled:cursor-not-allowed disabled:opacity-40";

function DeepSpaceTableHeader({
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

function DeepSpaceTableCell({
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

function parseCssColorLuminance(raw: string | null | undefined): number | null {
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

function readFillColor(element: Element): string | null {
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

function MermaidPreview({ source }: { source: string }) {
  const id = useId().replace(/:/g, "");
  const [svg, setSvg] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const [copied, setCopied] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [exporting, setExporting] = useState<"png" | "pdf" | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const sanitizedSource = useMemo(() => sanitizeMermaidSyntax(source), [source]);
  const { theme } = useTheme();

  useEffect(() => {
    let cancelled = false;
    void import("mermaid")
      .then(async ({ default: mermaid }) => {
        const isDark = theme === "dark";
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "strict",
          suppressErrorRendering: true,
          theme: isDark ? "dark" : "default",
          // SVG text labels keep Mermaid exports self-contained and rasterizable.
          // HTML labels use foreignObject nodes that can taint PNG/PDF canvases.
          htmlLabels: false,
          fontFamily: "inherit",
          themeVariables: {
            primaryColor: isDark ? "#1e293b" : "#f8fafc",
            primaryTextColor: isDark ? "#e2e8f0" : "#0f172a",
            primaryBorderColor: isDark ? "#64748b" : "#475569",
            secondaryColor: isDark ? "#0f172a" : "#ffffff",
            tertiaryColor: isDark ? "#111827" : "#f1f5f9",
            lineColor: isDark ? "#94a3b8" : "#475569",
            nodeTextColor: isDark ? "#e2e8f0" : "#0f172a",
            mainBkg: isDark ? "#0f172a" : "#ffffff",
          },
        });
        const parsed = await mermaid.parse(sanitizedSource, { suppressErrors: true });
        if (!parsed) throw new Error("Invalid Mermaid syntax.");
        const result = await mermaid.render(`deepspace-${id}`, sanitizedSource);
        if (isMermaidErrorSvg(result.svg)) throw new Error("Invalid Mermaid syntax.");
        const renderedSvg = isDark ? ensureDarkMermaidNodeContrast(result.svg) : result.svg;
        if (!cancelled) setSvg(renderedSvg);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [id, sanitizedSource, theme]);

  const copySource = async () => {
    try {
      await navigator.clipboard.writeText(sanitizedSource);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  const downloadSource = () => {
    const url = URL.createObjectURL(
      new Blob([sanitizedSource], { type: "text/plain;charset=utf-8" }),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "diagram.mmd";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const exportDiagram = async (format: "svg" | "png" | "pdf") => {
    if (!svg) return;
    setExportError(null);
    try {
      if (format === "svg") {
        exportDiagramSvg(svg, "diagram.svg");
      } else {
        setExporting(format);
        if (format === "png") await exportDiagramPng(svg, "diagram.png");
        else await exportDiagramPdf(svg, "diagram.pdf");
      }
      setExportOpen(false);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "Diagram export failed safely.");
    } finally {
      setExporting(null);
    }
  };

  return (
    <div className="group border-border bg-surface-1 relative my-4 overflow-visible rounded-xl border p-4">
      <div className="absolute top-3 right-3 z-10 h-8 w-36 opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100">
        <button
          type="button"
          onClick={() => void copySource()}
          className="visual-block-action absolute top-0 left-0 inline-flex h-8 w-8 items-center justify-center rounded-lg"
          aria-label="Copy Mermaid source"
          title={copied ? "Copied" : "Copy Mermaid source"}
        >
          {copied ? <Check size={14} /> : <Copy size={14} />}
        </button>
        <div className="absolute top-0 right-0">
          <button
            type="button"
            onClick={() => setExportOpen((current) => !current)}
            className="visual-block-action inline-flex h-8 items-center gap-1 rounded-lg px-3 text-xs"
            aria-label="Export Mermaid diagram"
            aria-expanded={exportOpen}
          >
            <Download size={14} /> Export <ChevronDown size={13} />
          </button>
          {exportOpen ? (
            <div className="border-border bg-surface-1 absolute top-10 right-0 z-50 grid min-w-36 gap-1 rounded-xl border p-1 shadow-xl">
              <button type="button" onClick={downloadSource} className={MERMAID_EXPORT_ITEM_CLASS}>
                Mermaid (.mmd)
              </button>
              <button
                type="button"
                onClick={() => void exportDiagram("svg")}
                disabled={!svg}
                className={MERMAID_EXPORT_ITEM_CLASS}
              >
                SVG
              </button>
              <button
                type="button"
                onClick={() => void exportDiagram("png")}
                disabled={!svg || exporting !== null}
                className={MERMAID_EXPORT_ITEM_CLASS}
              >
                {exporting === "png" ? "PNG…" : "PNG"}
              </button>
              <button
                type="button"
                onClick={() => void exportDiagram("pdf")}
                disabled={!svg || exporting !== null}
                className={MERMAID_EXPORT_ITEM_CLASS}
              >
                {exporting === "pdf" ? "PDF…" : "PDF"}
              </button>
            </div>
          ) : null}
        </div>
      </div>
      <div className="overflow-x-auto">
        {svg ? (
          <div data-visual-export-source="diagram" dangerouslySetInnerHTML={{ __html: svg }} />
        ) : (
          <pre className="text-xs text-slate-800 dark:text-cyan-100">
            <code>{error ? sanitizedSource : "Rendering diagram…"}</code>
          </pre>
        )}
      </div>
      {exportError ? (
        <p
          className="mt-3 rounded-lg border border-amber-500/35 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-400/25 dark:bg-amber-400/10 dark:text-amber-100"
          role="alert"
        >
          {exportError}
        </p>
      ) : null}
    </div>
  );
}

function isAsciiDiagram(source: string): boolean {
  const lines = source.split("\n").filter((line) => line.trim());
  if (lines.length < 3) return false;
  const structuralLines = lines.filter(
    (line) => /[│┌┐└┘├┤┬┴─]/.test(line) || /^\s*(?:\+[-=+]{2,}\+|\|[-=|]{2,}\|)\s*$/.test(line),
  ).length;
  const hasFlow = lines.some(
    (line) => /(?:↓|↑|←|→|-->|<-)/.test(line) || /^\s*(?:\||v|\^)\s*$/.test(line),
  );
  return structuralLines >= 2 && hasFlow;
}

function AsciiDiagramPreview({ source }: { source: string }) {
  const [copied, setCopied] = useState(false);

  const copySource = async () => {
    try {
      await navigator.clipboard.writeText(source);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="group relative my-4 overflow-hidden rounded-xl border border-slate-300 bg-slate-50 shadow-[inset_0_1px_0_rgba(255,255,255,0.8)] dark:border-white/10 dark:bg-black/25 dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.03)]">
      <div className="absolute top-3 right-3 z-10 opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100">
        <button
          type="button"
          onClick={() => void copySource()}
          className="visual-block-action inline-flex h-8 w-8 items-center justify-center rounded-lg"
          aria-label="Copy ASCII diagram"
          title={copied ? "Copied" : "Copy ASCII diagram"}
        >
          {copied ? <Check size={14} /> : <Copy size={14} />}
        </button>
      </div>
      <div className="overflow-x-auto p-5 sm:p-6">
        <pre className="m-0 w-max min-w-full font-mono text-[11px] leading-6 whitespace-pre text-slate-800 [font-variant-ligatures:none] sm:text-xs dark:text-cyan-100">
          <code>{source}</code>
        </pre>
      </div>
    </section>
  );
}

type MarkdownVisualCallbacks = {
  messageId?: string;
  onVisualBlockChange?: (
    messageId: string,
    block: StructuredBlock,
  ) => void | boolean | Promise<void | boolean>;
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  onImportGalleryAsset?: (
    messageId: string,
    url: string,
    retention: GalleryAssetRetention,
  ) => Promise<GalleryAssetRef>;
  onRetainGalleryAsset?: (messageId: string, fileId: string) => Promise<GalleryAssetRef>;
};

function ChartPreview({
  source,
  callbacks,
}: {
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const parsed = parseVisualChart(source, "chart");
  const minPoints = parsed?.type === "gauge-chart" || parsed?.type === "stat-row" ? 1 : 2;
  if (!parsed || parsed.data.length < minPoints) {
    return (
      <pre className="my-4 overflow-x-auto rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-6 text-slate-800 dark:border-white/10 dark:bg-black/30 dark:text-cyan-100">
        <code>{source}</code>
      </pre>
    );
  }

  const block: StreamChartBlock = {
    id: readPersistedBlockId(source) ?? stableBlockId("deepspace-chart", source),
    type: "chart",
    ...readPersistedBlockMetadata(source),
    title: parsed.title,
    chart_type: parsed.type,
    series: parsed.data.map((point) => ({
      ...point,
      label: String(point[parsed.xKey] ?? point.label ?? ""),
      value: Number(point[parsed.yKey] ?? point.value ?? 0),
      ...(parsed.zKey ? { z: Number(point[parsed.zKey]) } : {}),
    })),
    raw_payload: source,
    source_markdown: source,
    parser_source: parsed.metadata.source,
    confidence: parsed.metadata.confidence,
    fields: parsed.metadata.fields,
    x_key: parsed.xKey,
    y_key: parsed.yKey,
    z_key: parsed.zKey,
    x_label: parsed.xLabel,
    y_label: parsed.yLabel,
    equation: readChartEquation(source),
  };

  return (
    <VisualBlockExport block={block}>
      <DeepSpaceChartBlock
        block={block}
        onChange={(next) =>
          callbacks.messageId && callbacks.onVisualBlockChange
            ? callbacks.onVisualBlockChange(callbacks.messageId, {
                ...block,
                ...next,
              } as StructuredBlock)
            : undefined
        }
        onSaveArtifact={(next) =>
          void Promise.resolve(
            callbacks.onSaveVisualArtifact?.({ ...block, ...next } as StructuredBlock),
          ).catch(() => undefined)
        }
      />
    </VisualBlockExport>
  );
}

function CardPreview({
  source,
  callbacks,
}: {
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const widget = parseSharedWidgetPayload(source);
  if (widget) {
    return <SharedRichWidgetCard widget={widget} />;
  }
  const block = parseCardPayload(source);
  if (!block) {
    return (
      <pre className="my-4 overflow-x-auto rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-6 text-slate-800 dark:border-white/10 dark:bg-black/30 dark:text-cyan-100">
        <code>{source}</code>
      </pre>
    );
  }
  return (
    <VisualBlockExport block={block}>
      <RichInfoCard
        block={block}
        onChange={(next) => {
          if (callbacks.messageId && callbacks.onVisualBlockChange) {
            void callbacks.onVisualBlockChange(callbacks.messageId, next);
          }
        }}
        onSaveArtifact={(next) =>
          void Promise.resolve(callbacks.onSaveVisualArtifact?.(next)).catch(() => undefined)
        }
      />
    </VisualBlockExport>
  );
}

function GraphPreview({
  source,
  callbacks,
}: {
  source: string;
  callbacks: MarkdownVisualCallbacks;
}) {
  const block = parseGraphBlock(source);
  if (!block) {
    return (
      <pre className="my-4 overflow-x-auto rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-6 text-slate-800 dark:border-white/10 dark:bg-black/30 dark:text-cyan-100">
        <code>{source}</code>
      </pre>
    );
  }
  return (
    <VisualBlockExport block={block}>
      <GraphBlock
        block={block as never}
        onChange={(next) => {
          if (callbacks.messageId && callbacks.onVisualBlockChange) {
            void callbacks.onVisualBlockChange(callbacks.messageId, {
              ...block,
              ...next,
            } as StructuredBlock);
          }
        }}
      />
    </VisualBlockExport>
  );
}

function toGalleryBlock(
  payload: ReturnType<typeof parseGalleryPayload>,
): StreamGalleryBlock | null {
  if (!payload) return null;
  const id = payload.block_id ?? payload.id;
  if (!id) return null;
  return {
    id,
    block_id: id,
    type: "gallery",
    title: payload.title ?? "Gallery",
    items: payload.items,
    schema_version: payload.schema_version ?? 1,
    revision: payload.revision ?? 0,
    assets: payload.assets,
    history: payload.history,
    source_markdown: payload.source_markdown ?? null,
    undo: payload.undo,
  };
}

function parseGraphBlock(source: string): StreamDiagramBlock | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    const graph = (
      payload.graph && typeof payload.graph === "object" ? payload.graph : payload
    ) as StreamDiagramBlock["graph"];
    if (!graph || !Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) return null;
    return {
      id: readPersistedBlockId(source) ?? stableBlockId("deepspace-graph", source),
      type: "diagram",
      ...readPersistedBlockMetadata(source),
      title: typeof payload.title === "string" ? payload.title : "Diagram canvas",
      diagram_type: "graph_canvas",
      source: "graph_json",
      syntax: source,
      graph,
      source_markdown: source,
    };
  } catch {
    return null;
  }
}

function parseCardPayload(source: string): StreamCardBlock | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    if (!payload || typeof payload !== "object" || Array.isArray(payload))
      throw new Error("Invalid card");
    const title =
      typeof payload.title === "string" && payload.title.trim()
        ? payload.title
        : "Information card";
    const content =
      typeof payload.content === "string" ? payload.content : String(payload.body ?? "");
    if (!content.trim()) throw new Error("Card content is empty");
    const block: StreamCardBlock = {
      id: readPersistedBlockId(source) ?? stableBlockId("deepspace-card", source),
      type: "card",
      ...readPersistedBlockMetadata(source),
      title,
      content,
      tone: normalizeCardTone(payload.tone),
      subtitle: typeof payload.subtitle === "string" ? payload.subtitle : null,
      image_url: typeof payload.image_url === "string" ? payload.image_url : null,
      href: typeof payload.href === "string" ? payload.href : null,
      metrics: Array.isArray(payload.metrics)
        ? payload.metrics.flatMap((item) => {
            if (!item || typeof item !== "object") return [];
            const metric = item as Record<string, unknown>;
            if (typeof metric.label !== "string") return [];
            return [
              {
                label: metric.label,
                value: String(metric.value ?? ""),
                detail: typeof metric.detail === "string" ? metric.detail : null,
              },
            ];
          })
        : [],
      actions: Array.isArray(payload.actions)
        ? payload.actions.flatMap((item) => {
            if (!item || typeof item !== "object") return [];
            const action = item as Record<string, unknown>;
            if (typeof action.label !== "string") return [];
            return [
              {
                label: action.label,
                href: typeof action.href === "string" ? action.href : null,
                action: isCardAction(action.action) ? action.action : "open",
                content: typeof action.content === "string" ? action.content : null,
              },
            ];
          })
        : [],
      source_markdown: source,
    };
    return block;
  } catch {
    return null;
  }
}

function DiffPreview({ source }: { source: string }) {
  return (
    <pre className="my-4 overflow-x-auto rounded-xl border border-slate-200 bg-slate-50 py-3 text-xs leading-6 text-slate-800 dark:border-white/10 dark:bg-black/30 dark:text-cyan-100">
      <code className="block min-w-max font-mono">
        {source.split("\n").map((line, index) => {
          const tone =
            line.startsWith("+++") ||
            line.startsWith("---") ||
            line.startsWith("diff ") ||
            line.startsWith("index ")
              ? "text-violet-700 dark:text-violet-200"
              : line.startsWith("@@")
                ? "bg-cyan-500/10 text-cyan-800 dark:bg-cyan-300/10 dark:text-cyan-100"
                : line.startsWith("+")
                  ? "bg-emerald-500/12 text-emerald-800 dark:bg-emerald-300/10 dark:text-emerald-100"
                  : line.startsWith("-")
                    ? "bg-rose-500/12 text-rose-800 dark:bg-rose-300/10 dark:text-rose-100"
                    : "text-slate-700 dark:text-cyan-100";
          return (
            <span key={`${index}-${line}`} className={`block min-h-6 px-4 ${tone}`}>
              {line || " "}
            </span>
          );
        })}
      </code>
    </pre>
  );
}

const MemoizedMarkdownBlock = memo(function MemoizedMarkdownBlock({
  content,
  components,
}: {
  content: string;
  components: Components;
}) {
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
      {content}
    </ReactMarkdown>
  );
});

const DeepSpaceMarkdownRenderer = memo(function DeepSpaceMarkdownRenderer({
  content,
  timeline,
  streaming = false,
  compact = false,
  surface = false,
  messageId,
  onVisualBlockChange,
  onSaveVisualArtifact,
  onImportGalleryAsset,
  onRetainGalleryAsset,
  onOpenPreview,
}: {
  content: string;
  timeline?: TimelineStep[];
  streaming?: boolean;
  compact?: boolean;
  /** Use theme-aware colors when rendering on a normal app surface. */
  surface?: boolean;
  messageId?: string;
  onVisualBlockChange?: (
    messageId: string,
    block: StructuredBlock,
  ) => void | boolean | Promise<void | boolean>;
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  onImportGalleryAsset?: (
    messageId: string,
    url: string,
    retention: GalleryAssetRetention,
  ) => Promise<GalleryAssetRef>;
  onRetainGalleryAsset?: (messageId: string, fileId: string) => Promise<GalleryAssetRef>;
  onOpenPreview?: (preview: Omit<DeepSpacePreviewRequest, "seq">) => void;
}) {
  const callbacks = useMemo<MarkdownVisualCallbacks>(
    () => ({
      messageId,
      onVisualBlockChange,
      onSaveVisualArtifact,
      onImportGalleryAsset,
      onRetainGalleryAsset,
    }),
    [
      messageId,
      onImportGalleryAsset,
      onRetainGalleryAsset,
      onSaveVisualArtifact,
      onVisualBlockChange,
    ],
  );
  const components = useMemo<Components>(
    () => ({
      pre: ({ children }) => <>{children}</>,
      code: ({ children, className, ...props }) => {
        const language = className?.match(/language-([^\s]+)/i)?.[1]?.toLowerCase() ?? "";
        const value = String(children).replace(/\n$/, "");
        const inline = !className && !String(children).includes("\n");
        if (inline) {
          return (
            <code className={className} {...props}>
              {children}
            </code>
          );
        }
        const persistedFence = unwrapPersistedVisualFence(value);
        const visualKind = persistedFence?.kind ?? inferVisualFenceKind(language, value);
        const visualValue = persistedFence?.source ?? value;
        const visualLanguage = visualKind ?? language;
        // Check raw persisted <tool_call><function=write|edit> blocks so they
        // render as compact clickable file pills instead of huge XML boxes.
        const parsedXmlFile =
          onOpenPreview && language === "xml" ? parseXmlFileToolCall(value) : null;
        if (parsedXmlFile && onOpenPreview) {
          const lineTotal = parsedXmlFile.diffStats?.additions ?? 0;
          const delTotal = parsedXmlFile.diffStats?.deletions ?? 0;
          return (
            <SidePanelArtifactPill
              icon="file"
              title={parsedXmlFile.basename}
              subtitle={parsedXmlFile.language}
              additions={lineTotal}
              deletions={delTotal}
              streaming={streaming}
              testId="deepspace-chat-file-pill"
              onClick={() =>
                onOpenPreview({
                  kind: "code",
                  id: `xml-file:${parsedXmlFile.path}:${callbacks.messageId ?? "msg"}`,
                  title: parsedXmlFile.basename,
                  path: parsedXmlFile.path,
                  language: parsedXmlFile.language,
                  content: parsedXmlFile.content,
                  diffStats: parsedXmlFile.diffStats,
                })
              }
            />
          );
        }

        // Do not repeatedly mount Mermaid/chart renderers for incomplete stream
        // fences. When onOpenPreview is supplied in chat, route diagrams, charts,
        // graphs, cards, diffs, and multi-line code files into compact side-panel pills.
        if (
          onOpenPreview &&
          (visualLanguage === "mermaid" ||
            visualLanguage === "chart" ||
            visualLanguage === "card" ||
            visualLanguage === "graph" ||
            visualLanguage === "gallery")
        ) {
          const previewKind = visualLanguage === "mermaid" ? "diagram" : visualLanguage;
          const label =
            previewKind === "diagram"
              ? "Diagram preview"
              : previewKind === "chart"
                ? "Chart preview"
                : previewKind === "graph"
                  ? "Graph preview"
                  : previewKind === "gallery"
                    ? "Gallery preview"
                    : "Card preview";
          return (
            <SidePanelArtifactPill
              icon="preview"
              title={label}
              subtitle={previewKind}
              streaming={streaming}
              testId="deepspace-chat-preview-pill"
              onClick={() =>
                onOpenPreview({
                  kind: previewKind,
                  id: `${previewKind}:${stableBlockId(previewKind, visualValue)}`,
                  title: label,
                  messageId: callbacks.messageId,
                  language: previewKind,
                  content: visualValue,
                })
              }
            />
          );
        }

        const lineCount = value ? value.split("\n").length : 0;
        const isDiffFence = language === "diff" || language === "patch";
        if (onOpenPreview && (isDiffFence || language === "html" || lineCount >= 5)) {
          const inferredTitle =
            extractCodeBlockFilename(language, value) ||
            defaultFilenameForLanguage(language || "txt");
          const codeLines = value.split("\n");
          const additions = isDiffFence
            ? codeLines.filter((l) => l.startsWith("+") && !l.startsWith("+++")).length
            : codeLines.length;
          const deletions = isDiffFence
            ? codeLines.filter((l) => l.startsWith("-") && !l.startsWith("---")).length
            : 0;
          const previewKind: DeepSpacePreviewRequest["kind"] = isDiffFence
            ? "diff"
            : language === "html"
              ? "html"
              : "code";
          return (
            <SidePanelArtifactPill
              icon="file"
              title={inferredTitle}
              subtitle={language || "code"}
              additions={additions}
              deletions={deletions}
              streaming={streaming}
              testId="deepspace-chat-file-pill"
              onClick={() =>
                onOpenPreview({
                  kind: previewKind,
                  id: `${previewKind}:${inferredTitle}:${stableBlockId(previewKind, value)}`,
                  title: inferredTitle,
                  path: inferredTitle,
                  language: language || "text",
                  content: value,
                  diffStats: {
                    path: inferredTitle,
                    additions,
                    deletions,
                    diffLines: isDiffFence
                      ? codeLines.map((l) =>
                          l.startsWith("+") && !l.startsWith("+++")
                            ? { type: "added" as const, text: l.slice(1) }
                            : l.startsWith("-") && !l.startsWith("---")
                              ? { type: "removed" as const, text: l.slice(1) }
                              : {
                                  type: "unchanged" as const,
                                  text: l.startsWith(" ") ? l.slice(1) : l,
                                },
                        )
                      : codeLines.map((l) => ({ type: "added" as const, text: l })),
                  },
                })
              }
            />
          );
        }

        if (
          !streaming &&
          (visualLanguage === "mermaid" || visualLanguage === "merman") &&
          visualValue.trim()
        ) {
          const diagramId =
            readPersistedBlockId(visualValue) ?? stableBlockId("deepspace-mermaid", visualValue);
          const diagram: StreamDiagramBlock = {
            id: diagramId,
            block_id: diagramId,
            type: "diagram",
            title: "Diagram",
            diagram_type: "mermaid_flowchart",
            source: "mermaid",
            syntax: visualValue,
            source_mermaid: visualValue,
            source_markdown: `\`\`\`mermaid\n${visualValue}\n\`\`\``,
            schema_version: 1,
            revision: 0,
          };
          return (
            <VisualBlockExport block={diagram} onSaveArtifact={callbacks.onSaveVisualArtifact}>
              <MermaidPreview source={visualValue} />
            </VisualBlockExport>
          );
        }
        if (!streaming && isAsciiDiagram(value)) return <AsciiDiagramPreview source={value} />;
        if (language === "diff" || language === "patch" || language === "patchmark") {
          return <DiffPreview source={value} />;
        }
        if (
          (language === "latex" ||
            language === "tex" ||
            language === "katex" ||
            language === "math") &&
          value.trim()
        ) {
          return (
            <div className="border-border-subtle bg-surface-1 my-3 overflow-x-auto rounded-lg border px-4 py-3">
              <BlockMath math={value.trim()} />
            </div>
          );
        }
        if (!streaming && visualLanguage === "chart") {
          return <ChartPreview source={visualValue} callbacks={callbacks} />;
        }
        if (!streaming && (visualLanguage === "card" || visualLanguage === "widget")) {
          return <CardPreview source={visualValue} callbacks={callbacks} />;
        }
        if (!streaming && visualLanguage === "graph") {
          return <GraphPreview source={visualValue} callbacks={callbacks} />;
        }
        if (!streaming && visualLanguage === "gallery") {
          const gallery = parseGalleryPayload(visualValue);
          if (gallery) {
            const galleryBlock = toGalleryBlock(gallery) ?? {
              id: stableBlockId("deepspace-gallery", visualValue),
              block_id: stableBlockId("deepspace-gallery", visualValue),
              type: "gallery" as const,
              title: gallery.title ?? "Gallery",
              items: gallery.items,
            };
            const persistedGallery = {
              ...gallery,
              id: gallery.id ?? galleryBlock.id,
              block_id: gallery.block_id ?? galleryBlock.id,
            };
            return (
              <VisualBlockExport block={galleryBlock}>
                <GalleryBlock
                  payload={persistedGallery}
                  onChange={(next) => {
                    const nextBlock = toGalleryBlock(next);
                    if (!callbacks.messageId || !callbacks.onVisualBlockChange || !nextBlock) {
                      return undefined;
                    }
                    return Promise.resolve(
                      callbacks.onVisualBlockChange(callbacks.messageId, nextBlock),
                    ).then((saved) => {
                      if (saved === false) {
                        throw new Error("The gallery update could not be saved to this chat.");
                      }
                    });
                  }}
                  onImportAsset={
                    callbacks.messageId && callbacks.onImportGalleryAsset
                      ? (url, retention) =>
                          callbacks.onImportGalleryAsset!(callbacks.messageId!, url, retention)
                      : undefined
                  }
                  onRetainAsset={
                    callbacks.messageId && callbacks.onRetainGalleryAsset
                      ? (fileId) => callbacks.onRetainGalleryAsset!(callbacks.messageId!, fileId)
                      : undefined
                  }
                  onSaveArtifact={(next) => {
                    const nextBlock = toGalleryBlock(next);
                    return nextBlock ? callbacks.onSaveVisualArtifact?.(nextBlock) : undefined;
                  }}
                />
              </VisualBlockExport>
            );
          }
        }
        return (
          <CodeBlock
            language={language || undefined}
            value={value || (streaming ? " " : "")}
            incomplete={streaming}
            answerStreaming={streaming}
            enableRichPreview={false}
            autoHeight
          />
        );
      },
      table: ({ children }) => (
        <AdaptiveMarkdownTable
          onSaveToLibrary={
            callbacks.onSaveVisualArtifact
              ? (tableRows, tableId) => {
                  const [headers = [], ...rows] = tableRows;
                  const messagePart = (callbacks.messageId ?? "message").replace(
                    /[^a-zA-Z0-9_-]/g,
                    "-",
                  );
                  return callbacks.onSaveVisualArtifact?.({
                    id: `deepspace-table-${messagePart}-${tableId}`,
                    type: "table",
                    title: "Markdown table",
                    headers,
                    rows,
                  });
                }
              : undefined
          }
        >
          {children}
        </AdaptiveMarkdownTable>
      ),
      h1: ({ children }) => (
        <h1
          className={`${compact ? "mt-3 mb-2 pb-1 text-lg" : "mt-8 mb-4 pb-3 text-3xl"} font-bold tracking-tight ${surface ? "text-foreground" : "border-b border-teal-600/20 text-slate-950 dark:border-cyan-300/20 dark:text-cyan-50"}`}
        >
          {children}
        </h1>
      ),
      h2: ({ children }) => (
        <h2
          className={`${compact ? "mt-3 mb-1 text-base" : "mt-7 mb-3 text-2xl"} font-semibold tracking-tight ${surface ? "text-foreground" : "text-slate-900 dark:text-cyan-100"}`}
        >
          {children}
        </h2>
      ),
      h3: ({ children }) => (
        <h3
          className={`text-foreground ${compact ? "mt-2 mb-1 text-sm" : "mt-6 mb-2 text-xl"} font-semibold`}
        >
          {children}
        </h3>
      ),
      h4: ({ children }) => (
        <h4 className="text-foreground mt-5 mb-2 text-base font-semibold">{children}</h4>
      ),
      h5: ({ children }) => (
        <h5 className="text-foreground mt-4 mb-2 text-sm font-semibold">{children}</h5>
      ),
      h6: ({ children }) => (
        <h6 className="text-foreground/75 mt-4 mb-2 text-xs font-semibold tracking-wider uppercase">
          {children}
        </h6>
      ),
      th: ({ children }) => (
        <DeepSpaceTableHeader surface={surface}>{children}</DeepSpaceTableHeader>
      ),
      td: ({ children }) => <DeepSpaceTableCell surface={surface}>{children}</DeepSpaceTableCell>,
      p: ({ children }) => (
        <p className={`text-foreground/90 ${compact ? "my-1 leading-5" : "my-3 leading-8"}`}>
          {children}
        </p>
      ),
      a: ({ href, children }) => (
        <a
          href={href}
          target="_blank"
          rel="noreferrer noopener"
          className={`font-medium underline underline-offset-4 ${surface ? "text-primary decoration-primary/40 hover:text-primary/80" : "text-teal-700 decoration-teal-600/40 hover:text-teal-900 dark:text-cyan-300 dark:decoration-cyan-300/40 dark:hover:text-cyan-100"}`}
        >
          {children}
        </a>
      ),
      strong: ({ children }) => (
        <strong
          className={`font-semibold ${surface ? "text-foreground" : "text-slate-950 dark:text-cyan-50"}`}
        >
          {children}
        </strong>
      ),
      em: ({ children }) => <em className="text-foreground/90">{children}</em>,
      del: ({ children }) => <del className="text-foreground/50">{children}</del>,
      hr: () => (
        <hr
          className={`my-7 ${surface ? "border-border" : "border-slate-200 dark:border-white/10"}`}
        />
      ),
      ul: ({ children }) => (
        <ul className={`${compact ? "my-1 space-y-0.5" : "my-2 space-y-2"} list-disc pl-5`}>
          {children}
        </ul>
      ),
      ol: ({ children }) => (
        <ol className={`${compact ? "my-1 space-y-0.5" : "my-2 space-y-2"} list-decimal pl-5`}>
          {children}
        </ol>
      ),
      li: ({ children }) => (
        <li
          className={`text-foreground/85 ${compact ? "leading-5" : ""} pl-1 ${surface ? "marker:text-primary" : "marker:text-teal-600 dark:marker:text-cyan-300"}`}
        >
          {children}
        </li>
      ),
      input: ({ checked, ...props }) =>
        typeof checked === "boolean" ? (
          <input
            {...props}
            type="checkbox"
            checked={checked}
            readOnly
            className="mr-2 accent-cyan-400"
          />
        ) : (
          <input {...props} />
        ),
      blockquote: ({ children }) => (
        <blockquote
          className={`deepspace-markdown-blockquote my-3 rounded-lg border-l-2 px-4 py-3 ${surface ? "border-border bg-muted/50" : "border-cyan-400/50 bg-cyan-400/5"}`}
        >
          {children}
        </blockquote>
      ),
      img: ({ src, alt }) => (
        <span className="my-4 block max-w-full" data-markdown-image>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={src}
            alt={alt || "Markdown image"}
            loading="lazy"
            className={`max-h-[34rem] max-w-full rounded-xl border object-contain ${surface ? "border-border bg-muted" : "border-slate-200 bg-slate-50 dark:border-white/10 dark:bg-black/20"}`}
            onError={(event) => {
              event.currentTarget.hidden = true;
              event.currentTarget.nextElementSibling?.removeAttribute("hidden");
            }}
          />
          <span
            hidden
            className={`rounded-xl border border-dashed px-3 py-2 text-xs ${surface ? "border-border text-foreground/55" : "dark:text-foreground/55 border-slate-300 text-slate-600 dark:border-white/15"}`}
          >
            Image unavailable at this URL.
          </span>
        </span>
      ),
    }),
    [callbacks, compact, onOpenPreview, streaming, surface],
  );
  // Stream events are already batched once per animation frame by
  // useDeepSpaceStream. Deferring a second time here caused each new delta to
  // cancel the renderer's pending frame, leaving paragraph-shaped stale text
  // onscreen until the provider paused or completed. Render the current live
  // value directly so Markdown structure appears as soon as its marker is
  // complete.
  const extractedSources = useMemo(
    () => extractDeepSpaceSources(content, timeline),
    [content, timeline],
  );
  const normalizedContent = useMemo(
    () =>
      normalizeMarkdown(
        normalizePersistedRichContent(
          compact ? normalizeThinkingDisplay(extractedSources.content) : extractedSources.content,
        ),
        { streaming },
      ),
    [compact, extractedSources.content, streaming],
  );
  const incremental = useMemo(
    () => (streaming ? splitIncrementalMarkdownBlocks(normalizedContent) : null),
    [normalizedContent, streaming],
  );

  return (
    <>
      <div
        className={`text-foreground/90 prose dark:prose-invert my-3 max-w-none break-words ${compact ? "text-xs leading-5" : "leading-8"} ${streaming ? "is-streaming" : ""}`}
        aria-live={streaming ? "polite" : undefined}
      >
        {incremental ? (
          <>
            {incremental.frozen.map((block) => (
              <MemoizedMarkdownBlock key={block.key} content={block.text} components={components} />
            ))}
            {incremental.tail || incremental.frozen.length === 0 ? (
              <ReactMarkdown
                // Model output is untrusted and routinely includes dollar prices,
                // shell syntax, and copied LaTeX fragments. Do not run a LaTeX parser
                // in the chat surface: it can turn ordinary text into pathological
                // parser input. Mathematical notation remains readable as Markdown
                // text rather than risking a page-wide rendering failure.
                remarkPlugins={[remarkGfm]}
                components={components}
              >
                {incremental.tail || "\u00a0"}
              </ReactMarkdown>
            ) : null}
          </>
        ) : (
          <ReactMarkdown
            // Model output is untrusted and routinely includes dollar prices,
            // shell syntax, and copied LaTeX fragments. Do not run a LaTeX parser
            // in the chat surface: it can turn ordinary text into pathological
            // parser input. Mathematical notation remains readable as Markdown
            // text rather than risking a page-wide rendering failure.
            remarkPlugins={[remarkGfm]}
            components={components}
          >
            {normalizedContent}
          </ReactMarkdown>
        )}
      </div>
      {extractedSources.sources.length ? (
        <div className="mt-3">
          <DeepSpaceSourcesPanel sources={extractedSources.sources} surface={surface} />
        </div>
      ) : null}
    </>
  );
});

export default DeepSpaceMarkdownRenderer;

function isCardTone(value: unknown): value is NonNullable<StreamCardBlock["tone"]> {
  return (
    value === "info" ||
    value === "success" ||
    value === "warning" ||
    value === "error" ||
    value === "neutral"
  );
}

function normalizeCardTone(value: unknown): NonNullable<StreamCardBlock["tone"]> {
  const normalized = typeof value === "string" ? value.trim().toLowerCase() : "";
  if (isCardTone(normalized)) return normalized;
  if (normalized === "positive") return "success";
  if (normalized === "caution") return "warning";
  if (normalized === "negative" || normalized === "critical") return "error";
  if (normalized === "informational") return "info";
  return "neutral";
}

function isCardAction(
  value: unknown,
): value is NonNullable<StreamCardBlock["actions"]>[number]["action"] {
  return value === "open" || value === "copy" || value === "download";
}

function readChartEquation(source: string): string | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    return typeof payload.equation === "string" && payload.equation.trim()
      ? payload.equation.trim()
      : null;
  } catch {
    return null;
  }
}

function readPersistedBlockId(source: string): string | null {
  try {
    const payload = JSON.parse(source) as Record<string, unknown>;
    return typeof payload.id === "string" && payload.id.trim() ? payload.id : null;
  } catch {
    return null;
  }
}

function inferLanguageFromPath(path: string): string {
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

function defaultFilenameForLanguage(language: string): string {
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

function extractCodeBlockFilename(_language: string, value: string): string | null {
  const firstLine = value.split("\n")[0]?.trim() ?? "";
  const commentFile = firstLine.match(
    /^(?:\/\/|#|\/\*|<!--)\s*([A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8})\b/,
  );
  if (commentFile?.[1]) {
    return commentFile[1].split(/[\\/]/).pop() ?? commentFile[1];
  }
  return null;
}

function parseXmlFileToolCall(raw: string): {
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

function SidePanelArtifactPill({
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

function readPersistedBlockMetadata(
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

function stableBlockId(prefix: string, source: string): string {
  let hash = 0;
  for (let index = 0; index < source.length; index += 1) {
    hash = (hash * 31 + source.charCodeAt(index)) | 0;
  }
  return `${prefix}-${Math.abs(hash).toString(36)}`;
}
