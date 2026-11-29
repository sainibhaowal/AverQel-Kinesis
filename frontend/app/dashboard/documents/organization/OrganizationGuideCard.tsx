"use client";

import { useState } from "react";
import Link from "next/link";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeft, BookOpen, ChevronDown, Sparkles, type LucideIcon } from "lucide-react";

export type GuidePipelineStep = {
  step: string;
  title: string;
  detail: string;
  icon: LucideIcon;
};

export type GuideUseCaseTemplate<T = Record<string, unknown>> = {
  id: string;
  title: string;
  badge: string;
  description: string;
  whyItMatters: string;
  tags: string[];
  payload: T;
};

export function DocumentsHubBackButton() {
  return (
    <Link
      href="/dashboard/documents"
      className="theme-pill hover:border-primary/40 inline-flex items-center gap-2 !rounded-xl px-3.5 py-2 text-xs font-bold"
    >
      <ArrowLeft size={14} /> Documents Hub
    </Link>
  );
}

export default function OrganizationGuideCard<T>({
  title,
  subtitle,
  pipelineTitle,
  steps,
  templates,
  onApplyTemplate,
}: {
  title: string;
  subtitle: string;
  pipelineTitle: string;
  steps: GuidePipelineStep[];
  templates: GuideUseCaseTemplate<T>[];
  onApplyTemplate: (template: GuideUseCaseTemplate<T>) => void;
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
            <h2 className="text-foreground text-sm font-black tracking-wider uppercase">{title}</h2>
            <p className="text-muted-foreground mt-0.5 text-xs">{subtitle}</p>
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
            key="organization-guide-content"
            initial={{ opacity: 0, height: 0, y: -6 }}
            animate={{ opacity: 1, height: "auto", y: 0 }}
            exit={{ opacity: 0, height: 0, y: -6 }}
            transition={{ duration: 0.26, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="border-glass-border mt-6 space-y-6 border-t pt-6">
              <div>
                <p className="text-primary mb-3 text-[10px] font-black tracking-[0.18em] uppercase">
                  {pipelineTitle}
                </p>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {steps.map((item) => {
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
                  {templates.map((template) => (
                    <div
                      key={template.id}
                      className="border-glass-border bg-background/40 flex flex-col justify-between gap-4 rounded-xl border p-4"
                    >
                      <div className="space-y-2">
                        <div className="flex items-start justify-between gap-3">
                          <h3 className="text-foreground text-xs font-black">{template.title}</h3>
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
                        <div className="flex min-w-0 flex-wrap gap-1.5">
                          {template.tags.map((tag) => (
                            <span
                              key={tag}
                              className="bg-primary/10 text-primary rounded-md px-2 py-0.5 text-[10px] font-bold"
                            >
                              {tag}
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
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </section>
  );
}
