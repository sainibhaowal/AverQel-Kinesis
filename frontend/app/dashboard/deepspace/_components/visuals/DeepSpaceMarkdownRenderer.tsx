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
import DeepSpaceChartBlock from "./DeepSpaceChartBlock";
import GraphBlock from "../../../query/_components/blocks/GraphBlock";
import GalleryBlock, {
  parseGalleryPayload,
  type GalleryAssetRef,
  type GalleryAssetRetention,
} from "../../../query/_components/blocks/GalleryBlock";
import VisualBlockExport from "./VisualBlockExport";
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

import { RichInfoCard } from "./DeepSpaceRichContent";
import DeepSpaceSourcesPanel, { extractDeepSpaceSources } from "../panels/DeepSpaceSourcesPanel";

import {
  DeepSpaceTableHeader,
  DeepSpaceTableCell,
  ensureDarkMermaidNodeContrast,
  inferLanguageFromPath,
  defaultFilenameForLanguage,
  extractCodeBlockFilename,
  parseXmlFileToolCall,
  SidePanelArtifactPill,
  readPersistedBlockId,
  readPersistedBlockMetadata,
  stableBlockId,
  readChartEquation,
} from "../markdown/markdown-helpers";
import {
  MermaidPreview,
  isAsciiDiagram,
  AsciiDiagramPreview,
  ChartPreview,
  CardPreview,
  GraphPreview,
  toGalleryBlock,
  parseGraphBlock,
  parseCardPayload,
  DiffPreview,
  type MarkdownVisualCallbacks,
} from "../markdown/MarkdownVisualPreviews";

export { ensureDarkMermaidNodeContrast };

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
