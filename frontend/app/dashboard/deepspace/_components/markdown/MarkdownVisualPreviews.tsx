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

import {
  MERMAID_EXPORT_ITEM_CLASS,
  ensureDarkMermaidNodeContrast,
  isCardAction,
  isCardTone,
  normalizeCardTone,
  readChartEquation,
  readPersistedBlockId,
  readPersistedBlockMetadata,
  stableBlockId,
} from "./markdown-helpers";

export function MermaidPreview({ source }: { source: string }) {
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

export function isAsciiDiagram(source: string): boolean {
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

export function AsciiDiagramPreview({ source }: { source: string }) {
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

export type MarkdownVisualCallbacks = {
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

export function ChartPreview({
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

export function CardPreview({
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

export function GraphPreview({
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

export function toGalleryBlock(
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

export function parseGraphBlock(source: string): StreamDiagramBlock | null {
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

export function parseCardPayload(source: string): StreamCardBlock | null {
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

export function DiffPreview({ source }: { source: string }) {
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
