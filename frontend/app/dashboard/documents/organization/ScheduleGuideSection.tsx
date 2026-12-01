"use client";

import { useState } from "react";
import Link from "next/link";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  BookOpen,
  CalendarClock,
  ChevronDown,
  Clock3,
  FolderKanban,
  Play,
  Sparkles,
  WandSparkles,
} from "lucide-react";

export type ScheduleUseCaseTemplate = {
  id: string;
  title: string;
  badge: string;
  description: string;
  whyItMatters: string;
  name: string;
  cadence: "interval" | "hourly" | "daily" | "weekly";
  intervalSeconds: string;
  runTime: string;
  weekday: string;
  timezone: string;
};

export const SCHEDULE_USE_CASE_TEMPLATES: ScheduleUseCaseTemplate[] = [
  {
    id: "hourly-triage",
    title: "Hourly Inbox Triage",
    badge: "Every hour",
    description:
      "Automatically tag and file newly uploaded PDFs, invoices, and reports at the top of every hour.",
    whyItMatters: "Keeps Documents Hub organized continuously without manual clicking.",
    name: "Hourly Inbox Triage",
    cadence: "hourly",
    intervalSeconds: "3600",
    runTime: "09:00",
    weekday: "0",
    timezone: "UTC",
  },
  {
    id: "daily-compliance",
    title: "Daily Morning Compliance Sweep",
    badge: "Daily · 09:00",
    description:
      "Run all enabled classification rules every morning so overnight batch imports are categorized before work starts.",
    whyItMatters: "Ideal for teams syncing overnight exports or shared drives.",
    name: "Daily Morning Compliance Sweep",
    cadence: "daily",
    intervalSeconds: "3600",
    runTime: "09:00",
    weekday: "0",
    timezone: "UTC",
  },
  {
    id: "weekly-finance",
    title: "Weekly Finance & Archive Rollup",
    badge: "Weekly · Mon 08:00",
    description:
      "Run a weekly Monday morning pass over contracts, tax documents, and finance folders.",
    whyItMatters: "Ensures nothing slips past weekly audit and archival folders.",
    name: "Weekly Finance Rollup",
    cadence: "weekly",
    intervalSeconds: "3600",
    runTime: "08:00",
    weekday: "0",
    timezone: "UTC",
  },
  {
    id: "fast-interval",
    title: "15-Minute High-Frequency Sync",
    badge: "Every 900s",
    description:
      "Re-evaluate classification rules every 15 minutes for active drop folders and high-volume ingestion.",
    whyItMatters: "Fast turnaround when documents arrive continuously throughout the day.",
    name: "15-Minute Rapid Classification",
    cadence: "interval",
    intervalSeconds: "900",
    runTime: "09:00",
    weekday: "0",
    timezone: "UTC",
  },
];

const PIPELINE_STEPS = [
  {
    step: "01",
    title: "Set Cadence & Timezone",
    detail: "Choose hourly, daily, weekly, or a custom interval.",
    icon: Clock3,
  },
  {
    step: "02",
    title: "Target Classification Rules",
    detail: "Run all enabled rules or pick specific tagging/folder rules.",
    icon: WandSparkles,
  },
  {
    step: "03",
    title: "Auto-Run or Run Now",
    detail: "Desktop poller & worker run due schedules automatically.",
    icon: Play,
  },
  {
    step: "04",
    title: "Audit & History",
    detail: "Inspect matched, applied, and failed counts per run.",
    icon: Activity,
  },
];

export default function ScheduleGuideSection({
  enabledRuleCount,
  onApplyTemplate,
}: {
  enabledRuleCount: number;
  onApplyTemplate: (template: ScheduleUseCaseTemplate) => void;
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
              How Automation Schedules Work &amp; Use Cases
            </h2>
            <p className="text-muted-foreground mt-0.5 text-xs">
              Recurring classification pipeline, desktop auto-dispatch, and 1-click schedule
              templates.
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
            key="schedule-guide-content"
            initial={{ opacity: 0, height: 0, y: -6 }}
            animate={{ opacity: 1, height: "auto", y: 0 }}
            exit={{ opacity: 0, height: 0, y: -6 }}
            transition={{ duration: 0.26, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="border-glass-border mt-6 space-y-6 border-t pt-6">
              {enabledRuleCount === 0 ? (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs">
                  <div className="flex items-center gap-2.5">
                    <FolderKanban size={16} className="shrink-0 text-amber-500" />
                    <p className="text-foreground">
                      <strong>No enabled classification rules yet.</strong> Schedules run your
                      classification rules — create at least one rule so scheduled runs have actions
                      to apply.
                    </p>
                  </div>
                  <Link
                    href="/dashboard/documents/organization/classification-rules"
                    className="theme-pill shrink-0 !rounded-xl px-3.5 py-1.5 text-[11px] font-black uppercase"
                  >
                    Open Classification Rules
                  </Link>
                </div>
              ) : null}

              <div>
                <p className="text-primary mb-3 text-[10px] font-black tracking-[0.18em] uppercase">
                  End-to-End Automation Pipeline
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

              <div>
                <p className="text-primary mb-3 text-[10px] font-black tracking-[0.18em] uppercase">
                  Use Case Templates — Click &ldquo;Use Example&rdquo; to Pre-Fill Form Above
                </p>
                <div className="grid gap-4 md:grid-cols-2">
                  {SCHEDULE_USE_CASE_TEMPLATES.map((template) => (
                    <div
                      key={template.id}
                      className="border-glass-border bg-background/40 flex flex-col justify-between gap-4 rounded-xl border p-4"
                    >
                      <div className="space-y-2">
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-center gap-2">
                            <CalendarClock size={15} className="text-primary" />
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
                      </div>

                      <div className="border-glass-border/60 flex items-center justify-between gap-3 border-t pt-3">
                        <span className="bg-primary/10 text-primary rounded-md px-2 py-0.5 text-[10px] font-bold">
                          {template.cadence} · {template.timezone}
                        </span>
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
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </section>
  );
}
