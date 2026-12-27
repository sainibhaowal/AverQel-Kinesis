"use client";

import { useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { FileText, Maximize2, Minimize2, Network, PanelRightClose } from "lucide-react";

import ReasoningTrace from "@/app/dashboard/query/_components/panels/ReasoningTrace";
import type { QueryThreadMessage } from "../../_lib/stream-protocol";

export type QuerySidePanelTab = "trace" | "citations";

interface QuerySidePanelProps {
  open: boolean;
  onClose: () => void;
  messages: QueryThreadMessage[];
  traceRequest?: { messageId: string; requestId: number } | null;
  onPreviewDocument: (payload: {
    id: string;
    name: string;
    page?: number;
    sourceType?: string;
    rowNumbers?: number[];
    matchedRowCount?: number;
  }) => void;
}

export default function QuerySidePanel({
  open,
  onClose,
  messages,
  traceRequest,
  onPreviewDocument,
}: QuerySidePanelProps) {
  const [activeTab, setActiveTab] = useState<QuerySidePanelTab>("trace");
  const [expanded, setExpanded] = useState(false);
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(
    traceRequest?.messageId ?? null,
  );

  const traceMessages = useMemo(
    () =>
      messages.filter(
        (m) => m.role === "assistant" && (Boolean(m.trace) || m.citations.length > 0),
      ),
    [messages],
  );

  const activeMessage = useMemo(() => {
    if (!traceMessages.length) return null;
    if (selectedMessageId) {
      const found = traceMessages.find((m) => m.id === selectedMessageId);
      if (found) return found;
    }
    return traceMessages[traceMessages.length - 1]!;
  }, [selectedMessageId, traceMessages]);

  return (
    <AnimatePresence initial={false}>
      {open ? (
        <motion.aside
          key="query-side-panel"
          aria-label="Query analytics and trace sidebar"
          initial={{ width: 0, opacity: 0, x: 40 }}
          animate={{ width: "auto", opacity: 1, x: 0 }}
          exit={{ width: 0, opacity: 0, x: 40 }}
          transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
          className="flex h-full min-h-0 shrink-0 overflow-hidden"
        >
          <div
            className={`border-border-subtle bg-surface-0 flex h-full min-h-0 shrink-0 flex-col overflow-hidden rounded-l-2xl border-l transition-[width] duration-300 ease-out dark:bg-[#111312] ${
              expanded
                ? "w-screen sm:w-[56vw] sm:max-w-[760px]"
                : "w-screen sm:w-[360px] lg:w-[420px]"
            }`}
          >
            {/* Top tab strip matching DeepSpace side panel */}
            <div className="border-border-subtle flex h-11 shrink-0 items-center justify-between gap-2 border-b px-2.5">
              <div className="flex min-w-0 items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
                <button
                  type="button"
                  onClick={() => setActiveTab("trace")}
                  className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                    activeTab === "trace"
                      ? "bg-surface-2 text-foreground shadow-2xs dark:bg-white/[0.08]"
                      : "text-muted-foreground hover:bg-surface-1 hover:text-foreground"
                  }`}
                >
                  <Network size={13} className="text-primary shrink-0" />
                  <span>Reasoning Trace</span>
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("citations")}
                  className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                    activeTab === "citations"
                      ? "bg-surface-2 text-foreground shadow-2xs dark:bg-white/[0.08]"
                      : "text-muted-foreground hover:bg-surface-1 hover:text-foreground"
                  }`}
                >
                  <FileText size={13} className="text-primary/80 shrink-0" />
                  <span>Citations</span>
                  {activeMessage?.citations.length ? (
                    <span className="bg-foreground/[0.08] py-0.2 rounded px-1 font-mono text-[10px]">
                      {activeMessage.citations.length}
                    </span>
                  ) : null}
                </button>
              </div>

              <div className="flex shrink-0 items-center gap-1">
                <button
                  type="button"
                  onClick={() => setExpanded((prev) => !prev)}
                  aria-label={expanded ? "Restore sidebar width" : "Expand sidebar width"}
                  title={expanded ? "Restore" : "Expand"}
                  className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition"
                >
                  {expanded ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
                </button>
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="Close analytics sidebar"
                  title="Close sidebar"
                  className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition"
                >
                  <PanelRightClose size={15} />
                </button>
              </div>
            </div>

            {/* Turn switcher when multiple assistant responses have traces */}
            {traceMessages.length > 1 ? (
              <div className="border-border-subtle flex shrink-0 items-center gap-1.5 overflow-x-auto border-b px-3 py-2 text-[11px]">
                <span className="text-muted-foreground shrink-0 font-medium">Turn:</span>
                {traceMessages.map((m, idx) => {
                  const isSelected = activeMessage?.id === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setSelectedMessageId(m.id)}
                      className={`shrink-0 rounded-md border px-2 py-0.5 font-mono text-[11px] transition ${
                        isSelected
                          ? "border-primary/50 bg-primary/15 text-primary"
                          : "border-border-subtle text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      #{idx + 1}
                    </button>
                  );
                })}
              </div>
            ) : null}

            {/* Sidebar body */}
            <div className="custom-scrollbar min-h-0 flex-1 overflow-y-auto p-3.5">
              {activeTab === "trace" ? (
                activeMessage?.trace ? (
                  <ReasoningTrace
                    key={activeMessage.id}
                    trace={activeMessage.trace}
                    confidence={activeMessage.confidence}
                    defaultOpen
                  />
                ) : (
                  <div className="border-border-subtle/70 text-muted-foreground flex flex-col items-center justify-center rounded-xl border border-dashed px-5 py-12 text-center text-xs">
                    <Network size={22} className="text-primary/60 mb-3" />
                    <p className="text-foreground/80 font-semibold">Analytic Reasoning Trace</p>
                    <p className="mt-1 max-w-[240px] leading-relaxed">
                      Run a query to inspect retrieval counts, rejection reasons, strategy summary,
                      and stage timings here.
                    </p>
                  </div>
                )
              ) : activeMessage?.citations.length ? (
                <div className="space-y-2.5">
                  {activeMessage.citations.map((citation, index) => (
                    <button
                      key={`${citation.chunk_id}-${index}`}
                      type="button"
                      onClick={() =>
                        onPreviewDocument({
                          id: citation.document_id,
                          name: citation.filename || "Document",
                          page: citation.page_number ?? undefined,
                          sourceType: citation.source_type,
                          rowNumbers: citation.source_row_numbers,
                          matchedRowCount: citation.matched_row_count ?? undefined,
                        })
                      }
                      className="border-border-subtle bg-surface-1 hover:border-primary/40 hover:bg-surface-2 block w-full rounded-lg border p-3 text-left transition"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-foreground truncate text-xs font-semibold">
                          {citation.filename || "Document"}
                        </span>
                        <span className="text-primary shrink-0 font-mono text-[10px]">
                          {(citation.similarity_score * 100).toFixed(0)}%
                        </span>
                      </div>
                      {citation.page_number ? (
                        <p className="text-muted-foreground mt-0.5 font-mono text-[10px]">
                          Page {citation.page_number}
                        </p>
                      ) : null}
                      <p className="text-foreground/75 mt-1.5 line-clamp-3 text-[11px] leading-relaxed">
                        {citation.snippet}
                      </p>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="border-border-subtle/70 text-muted-foreground flex flex-col items-center justify-center rounded-xl border border-dashed px-5 py-12 text-center text-xs">
                  <FileText size={22} className="text-primary/60 mb-3" />
                  <p className="text-foreground/80 font-semibold">No Citations Yet</p>
                  <p className="mt-1 max-w-[240px] leading-relaxed">
                    Source documents and grounded snippets for the active turn will appear here.
                  </p>
                </div>
              )}
            </div>
          </div>
        </motion.aside>
      ) : null}
    </AnimatePresence>
  );
}
