"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  BellRing,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  FileCheck2,
  Lock,
  Send,
  ShieldAlert,
  Sparkles,
  Workflow,
} from "lucide-react";

export type WebhookUseCaseTemplate = {
  id: string;
  title: string;
  badge: string;
  description: string;
  endpointUrl: string;
  eventTypes: string[];
  whyItMatters: string;
};

export const WEBHOOK_USE_CASE_TEMPLATES: WebhookUseCaseTemplate[] = [
  {
    id: "automation",
    title: "n8n / Make / Zapier Workflow",
    badge: "Post-Indexing",
    description:
      "Trigger downstream extraction, CRM sync, or invoice approval the instant a document finishes indexing.",
    endpointUrl: "https://automation.example.com/webhook/averqel-documents",
    eventTypes: ["document.indexed"],
    whyItMatters: "Your external workflow runs within seconds of indexing without polling.",
  },
  {
    id: "ops-alerts",
    title: "Slack / Teams Failure Escalation",
    badge: "Ops & Compliance",
    description:
      "Notify engineering or compliance channels immediately when OCR, parsing, or ingestion fails.",
    endpointUrl: "https://hooks.example.com/services/averqel-doc-alerts",
    eventTypes: ["document.failed"],
    whyItMatters: "Catches unreadable PDFs or corrupt uploads before users miss search results.",
  },
  {
    id: "erp-audit",
    title: "ERP / External DMS Lifecycle Sync",
    badge: "Audit Trail",
    description:
      "Stream every status transition (queued, processing, indexed, failed) into an external audit or ERP store.",
    endpointUrl: "https://api.example.com/integrations/averqel/doc-events",
    eventTypes: ["document.indexed", "document.failed", "document.status.updated"],
    whyItMatters: "Keeps external records synchronized with Documents Hub state in real time.",
  },
  {
    id: "local-dev",
    title: "Local Desktop / Dev Receiver",
    badge: "Local Dev",
    description:
      "Test signed webhook payloads against a local listener during development (HTTP allowed in local/dev).",
    endpointUrl: "http://127.0.0.1:8787/webhooks/documents",
    eventTypes: ["document.indexed", "document.status.updated"],
    whyItMatters: "Lets you inspect headers, verify HMAC signatures, and test retries locally.",
  },
];

const PIPELINE_STEPS = [
  {
    step: "01",
    title: "Document Event",
    detail: "Fires on indexed, failed, or status updates.",
    icon: FileCheck2,
  },
  {
    step: "02",
    title: "HMAC-SHA256 Sign",
    detail: "Signed with your secret (timestamp + raw body).",
    icon: Lock,
  },
  {
    step: "03",
    title: "Signed HTTP POST",
    detail: "Sent via HTTPS in production (HTTP allowed in dev).",
    icon: Send,
  },
  {
    step: "04",
    title: "Auto-Retry & Audit",
    detail: "Up to 5 retries with full Retry Timeline.",
    icon: Activity,
  },
];

const SAMPLE_PAYLOAD = `{
  "event_id": "evt_0195c8a2-7b4d-7f10-a91e-3f4a1c2d9e01",
  "type": "document.indexed",
  "resource": "document",
  "data": {
    "document_id": "doc_0195c8a1-9022-7c01-b812-0a9f2d8e4410",
    "filename": "Q4-2026-invoice.pdf",
    "status": "indexed",
    "chunk_count": 18
  }
}`;

