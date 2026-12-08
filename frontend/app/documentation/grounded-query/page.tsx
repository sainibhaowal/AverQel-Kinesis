import { DocsCards, DocsSection, DocsShell } from "../_components/DocsShell";

export default function GroundedQueryDocsPage() {
  return (
    <DocsShell
      title="Grounded Query"
      intro="Query is the retrieval-first surface for asking focused questions about documents available to your account and examining the source material behind an answer."
    >
      <DocsCards
        items={[
          {
            title: "Question and retrieval",
            body: "The selected model leads a bounded, read-only investigation through Query's document tools. It creates a task checklist, searches for evidence, and audits each task before a normal stop. Progress, tool activity, and child agents appear in the investigation timeline.",
          },
          {
            title: "Sources and citations",
            body: "Review the source references shown with a response. Check the cited document and passage for important decisions; retrieval and generated summaries can be incomplete.",
          },
          {
            title: "History and follow-up",
            body: "Use the Query interface to continue supported conversations and review saved query history available to your account.",
          },
          {
            title: "Document preparation",
            body: "Upload, inspect, and organize source files in Documents Hub. Query does not replace document processing or become a second file manager.",
          },
        ]}
      />
      <DocsSection title="Ask an ephemeral side question">
        <p>
          Choose <strong>BTW</strong> or press <code>Cmd+Shift+B</code> / <code>Ctrl+Shift+B</code>
          while a Query conversation is open. To ask about a passage, highlight it in a reply and
          choose <strong>Ask BTW</strong>. The side panel uses recent Query context and the selected
          passage when available; its questions and answers stay in the panel and do not become
          messages in the saved Query history.
        </p>
      </DocsSection>
      <DocsSection title="Review citations and previews">
        <p>
          Open a citation to see a format-aware preview of its source. PDFs and Office files
          supported by the server&apos;s LibreOffice renderer can be viewed page by page; other
          files use the matching table, media, or text preview when their content is available.
          Large CSV files load in bounded row pages so the browser does not need to display the
          whole file at once. If a visual renderer is unavailable, Query reports that and keeps the
          available format preview accessible.
        </p>
      </DocsSection>
      <DocsSection title="Control retrieval and follow-up evidence searches">
        <p>
          Choose Adaptive, Quick, Standard, Deep, or Ultra effort in Query settings. These profiles
          guide initial retrieval breadth and how thoroughly the model should investigate; they do
          not set fixed planner-round, tool-call, parallel-search, or child-agent quotas. Every
          profile can deepen retrieval through Ultra. Adaptive starts at standard breadth and
          adjusts as evidence develops. When the selected answer model supports native tool calling,
          the model decides how many useful searches, parallel independent searches, and child
          researchers to use, then audits the evidence plan before answering. Those tools search
          only the current authorized document scope, and chunk reading is limited to evidence
          already retrieved for that request. Outline and inventory questions use dedicated document
          tools rather than a precomputed keyword response. If tools are unsupported or the planner
          skips tools for a document question, Query reports the fallback and uses scoped retrieval
          to ground the answer. The investigation timeline shows live model-selection status,
          readable tool calls, bounded request/result payloads, and nested research subagents;
          retrieved passages appear as source cards, with internal chunk IDs in collapsed technical
          details. It does not render raw provider reasoning or repeated planner placeholder rows.
        </p>
        <p>
          Before a normal stop, the planner audits every planned task and enumerates material claims
          with current-turn chunk IDs (or authorized tool-result IDs for inventory/table results)
          and short exact quotes. Query checks task coverage, source scope, and quote presence, and
          requires a fresh audit if more evidence is retrieved. The selected model still judges
          whether passages entail claims; this is not an independent entailment guarantee. A global
          15-minute investigation deadline and a three-round no-progress guard stop stuck work. The
          local executor queues children beyond 8 simultaneous workers. If a safety stop occurs
          before the audit completes, Query tells the answer writer to state that coverage is
          incomplete.
        </p>
        <p>
          The investigation timeline is visible while a response is streaming and records actual
          retrieval, search, depth adjustment, chunk reading, table work, and child-agent activity
          as those steps happen. The activity panel, tool rows, Request details, and Result details
          collapse individually or together with a short motion transition; child research stays
          under its parent tool call. During a live request, the timeline identifies the current
          step in the activity panel. Model identity, answer and total token counts, context usage,
          time to first token, and streaming throughput appear together in one row below the answer.
          Provider-reported usage is used when available; otherwise the saved values are marked as
          estimates. Answer text appears as the selected provider sends stream deltas, with a live
          marker while generation continues. Query shows a concise live model-selection status and
          answer-synthesis progress, not the provider&apos;s private reasoning or generic repeated
          planner rows. The same ordered timeline and metrics are saved for new, regenerated, and
          edited turns and are restored when you reopen the conversation. If a streamed query fails,
          Query shows an error in the conversation so you can retry; failure notifications are saved
          separately when the local database is available. The full answer and citations remain in
          the normal response area. Query waits up to 30 seconds for a local SQLite write lock
          before reporting a busy-database failure.
        </p>
        <p>
          Search rows show the question being searched and whether Query used hybrid retrieval, BM25
          term matching, or embedding-vector similarity. A hybrid search runs BM25 and vector search
          and combines their ranked results when both legs return candidates, then applies the
          configured reranker when available; these internal stages do not appear as separate model
          tool calls. When a search finishes, its result details report which stages actually ran,
          their candidate counts, the embedding and reranker model names when available, and whether
          reranking was skipped or failed. Exact and high lexical-overlap searches in the same
          mode/depth reuse prior results and are marked as reused. Other repeated rows are
          additional searches chosen by the model; semantic paraphrase detection still depends on
          the plan and model. Expand a row to inspect its request, returned evidence, and source
          passages.
        </p>
        <p>
          Query gives the model a routing guide that matches the tools available for that step:
          document questions start with hybrid search; exact identifiers or conceptual misses can
          trigger focused BM25 or vector follow-ups; table questions inspect the schema before
          running a calculation; and full chunk or page reads are used when the question needs that
          context. The standalone reranker is for combining or focused re-ranking of retrieved
          candidates, since hybrid search already applies the configured reranker when available.
          The model is asked to avoid repeated or semantically overlapping searches and to report
          missing evidence. Tool selection still uses a language model, so this guidance cannot
          guarantee that every answer is correct; Query enforces document scope and reports the
          retrieval stages that ran.
        </p>
        <p>
          Query currently operates on its existing document chunk and embedding indexes, BM25 and
          hybrid retrieval, configured reranking, page text, and CSV/TSV table tools. GraphRAG,
          RAPTOR, PageIndex, late-interaction indexes, image embeddings, and other specialized
          knowledge stores are not exposed as Query tools unless their backing indexes and scoped
          services are present.
        </p>
        <p>
          On local installations, Query searches the chunks and saved embeddings from Documents Hub
          directly. A ready document does not need a separate Query index before it can be searched.
          Query compares vectors only when their saved provider, model, and dimension match the
          query embedding. If that provider or model changes, stale vectors are excluded from
          semantic ranking; the indexed ANN path does not scan all embeddings to count them, while
          the exact scan can report a count. When embedding fails or no compatible vectors remain,
          Query falls back to keyword evidence and reports a degraded state. Reprocess documents in
          Documents Hub after changing embedding providers or models. Configured reranking
          assignments are applied to Query results; if no reranker is selected, Query keeps the
          first-stage retrieval order and reports the optional reranker state. Local keyword search
          uses a rebuildable FTS5 index. Eligible local semantic search uses a persistent,
          rebuildable Qdrant Edge HNSW shard for each embedding provider, model, and dimension, with
          tenant and authorized-document filters. Query reloads and exact-rescores candidates from
          canonical Documents Hub rows. If Edge is unavailable or request filters are unsupported,
          Query uses sqlite-vec exact KNN or exact cosine scoring over authorized candidates. HNSW
          is approximate; corpus recall and latency have not yet been benchmarked on representative
          Documents Hub data. Reference-list chunks are excluded from answer evidence, confidence,
          and citations. Hybrid RRF fusion applies only when both candidate legs are available and
          applies per-document diversity capping so one long document does not crowd out other
          matching sources, surfaces matching unindexed filenames when content search returns zero
          chunks, and records a degraded-search flag in stream metadata if a reranker or retrieval
          leg falls back (shown as a subtle notice under the answer). In the Query UI, you can also
          highlight answer text to quote it into the composer, paste large text blocks as compact
          chips, expand wide Markdown tables fullscreen, and expand or collapse long sent prompts.
        </p>
      </DocsSection>
      <DocsSection title="Ask exact questions about CSV and TSV files">
        <p>
          CSV and TSV attachments use the same saved, security-scanned file in Documents Hub. If an
          accessible copy already exists, Query attaches it by its document ID without uploading a
          duplicate. After the normal Documents Hub indexing finishes, a separate Grounded Query
          worker builds a complete table index and shows its stage and progress in the composer.
        </p>
        <p>
          Grounded Query accepts tables up to 25 MiB, 1,000,000 data rows, and 256 columns. It
          rejects malformed or over-limit files instead of silently leaving rows out. Ask for
          calculations such as counts, sums, averages, filters, sorting, or grouped results. The
          planner chooses the table tools, prepares the operation from the schema, and validation
          runs it against the full indexed table; retrieval supplies explanations and source
          context. The model that plans a table operation receives the schema, not every table cell.
        </p>
        <p>
          Answers cite the file and show the matching-row count plus source-row examples. Open a
          citation to inspect the table, page through 100 rows, or jump directly to a source row.
          Row 1 contains the column names.
        </p>
      </DocsSection>
      <DocsSection title="How to get better results">
        <ol className="list-decimal space-y-2 pl-6">
          <li>Make sure the relevant file has completed processing in Documents Hub.</li>
          <li>
            Ask one clear question and name a document, date, or subject when that helps narrow
            context.
          </li>
          <li>
            Check the cited passages and ask a follow-up if the evidence is incomplete or ambiguous.
          </li>
          <li>
            For work that needs broader research, drafting, analysis, notes, or tools, continue in
            DeepSpace.
          </li>
        </ol>
      </DocsSection>
      <DocsSection title="Choose a model and attach files">
        <ol className="list-decimal space-y-2 pl-6">
          <li>
            Search the model menu and choose an available chat model under its provider. Each
            provider row shows its icon, and opening another provider closes the current one.
          </li>
          <li>
            Use the paperclip to upload files. They follow the normal Documents Hub security and
            indexing process. Uploads continue while you move between pages in the same open app
            window or browser tab. Documents Hub shows the in-progress upload live, then replaces it
            with the saved document and its normal indexing status after acceptance. The temporary
            upload row is not restored after a full page reload. Wait until each file shows Ready
            before sending your question.
          </li>
          <li>
            Attachments are included with the selected document or Qel Connect scope, and answers
            continue to use the existing grounded retrieval and citation path.
          </li>
          <li>
            While an answer is streaming, send another prompt to add it to the session queue. You
            can pause or resume the queue, remove queued prompts, or stop the current answer. Queued
            prompts are limited to 20. If an answer fails, the queue pauses and keeps that prompt
            available to retry before later prompts continue. Queued prompts are cleared when you
            switch conversations and are not saved across page sessions.
          </li>
        </ol>
        <p className="text-muted-foreground mt-3 text-sm">
          Removing an attachment from the composer only detaches it from that query. The uploaded
          source remains in Documents Hub, where its existing retention and deletion controls apply.
        </p>
        <p className="text-muted-foreground mt-3 text-sm">
          Use the optional <strong>Web On/Off</strong> toggle in the Query composer to allow{" "}
          <code>web_search</code> for a turn (disabled by default); returned links render in tabbed{" "}
          <strong>All / Web / Images / News</strong> views. Query also supports{" "}
          <code>radar-chart</code>, <code>gauge-chart</code>, and <code>stat-row</code> visuals and
          shared rich <code>card</code> / <code>widget</code> blocks. Press <code>Cmd+K</code> /{" "}
          <code>Ctrl+K</code> anywhere for quick navigation across chats, documents, sources,
          providers, and settings.
        </p>
      </DocsSection>
      <DocsSection title="Limits and availability">
        <p>
          Answer quality depends on the source content, extraction/OCR, indexing, retrieval
          settings, and configured model provider. A citation shows what the answer references; it
          does not prove that the source itself is correct or that the response is complete.
          Provider and search failures may make some paths unavailable. CSV and TSV files above the
          published size, row, or column limits, or with malformed rows, are rejected and must be
          corrected before Query can use them.
        </p>
        <p>
          Local OCR uses RapidOCR with PP-OCRv5 through CPU ONNX Runtime. If its models are missing,
          use <strong>Install</strong> in the Retrieval Runtime card; Query downloads and checks the
          detector and recognizer into the local app models folder before reporting OCR ready.
        </p>
      </DocsSection>
      <DocsSection title="Query is not DeepSpace">
        <p>
          Query is optimized for retrieval-first questions over source documents. DeepSpace is a
          separate broader conversation workspace with its own working Library and optional
          research, sandbox, schedule, memory, and connector capabilities. Documents Hub remains the
          home for source document lifecycle and organization.
        </p>
      </DocsSection>
    </DocsShell>
  );
}
