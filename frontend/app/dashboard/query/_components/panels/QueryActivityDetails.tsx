"use client";

import { ChevronDown, ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";
import {
  SearchResultsTabs,
  type SearchResultEntry,
} from "@/app/components/ui/navigation/SearchResultsTabs";
import {
  parseSharedWidgetPayload,
  SharedRichWidgetCard,
} from "@/app/components/ui/data-display/RichWidgetCards";

interface AnimatedDisclosureProps {
  open: boolean;
  children: ReactNode;
  className?: string;
}

export function AnimatedDisclosure({ open, children, className = "" }: AnimatedDisclosureProps) {
  return (
    <div
      aria-hidden={!open}
      inert={!open}
      data-query-animated-disclosure
      className={`grid overflow-hidden transition-[grid-template-rows,opacity] duration-200 ease-out motion-reduce:transition-none ${
        open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
      } ${className}`}
    >
      <div className="min-h-0 overflow-hidden">{children}</div>
    </div>
  );
}

function parseArguments(raw?: string): Record<string, unknown> | null {
  if (!raw) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

export function queryToolLabel(toolName?: string, request?: string): string {
  const labels: Record<string, string> = {
    list_scope_documents: "List available documents",
    get_document_outline: "Inspect document structure",
    search_documents: "Search documents",
    search_bm25_keyword: "Search exact terms",
    search_semantic_vector: "Search by meaning",
    rerank_candidates: "Rank evidence by relevance",
    read_retrieved_chunks: "Read evidence passages",
    read_document_pages: "Read document pages",
    inspect_dataset_schema: "Inspect table structure",
    analyze_dataset: "Analyze table data",
    set_retrieval_depth: "Adjust search depth",
    delegate_research: "Delegate focused research",
    verify_claim_evidence: "Check evidence references",
    web_search: "Search the web",
  };
  if (!toolName) return "Query tool";
  if (toolName === "search_documents") {
    const mode = parseArguments(request)?.mode;
    if (mode === "hybrid") return "Hybrid RRF evidence search";
    if (mode === "semantic") return "Semantic document search";
    if (mode === "keyword") return "Keyword document search";
  }
  return (
    labels[toolName] ??
    toolName.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase())
  );
}

export function activityToolLabel(
  toolName: string | undefined,
  request: string | undefined,
  recordedLabel: string | undefined,
  preferCanonical = false,
): string {
  if (
    toolName === "search_documents" ||
    toolName === "search_bm25_keyword" ||
    toolName === "search_semantic_vector" ||
    toolName === "analyze_dataset"
  ) {
    const label = recordedLabel?.trim();
    const genericSearchLabel = /^search(?:ing)? documents$/i.test(label ?? "");
    if (preferCanonical || !label || genericSearchLabel) {
      return queryToolLabel(toolName, request);
    }
  }
  return recordedLabel?.trim() || queryToolLabel(toolName, request);
}

export function requestSummary(
  raw: string | undefined,
  toolName?: string,
  completed = false,
): string {
  const args = parseArguments(raw);
  if (!args)
    return raw?.trim() ? "Request parameters are available" : "No request details recorded";

  if (typeof args.query === "string" && args.query.trim()) {
    if (toolName?.includes("search")) {
      return `${completed ? "Searched" : "Searching"} for “${args.query.trim()}”`;
    }
    return `Question: “${args.query.trim()}”`;
  }
  if (Array.isArray(args.chunk_ids)) {
    return `Read ${args.chunk_ids.length} evidence ${args.chunk_ids.length === 1 ? "passage" : "passages"}`;
  }
  if (typeof args.page_start === "number") {
    const end =
      typeof args.page_end === "number" && args.page_end >= args.page_start
        ? args.page_end
        : args.page_start;
    return end === args.page_start ? `Read page ${end}` : `Read pages ${args.page_start}–${end}`;
  }
  if (typeof args.depth === "string") return `Use ${args.depth} search depth`;
  if (typeof args.limit === "number") return `Include up to ${args.limit} documents`;
  if (toolName === "list_scope_documents") return "List documents available in this scope";
  if (toolName === "get_document_outline") return "Inspect the selected document outline";
  if (typeof args.document_id === "string") return "Work with the selected document";
  if (typeof args.operation === "string") return args.operation;
  return "Request parameters are available";
}

function requestPayload(raw?: string): string {
  if (!raw?.trim()) return "No request details were recorded for this tool call.";
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

interface EvidencePassage {
  filename: string;
  page?: string;
  content: string;
}

function parseEvidencePassages(raw?: string): EvidencePassage[] {
  if (!raw) return [];
  const header =
    /^\[(?:(?:chunk(?:_id)?)[\s=]+)?[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}(?:\s+doc_id=[^\s\]]+)?(?:\s+page=(\d+))?\]\s*([^\n:]+?):[ \t]*/gim;
  const matches = [...raw.matchAll(header)];
  return matches
    .map((match, index) => {
      const start = (match.index ?? 0) + match[0].length;
      const end = matches[index + 1]?.index ?? raw.length;
      const content = raw.slice(start, end).trim();
      return {
        filename: match[2]?.trim() || "Source document",
        page: match[1],
        content,
      };
    })
    .filter((passage) => passage.content.length > 0);
}

function humanizeKey(value: string): string {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function parseWebSearchOutput(output: string): SearchResultEntry[] {
  try {
    const parsed = JSON.parse(output) as {
      results?: Array<Record<string, unknown>>;
      citations?: Array<Record<string, unknown>>;
    };
    const rows = Array.isArray(parsed.results)
      ? parsed.results
      : Array.isArray(parsed.citations)
        ? parsed.citations
        : [];
    return rows
      .filter((item) => item && typeof item === "object" && typeof item.url === "string")
      .map((item) => ({
        title: String(item.title || item.url || "Web source"),
        url: String(item.url),
        snippet: typeof item.snippet === "string" ? item.snippet : undefined,
        source: typeof item.source === "string" ? item.source : undefined,
        imageUrl: typeof item.image_url === "string" ? item.image_url : undefined,
        publishedAt: typeof item.published_at === "string" ? item.published_at : undefined,
      }));
  } catch {
    return [];
  }
}

function ResultPreview({ output }: { output: string }) {
  const webResults = parseWebSearchOutput(output);
  if (webResults.length > 0) {
    return <SearchResultsTabs results={webResults} />;
  }
  const passages = parseEvidencePassages(output);
  if (passages.length > 0) {
    return (
      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <p className="text-foreground/60 text-[11px]">
            {passages.length} source {passages.length === 1 ? "passage" : "passages"} retrieved
          </p>
          <span className="text-foreground/40 text-[10px]">
            Source IDs kept in technical details
          </span>
        </div>
        {passages.map((passage, index) => (
          <article
            key={`${passage.filename}-${passage.page ?? "na"}-${index}`}
            className="border-primary/18 from-background/90 via-background/75 to-primary/[0.045] w-full min-w-0 overflow-hidden rounded-[1.5rem] border bg-gradient-to-br px-4 py-4 shadow-[0_14px_38px_-30px_rgba(20,184,166,0.32)] sm:px-5"
          >
            <header className="border-primary/10 mb-3 flex min-w-0 items-start justify-between gap-3 border-b pb-2.5">
              <div className="min-w-0">
                <p
                  className="text-foreground truncate text-[12px] font-semibold"
                  title={passage.filename}
                >
                  {passage.filename}
                </p>
                <p className="text-foreground/45 mt-0.5 text-[10px]">
                  Evidence passage {String(index + 1).padStart(2, "0")}
                  {passage.page ? ` · Page ${passage.page}` : ""}
                </p>
              </div>
              <span className="bg-primary/8 text-primary/80 shrink-0 rounded-lg px-2 py-1 text-[10px] font-semibold tracking-wide uppercase">
                Source
              </span>
            </header>
            <p className="text-foreground/80 min-w-0 text-[12px] leading-6 break-words whitespace-pre-wrap">
              {passage.content.length > 1800
                ? `${passage.content.slice(0, 1800).trimEnd()}…`
                : passage.content}
            </p>
          </article>
        ))}
        <DisclosureSection label="Technical details" summary="Full tool output and source IDs">
          <pre className="text-foreground/65 max-h-64 overflow-auto rounded-md bg-black/[0.035] p-2 font-mono text-[10px] leading-relaxed break-words whitespace-pre-wrap dark:bg-white/[0.035]">
            {output}
          </pre>
        </DisclosureSection>
      </div>
    );
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(output);
  } catch {
    // Text results use the readable source/output presentation below.
  }
  if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
    const entries = Object.entries(parsed as Record<string, unknown>);
    return (
      <div className="overflow-hidden rounded-lg border border-black/[0.08] dark:border-white/[0.08]">
        {entries.map(([key, value]) => (
          <div
            key={key}
            className="grid grid-cols-[minmax(7rem,0.35fr)_minmax(0,1fr)] gap-3 border-b border-black/[0.06] px-3 py-2 last:border-b-0 dark:border-white/[0.07]"
          >
            <span className="text-foreground/50 text-[10px] font-semibold tracking-wide uppercase">
              {humanizeKey(key)}
            </span>
            <span className="text-foreground/80 min-w-0 text-[11px] leading-relaxed break-words">
              {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
            </span>
          </div>
        ))}
      </div>
    );
  }

  const sharedWidget = parseSharedWidgetPayload(output);
  if (sharedWidget) {
    return <SharedRichWidgetCard widget={sharedWidget} />;
  }

  return (
    <div className="text-foreground/80 bg-background/70 max-h-72 overflow-auto rounded-[1.5rem] border border-black/[0.08] px-4 py-4 text-[12px] leading-6 break-words whitespace-pre-wrap shadow-sm sm:px-5 dark:border-white/[0.08]">
      {output}
    </div>
  );
}

function resultSummary(
  detail: string | undefined,
  output: string | undefined,
  status: string,
): string {
  const summary = detail?.trim();
  if (summary && !/^running in the authorized query scope\.?$/i.test(summary)) return summary;
  const firstLine = output
    ?.split("\n")
    .map((line) => line.trim())
    .find(Boolean);
  if (firstLine) return firstLine.length > 180 ? `${firstLine.slice(0, 177)}…` : firstLine;
  if (status === "running") return "The tool is working within the authorized Query scope";
  if (status === "error") return "The tool did not complete successfully";
  return "No result summary was recorded";
}

function DisclosureSection({
  label,
  summary,
  children,
  forceExpanded,
  onManualToggle,
}: {
  label: string;
  summary: string;
  children: ReactNode;
  forceExpanded?: boolean | null;
  onManualToggle?: () => void;
}) {
  const [localOpen, setLocalOpen] = useState(false);
  const open = forceExpanded ?? localOpen;
  return (
    <div className="min-w-0 border-b border-black/[0.06] last:border-b-0 dark:border-white/[0.07]">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => {
          if (forceExpanded !== undefined && forceExpanded !== null) onManualToggle?.();
          setLocalOpen(!open);
        }}
        className="text-foreground/75 hover:text-foreground focus-visible:ring-primary/40 flex w-full min-w-0 items-center gap-2 rounded-md py-2 text-left transition-colors focus-visible:ring-2 focus-visible:outline-none"
      >
        {open ? (
          <ChevronDown aria-hidden="true" className="size-3.5 shrink-0 opacity-60" />
        ) : (
          <ChevronRight aria-hidden="true" className="size-3.5 shrink-0 opacity-60" />
        )}
        <span className="shrink-0 text-[10px] font-semibold tracking-[0.12em] uppercase">
          {label}
        </span>
        <span className="text-foreground/45 min-w-0 truncate text-[11px] normal-case">
          {summary}
        </span>
      </button>
      <AnimatedDisclosure open={open} className="pl-5">
        <div className="pb-2">{children}</div>
      </AnimatedDisclosure>
    </div>
  );
}

export function ToolPayloadDetails({
  toolName,
  toolLabel,
  request,
  result,
  resultDetail,
  status,
  forceExpanded,
  onManualToggle,
}: {
  toolName?: string;
  toolLabel?: string;
  request?: string;
  result?: string;
  resultDetail?: string;
  status: string;
  forceExpanded: boolean | null;
  onManualToggle: () => void;
}) {
  const summary = resultSummary(resultDetail, result, status);
  const hasDistinctOutput = Boolean(
    result?.trim() && result.trim() !== resultDetail?.trim() && result.trim() !== summary,
  );
  return (
    <div className="mt-1 min-w-0 overflow-hidden rounded-lg border border-black/[0.08] bg-black/[0.025] dark:border-white/[0.08] dark:bg-white/[0.025]">
      <DisclosureSection
        label="Request"
        summary="Input parameters"
        forceExpanded={forceExpanded}
        onManualToggle={onManualToggle}
      >
        <p className="text-foreground/45 mb-1 text-[10px] leading-relaxed">
          Parameters sent to {(toolLabel || queryToolLabel(toolName, request)).toLowerCase()}.
        </p>
        <pre className="text-foreground/75 max-h-56 overflow-auto rounded-md bg-black/[0.035] p-2 font-mono text-[11px] leading-relaxed break-words whitespace-pre-wrap dark:bg-white/[0.035]">
          {requestPayload(request)}
        </pre>
      </DisclosureSection>
      <DisclosureSection
        label="Result"
        summary={summary}
        forceExpanded={forceExpanded}
        onManualToggle={onManualToggle}
      >
        <p className="text-foreground/45 mb-1 text-[10px] leading-relaxed">
          {status === "running"
            ? "Live tool output; more may arrive before completion."
            : "Output returned by the tool."}
        </p>
        {hasDistinctOutput ? (
          <ResultPreview output={result!} />
        ) : (
          <p className="text-foreground/60 rounded-md bg-black/[0.035] p-2 text-[11px] leading-relaxed dark:bg-white/[0.035]">
            {result?.trim()
              ? "No additional result details were recorded."
              : status === "running"
                ? "The tool is running. Its result will appear here when available."
                : resultDetail?.trim()
                  ? "This is the result summary recorded for this tool call."
                  : "No result details were recorded."}
          </p>
        )}
      </DisclosureSection>
    </div>
  );
}
