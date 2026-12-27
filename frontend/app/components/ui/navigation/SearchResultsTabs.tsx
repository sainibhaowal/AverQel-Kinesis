"use client";

import { useMemo, useState } from "react";
import { ExternalLink, Globe, Image as ImageIcon, Newspaper, X } from "lucide-react";

export interface SearchResultEntry {
  title: string;
  url: string;
  snippet?: string;
  source?: string;
  imageUrl?: string;
  publishedAt?: string;
  category?: "web" | "images" | "news";
}

interface SearchResultsTabsProps {
  results: SearchResultEntry[];
  className?: string;
}

type TabKey = "all" | "web" | "images" | "news";

function getDomain(rawUrl: string): string {
  try {
    return new URL(rawUrl).hostname.replace(/^www\./, "");
  } catch {
    return rawUrl;
  }
}

function classifyResult(item: SearchResultEntry): "web" | "images" | "news" {
  if (item.category) return item.category;
  const src = (item.source || "").toLowerCase();
  if (item.imageUrl || src.includes("image")) return "images";
  if (item.publishedAt || src.includes("news")) return "news";
  return "web";
}

export function SearchResultsTabs({ results, className = "" }: SearchResultsTabsProps) {
  const [activeTab, setActiveTab] = useState<TabKey>("all");
  const [lightboxImage, setLightboxImage] = useState<SearchResultEntry | null>(null);

  const normalized = useMemo(
    () =>
      results
        .filter((item) => Boolean(item.url || item.title))
        .map((item) => ({
          ...item,
          resolvedCategory: classifyResult(item),
          domain: getDomain(item.url),
        })),
    [results],
  );

  const counts = useMemo(() => {
    const web = normalized.filter((r) => r.resolvedCategory === "web").length;
    const images = normalized.filter(
      (r) => r.resolvedCategory === "images" || Boolean(r.imageUrl),
    ).length;
    const news = normalized.filter((r) => r.resolvedCategory === "news").length;
    return { all: normalized.length, web, images, news };
  }, [normalized]);

  const visible = useMemo(() => {
    if (activeTab === "all") return normalized;
    if (activeTab === "images") {
      return normalized.filter((r) => r.resolvedCategory === "images" || Boolean(r.imageUrl));
    }
    return normalized.filter((r) => r.resolvedCategory === activeTab);
  }, [activeTab, normalized]);

  if (normalized.length === 0) return null;

  const tabs: { key: TabKey; label: string; count: number; icon: typeof Globe }[] = [
    { key: "all", label: "All", count: counts.all, icon: Globe },
    { key: "web", label: "Web", count: counts.web, icon: Globe },
    ...(counts.images > 0
      ? [{ key: "images" as const, label: "Images", count: counts.images, icon: ImageIcon }]
      : []),
    ...(counts.news > 0
      ? [{ key: "news" as const, label: "News", count: counts.news, icon: Newspaper }]
      : []),
  ];

  return (
    <div
      className={`border-glass-border bg-background/60 rounded-2xl border p-3 ${className}`}
      data-testid="search-results-tabs"
    >
      <div className="border-glass-border mb-3 flex flex-wrap items-center gap-1.5 border-b pb-2">
        {tabs.map(({ key, label, count, icon: Icon }) => {
          const active = activeTab === key;
          return (
            <button
              key={key}
              type="button"
              onClick={() => setActiveTab(key)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                active
                  ? "bg-primary/15 text-primary border-primary/30 border"
                  : "text-muted-foreground hover:bg-foreground/5 hover:text-foreground border border-transparent"
              }`}
            >
              <Icon size={12} />
              <span>{label}</span>
              <span className="tabular-nums opacity-65">{count}</span>
            </button>
          );
        })}
      </div>

      {activeTab === "images" ? (
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
          {visible.map((item, idx) => (
            <button
              key={`${item.url}-${idx}`}
              type="button"
              onClick={() => setLightboxImage(item)}
              className="border-glass-border bg-foreground/[0.02] group hover:border-primary/40 overflow-hidden rounded-xl border text-left transition"
            >
              {item.imageUrl ? (
                <img
                  src={item.imageUrl}
                  alt={item.title}
                  className="h-24 w-full object-cover transition group-hover:scale-[1.03]"
                />
              ) : null}
              <div className="p-2">
                <p className="text-foreground line-clamp-1 text-xs font-semibold">{item.title}</p>
                <p className="text-muted-foreground truncate text-[10px]">{item.domain}</p>
              </div>
            </button>
          ))}
        </div>
      ) : (
        <div className="grid gap-2 sm:grid-cols-2">
          {visible.map((item, idx) => (
            <a
              key={`${item.url}-${idx}`}
              href={item.url}
              target="_blank"
              rel="noreferrer noopener"
              className="border-glass-border bg-foreground/[0.02] hover:border-primary/35 hover:bg-primary/[0.04] group flex flex-col justify-between gap-1.5 rounded-xl border p-3 transition"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex min-w-0 items-center gap-1.5">
                  <span className="bg-primary/10 text-primary flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-[10px] font-bold uppercase">
                    {item.domain.slice(0, 1) || "W"}
                  </span>
                  <span className="text-muted-foreground truncate text-[11px] font-medium">
                    {item.domain}
                  </span>
                </div>
                <ExternalLink
                  size={12}
                  className="text-muted-foreground group-hover:text-primary shrink-0 transition"
                />
              </div>
              <p className="text-foreground group-hover:text-primary line-clamp-1 text-xs font-bold transition">
                {item.title || item.url}
              </p>
              {item.snippet ? (
                <p className="text-muted-foreground line-clamp-2 text-[11px] leading-relaxed">
                  {item.snippet}
                </p>
              ) : null}
              {item.publishedAt ? (
                <p className="text-muted-foreground/75 text-[10px]">{item.publishedAt}</p>
              ) : null}
            </a>
          ))}
        </div>
      )}

      {lightboxImage ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
          onClick={() => setLightboxImage(null)}
        >
          <div
            className="border-glass-border bg-background relative max-w-xl rounded-2xl border p-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setLightboxImage(null)}
              aria-label="Close image preview"
              className="text-muted-foreground hover:text-foreground absolute top-3 right-3 rounded-lg p-1"
            >
              <X size={16} />
            </button>
            {lightboxImage.imageUrl ? (
              <img
                src={lightboxImage.imageUrl}
                alt={lightboxImage.title}
                className="max-h-[65vh] w-full rounded-xl object-contain"
              />
            ) : null}
            <div className="mt-3 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <p className="text-foreground truncate text-sm font-bold">{lightboxImage.title}</p>
                <p className="text-muted-foreground truncate text-xs">{lightboxImage.url}</p>
              </div>
              <a
                href={lightboxImage.url}
                target="_blank"
                rel="noreferrer noopener"
                className="bg-primary text-primary-foreground shrink-0 rounded-lg px-3 py-1.5 text-xs font-bold"
              >
                Open
              </a>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