export default function WebhookGuideSection({
  onApplyTemplate,
}: {
  onApplyTemplate: (template: WebhookUseCaseTemplate) => void;
}) {
  const [open, setOpen] = useState(false);

  return (
    <section className="theme-panel p-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="bg-primary/10 text-primary flex h-10 w-10 shrink-0 items-center justify-center rounded-xl">
            <BookOpen size={18} />
          </div>
          <div>
            <h2 className="text-foreground text-sm font-black tracking-wider uppercase">
              How Webhooks Work &amp; Use Cases
            </h2>
            <p className="text-muted-foreground mt-0.5 text-xs">
              End-to-end delivery pipeline, HMAC signing, and 1-click realistic templates.
            </p>
          </div>
        </div>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((current) => !current)}
          className="theme-pill flex items-center gap-2 !rounded-xl px-4 py-2 text-xs font-bold"
        >
          <Sparkles size={13} className="text-primary" />
          {open ? "Hide Guide & Examples" : "Show Guide & Examples"}
          <ChevronDown size={14} className={`transition-transform ${open ? "rotate-180" : ""}`} />
        </button>
      </div>

      <AnimatePresence initial={false}>
        {open ? (
          <motion.div
            key="webhook-guide-content"
            initial={{ opacity: 0, height: 0, y: -6 }}
            animate={{ opacity: 1, height: "auto", y: 0 }}
            exit={{ opacity: 0, height: 0, y: -6 }}
            transition={{ duration: 0.26, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="border-glass-border mt-6 space-y-6 border-t pt-6">
              {/* 4-Step Pipeline */}
              <div>
                <p className="text-primary mb-3 text-[10px] font-black tracking-[0.18em] uppercase">
                  End-to-End Delivery Pipeline
                </p>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {PIPELINE_STEPS.map((item) => {
                    const Icon = item.icon;
                    return (
                      <div
                        key={item.step}
                        className="border-glass-border bg-background/40 rounded-xl border p-4"
                      >
                        <div className="flex items-center justify-between">
                          <span className="text-primary text-[10px] font-black tracking-widest uppercase">
                            Step {item.step}
                          </span>
                          <Icon size={15} className="text-primary" />
                        </div>
                        <h3 className="text-foreground mt-2 text-xs font-black">{item.title}</h3>
                        <p className="text-muted-foreground mt-1 text-xs leading-relaxed">
                          {item.detail}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* 4 Use-Case Cards */}
              <div>
                <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                  <p className="text-primary text-[10px] font-black tracking-[0.18em] uppercase">
                    Use Case Templates — Click &ldquo;Use Example&rdquo; to Pre-Fill Form Above
                  </p>
                  <span className="text-muted-foreground text-xs">
                    HTTPS required in production · HTTP allowed in local/dev
                  </span>
                </div>
                <div className="grid gap-4 md:grid-cols-2">
                  {WEBHOOK_USE_CASE_TEMPLATES.map((template) => (
                    <div
                      key={template.id}
                      className="border-glass-border bg-background/40 flex flex-col justify-between gap-4 rounded-xl border p-4"
                    >
                      <div className="space-y-2.5">
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-center gap-2">
                            {template.id === "ops-alerts" ? (
                              <ShieldAlert size={15} className="text-amber-500" />
                            ) : template.id === "automation" ? (
                              <Workflow size={15} className="text-primary" />
                            ) : template.id === "erp-audit" ? (
                              <BellRing size={15} className="text-blue-500" />
                            ) : (
                              <CheckCircle2 size={15} className="text-emerald-500" />
                            )}
                            <h3 className="text-foreground text-xs font-black">{template.title}</h3>
                          </div>
                          <span className="border-glass-border text-muted-foreground shrink-0 rounded-lg border px-2.5 py-0.5 text-[10px] font-bold">
                            {template.badge}
                          </span>
                        </div>
                        <p className="text-muted-foreground text-xs leading-relaxed">
                          {template.description}
                        </p>
                        <p className="text-foreground/80 text-xs">
                          <span className="font-bold">Why:</span> {template.whyItMatters}
                        </p>
                        <code className="bg-background/70 border-glass-border text-foreground/85 block truncate rounded-lg border px-3 py-2 text-[11px]">
                          {template.endpointUrl}
                        </code>
                      </div>

                      <div className="border-glass-border/60 flex items-center justify-between gap-3 border-t pt-3">
                        <div className="flex min-w-0 flex-wrap gap-1.5">
                          {template.eventTypes.map((evt) => (
                            <span
                              key={evt}
                              className="bg-primary/10 text-primary rounded-md px-2 py-0.5 text-[10px] font-bold"
                            >
                              {evt}
                            </span>
                          ))}
                        </div>
                        <button
                          type="button"
                          onClick={() => onApplyTemplate(template)}
                          className="theme-pill hover:border-primary/40 shrink-0 !rounded-xl px-3.5 py-1.5 text-[11px] font-black uppercase"
                        >
                          Use Example
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Payload & Security */}
              <div className="grid gap-4 lg:grid-cols-2">
                <div className="border-glass-border bg-background/40 rounded-xl border p-4">
                  <p className="text-primary mb-2.5 text-[10px] font-black tracking-[0.18em] uppercase">
                    Example Signed JSON Payload
                  </p>
                  <pre className="bg-background/70 border-glass-border text-foreground/90 overflow-x-auto rounded-lg border p-3 text-[11px] leading-relaxed">
                    {SAMPLE_PAYLOAD}
                  </pre>
                </div>
                <div className="border-glass-border bg-background/40 rounded-xl border p-4">
                  <p className="text-primary mb-2.5 text-[10px] font-black tracking-[0.18em] uppercase">
                    Production Security Checklist
                  </p>
                  <ul className="text-muted-foreground space-y-2.5 text-xs leading-relaxed">
                    <li>
                      <strong className="text-foreground">1. Verify HMAC signature:</strong> Compute{" "}
                      <code>sha256=HMAC(secret, timestamp + &quot;.&quot; + raw_body)</code>.
                    </li>
                    <li>
                      <strong className="text-foreground">2. Deduplicate by event_id:</strong>{" "}
                      Retries keep the same <code>event_id</code> for idempotent handling.
                    </li>
                    <li>
                      <strong className="text-foreground">3. Auto-circuit-breaker:</strong> Pauses
                      automatically after 10 consecutive failures with a visible reason.
                    </li>
                    <li>
                      <strong className="text-foreground">4. Test safely:</strong> Click{" "}
                      <strong>Test</strong> on any configured webhook to queue a targeted test
                      delivery.
                    </li>
                  </ul>
                </div>
              </div>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </section>
  );
}
