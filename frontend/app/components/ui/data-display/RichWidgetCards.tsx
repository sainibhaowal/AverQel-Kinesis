"use client";

import { useState } from "react";
import {
  ArrowUpRight,
  Check,
  Cloud,
  CloudRain,
  Droplets,
  Github,
  Heart,
  MessageCircle,
  Repeat2,
  Sparkles,
  Star,
  Sun,
  User,
  Wind,
} from "lucide-react";

import { CalendarEventCard, type CalendarEventData } from "./CalendarEventCard";
import { EmailComposeCard, type EmailComposeData } from "./EmailComposeCard";

export type SharedWidgetType =
  | "email-compose"
  | "calendar-event"
  | "weather-card"
  | "twitter-card"
  | "pricing-card"
  | "github-stars-button"
  | "author-tooltip"
  | "holo-card"
  | "raised-button";

export interface WeatherCardData {
  location: string;
  temperature: string | number;
  unit?: string;
  condition: string;
  high?: string | number;
  low?: string | number;
  humidity?: string | number;
  wind?: string;
  forecast?: Array<{ day: string; temp: string | number; condition?: string }>;
}

export interface TwitterCardData {
  authorName: string;
  handle: string;
  avatarUrl?: string;
  content: string;
  timestamp?: string;
  likes?: number | string;
  retweets?: number | string;
  replies?: number | string;
  url?: string;
}

export interface PricingCardData {
  tier: string;
  price: string;
  interval?: string;
  description?: string;
  features: string[];
  highlighted?: boolean;
  ctaLabel?: string;
  ctaHref?: string;
}

export interface GitHubStarsButtonData {
  repo: string;
  stars: number | string;
  label?: string;
  href?: string;
}

export interface AuthorTooltipData {
  name: string;
  role?: string;
  handle?: string;
  bio?: string;
  avatarUrl?: string;
  href?: string;
}

export interface HoloCardData {
  title: string;
  subtitle?: string;
  badge?: string;
  description: string;
  metrics?: Array<{ label: string; value: string | number }>;
  href?: string;
}

export interface RaisedButtonData {
  label: string;
  href?: string;
  variant?: "primary" | "secondary";
  description?: string;
}

export type ParsedSharedWidget =
  | { kind: "email-compose"; data: EmailComposeData }
  | { kind: "calendar-event"; data: CalendarEventData }
  | { kind: "weather-card"; data: WeatherCardData }
  | { kind: "twitter-card"; data: TwitterCardData }
  | { kind: "pricing-card"; data: PricingCardData }
  | { kind: "github-stars-button"; data: GitHubStarsButtonData }
  | { kind: "author-tooltip"; data: AuthorTooltipData }
  | { kind: "holo-card"; data: HoloCardData }
  | { kind: "raised-button"; data: RaisedButtonData };

function safeHref(raw?: unknown): string | undefined {
  if (typeof raw !== "string") return undefined;
  const trimmed = raw.trim();
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  return undefined;
}

function asString(value: unknown, fallback = ""): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return fallback;
}

function asStringArray(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value.map((v) => asString(v).trim()).filter(Boolean);
  }
  if (typeof value === "string" && value.trim()) {
    return value
      .split(",")
      .map((v) => v.trim())
      .filter(Boolean);
  }
  return [];
}

export function WeatherCard({ data }: { data: WeatherCardData }) {
  const condLower = data.condition.toLowerCase();
  const Icon = condLower.includes("rain") ? CloudRain : condLower.includes("cloud") ? Cloud : Sun;

  return (
    <div
      data-testid="weather-card"
      className="border-glass-border my-3 overflow-hidden rounded-2xl border bg-gradient-to-br from-sky-500/12 via-cyan-500/5 to-transparent p-4 shadow-sm"
    >
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-muted-foreground text-xs font-medium">{data.location}</div>
          <div className="text-foreground mt-1 flex items-baseline gap-1 text-3xl font-bold tracking-tight">
            <span>{data.temperature}</span>
            <span className="text-lg font-semibold">{data.unit || "°C"}</span>
          </div>
          <div className="text-foreground/80 mt-0.5 text-xs font-medium">{data.condition}</div>
        </div>
        <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-sky-500/15 text-sky-400">
          <Icon size={22} />
        </div>
      </div>

      {(data.high !== undefined ||
        data.low !== undefined ||
        data.humidity !== undefined ||
        data.wind) && (
        <div className="text-muted-foreground mt-3 flex flex-wrap gap-3 border-t border-black/10 pt-2.5 text-[11px] dark:border-white/10">
          {data.high !== undefined && <span>H: {data.high}°</span>}
          {data.low !== undefined && <span>L: {data.low}°</span>}
          {data.humidity !== undefined && (
            <span className="inline-flex items-center gap-1">
              <Droplets size={12} /> {data.humidity}
            </span>
          )}
          {data.wind && (
            <span className="inline-flex items-center gap-1">
              <Wind size={12} /> {data.wind}
            </span>
          )}
        </div>
      )}

      {data.forecast && data.forecast.length > 0 && (
        <div className="mt-3 grid grid-cols-3 gap-2 sm:grid-cols-5">
          {data.forecast.slice(0, 5).map((item, idx) => (
            <div
              key={`${item.day}-${idx}`}
              className="rounded-lg border border-black/10 bg-black/[0.03] px-2 py-1.5 text-center text-[11px] dark:border-white/10 dark:bg-white/[0.04]"
            >
              <div className="text-muted-foreground font-medium">{item.day}</div>
              <div className="text-foreground font-semibold">{item.temp}°</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function TwitterCard({ data }: { data: TwitterCardData }) {
  const href = safeHref(data.url);
  return (
    <div
      data-testid="twitter-card"
      className="border-glass-border bg-surface-1/80 my-3 rounded-2xl border p-4 shadow-sm"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-sky-500/15 font-bold text-sky-400">
            {data.authorName.slice(0, 1).toUpperCase() || "X"}
          </div>
          <div>
            <div className="text-foreground text-sm font-semibold">{data.authorName}</div>
            <div className="text-muted-foreground text-xs">
              @{data.handle.replace(/^@/, "")}
              {data.timestamp ? ` · ${data.timestamp}` : ""}
            </div>
          </div>
        </div>
        {href && (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-muted-foreground hover:text-foreground rounded-lg p-1"
            aria-label="Open post"
          >
            <ArrowUpRight size={15} />
          </a>
        )}
      </div>

      <p className="text-foreground/90 mt-3 text-sm leading-relaxed whitespace-pre-wrap">
        {data.content}
      </p>

      {(data.replies !== undefined || data.retweets !== undefined || data.likes !== undefined) && (
        <div className="text-muted-foreground mt-3 flex items-center gap-5 border-t border-black/10 pt-2.5 text-xs dark:border-white/10">
          {data.replies !== undefined && (
            <span className="inline-flex items-center gap-1">
              <MessageCircle size={13} /> {data.replies}
            </span>
          )}
          {data.retweets !== undefined && (
            <span className="inline-flex items-center gap-1">
              <Repeat2 size={13} /> {data.retweets}
            </span>
          )}
          {data.likes !== undefined && (
            <span className="inline-flex items-center gap-1">
              <Heart size={13} /> {data.likes}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

export function PricingCard({ data }: { data: PricingCardData }) {
  const href = safeHref(data.ctaHref);
  return (
    <div
      data-testid="pricing-card"
      className={`my-3 rounded-2xl border p-5 shadow-sm ${
        data.highlighted
          ? "border-primary/50 bg-primary/[0.06]"
          : "border-glass-border bg-surface-1/80"
      }`}
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-foreground text-base font-bold">{data.tier}</span>
        {data.highlighted && (
          <span className="bg-primary/15 text-primary rounded-full px-2.5 py-0.5 text-[10px] font-bold tracking-wider uppercase">
            Recommended
          </span>
        )}
      </div>
      <div className="mt-2 flex items-baseline gap-1">
        <span className="text-foreground text-3xl font-bold">{data.price}</span>
        {data.interval && <span className="text-muted-foreground text-xs">/ {data.interval}</span>}
      </div>
      {data.description && (
        <p className="text-muted-foreground mt-1.5 text-xs">{data.description}</p>
      )}
      {data.features.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {data.features.map((feat, idx) => (
            <li key={idx} className="text-foreground/85 flex items-center gap-2 text-xs">
              <Check size={13} className="shrink-0 text-emerald-500" />
              <span>{feat}</span>
            </li>
          ))}
        </ul>
      )}
      {data.ctaLabel && (
        <div className="mt-4">
          {href ? (
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="bg-primary text-primary-foreground inline-flex w-full items-center justify-center rounded-xl px-4 py-2 text-xs font-semibold transition-opacity hover:opacity-90"
            >
              {data.ctaLabel}
            </a>
          ) : (
            <span className="bg-primary/15 text-primary inline-flex w-full items-center justify-center rounded-xl px-4 py-2 text-xs font-semibold">
              {data.ctaLabel}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

export function GitHubStarsButton({ data }: { data: GitHubStarsButtonData }) {
  const [starred, setStarred] = useState(false);
  const href = safeHref(data.href) || `https://github.com/${data.repo.replace(/^\/+/, "")}`;

  return (
    <div data-testid="github-stars-button" className="my-2 inline-flex items-center gap-2">
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        className="border-glass-border bg-surface-1 hover:border-primary/40 inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold shadow-sm transition-all"
      >
        <Github size={15} />
        <span className="text-foreground">{data.label || data.repo}</span>
        <span className="bg-foreground/[0.06] text-foreground/80 inline-flex items-center gap-1 rounded-lg px-2 py-0.5 font-mono text-[11px]">
          <Star size={11} className={starred ? "fill-amber-400 text-amber-400" : ""} />
          {data.stars}
        </span>
      </a>
      <button
        type="button"
        onClick={() => setStarred((s) => !s)}
        className="border-glass-border text-muted-foreground hover:text-foreground rounded-xl border px-2.5 py-2 text-[11px] font-medium"
      >
        {starred ? "Starred" : "Star"}
      </button>
    </div>
  );
}

export function AuthorTooltip({ data }: { data: AuthorTooltipData }) {
  const href = safeHref(data.href);
  return (
    <div
      data-testid="author-tooltip"
      className="border-glass-border bg-surface-1/85 my-2 inline-flex max-w-md items-start gap-3 rounded-2xl border p-3.5 shadow-sm"
    >
      <div className="bg-primary/12 text-primary flex h-9 w-9 shrink-0 items-center justify-center rounded-full">
        <User size={16} />
      </div>
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="text-foreground text-sm font-semibold">{data.name}</span>
          {data.handle && (
            <span className="text-muted-foreground text-xs">@{data.handle.replace(/^@/, "")}</span>
          )}
        </div>
        {data.role && <div className="text-primary text-[11px] font-medium">{data.role}</div>}
        {data.bio && (
          <p className="text-muted-foreground mt-1 text-xs leading-relaxed">{data.bio}</p>
        )}
        {href && (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-primary mt-1.5 inline-flex items-center gap-1 text-[11px] font-medium hover:underline"
          >
            View profile <ArrowUpRight size={11} />
          </a>
        )}
      </div>
    </div>
  );
}

export function HoloCard({ data }: { data: HoloCardData }) {
  const href = safeHref(data.href);
  return (
    <div
      data-testid="holo-card"
      className="my-3 overflow-hidden rounded-2xl border border-indigo-400/30 bg-gradient-to-br from-indigo-500/15 via-fuchsia-500/10 to-cyan-500/15 p-5 shadow-md backdrop-blur-sm"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          {data.badge && (
            <span className="inline-flex items-center gap-1 rounded-full bg-indigo-500/20 px-2.5 py-0.5 text-[10px] font-bold tracking-wider text-indigo-300 uppercase">
              <Sparkles size={10} /> {data.badge}
            </span>
          )}
          <h4 className="text-foreground mt-1.5 text-base font-bold">{data.title}</h4>
          {data.subtitle && <div className="text-muted-foreground text-xs">{data.subtitle}</div>}
        </div>
        {href && (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-foreground/70 hover:text-foreground rounded-lg p-1"
          >
            <ArrowUpRight size={16} />
          </a>
        )}
      </div>
      <p className="text-foreground/85 mt-2.5 text-sm leading-relaxed">{data.description}</p>
      {data.metrics && data.metrics.length > 0 && (
        <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {data.metrics.map((m, idx) => (
            <div
              key={idx}
              className="rounded-xl border border-white/15 bg-black/15 px-3 py-2 text-xs"
            >
              <div className="text-muted-foreground text-[10px] uppercase">{m.label}</div>
              <div className="text-foreground font-bold">{m.value}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function RaisedButton({ data }: { data: RaisedButtonData }) {
  const href = safeHref(data.href);
  const baseClass =
    data.variant === "secondary"
      ? "bg-surface-1 text-foreground border border-glass-border shadow-[0_4px_0_0_rgba(0,0,0,0.2)] active:translate-y-0.5 active:shadow-none"
      : "bg-primary text-primary-foreground shadow-[0_4px_0_0_rgba(0,0,0,0.28)] active:translate-y-0.5 active:shadow-none";

  return (
    <div data-testid="raised-button" className="my-2 inline-flex flex-col items-start gap-1">
      {href ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold transition-all ${baseClass}`}
        >
          <span>{data.label}</span>
          <ArrowUpRight size={13} />
        </a>
      ) : (
        <button
          type="button"
          className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold transition-all ${baseClass}`}
        >
          <span>{data.label}</span>
        </button>
      )}
      {data.description && (
        <span className="text-muted-foreground text-[11px]">{data.description}</span>
      )}
    </div>
  );
}

export function parseSharedWidgetObject(raw: unknown): ParsedSharedWidget | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const record = raw as Record<string, unknown>;
  const rawType = asString(record.card_type ?? record.widget_type ?? record.widget ?? record.type)
    .trim()
    .toLowerCase();

  switch (rawType) {
    case "email-compose":
    case "email_compose": {
      const to = asStringArray(record.to ?? record.recipient);
      const subject = asString(record.subject, "Draft Email");
      const body = asString(record.body ?? record.content);
      if (!subject && !body) return null;
      return {
        kind: "email-compose",
        data: {
          to: to.length > 0 ? to : ["recipient@example.com"],
          cc: asStringArray(record.cc),
          subject,
          body,
          providerLabel: asString(record.providerLabel ?? record.provider, "") || undefined,
        },
      };
    }
    case "calendar-event":
    case "calendar_event": {
      const title = asString(record.title ?? record.summary, "Calendar Event");
      return {
        kind: "calendar-event",
        data: {
          title,
          startTime: asString(record.startTime ?? record.start_time ?? record.start) || undefined,
          endTime: asString(record.endTime ?? record.end_time ?? record.end) || undefined,
          location: asString(record.location) || undefined,
          attendees: asStringArray(record.attendees),
          description: asString(record.description ?? record.content) || undefined,
          providerLabel: asString(record.providerLabel ?? record.provider, "") || undefined,
        },
      };
    }
    case "weather-card":
    case "weather_card": {
      const location = asString(record.location ?? record.city ?? record.title);
      const condition = asString(record.condition ?? record.summary, "Clear");
      const temperature = record.temperature ?? record.temp;
      if (!location || (typeof temperature !== "number" && typeof temperature !== "string")) {
        return null;
      }
      return {
        kind: "weather-card",
        data: {
          location,
          temperature,
          unit: asString(record.unit) || undefined,
          condition,
          high:
            typeof record.high === "number" || typeof record.high === "string"
              ? record.high
              : undefined,
          low:
            typeof record.low === "number" || typeof record.low === "string"
              ? record.low
              : undefined,
          humidity:
            typeof record.humidity === "number" || typeof record.humidity === "string"
              ? record.humidity
              : undefined,
          wind: asString(record.wind) || undefined,
          forecast: Array.isArray(record.forecast)
            ? record.forecast
                .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
                .map((f) => ({
                  day: asString(f.day, "Day"),
                  temp: typeof f.temp === "number" || typeof f.temp === "string" ? f.temp : "",
                  condition: asString(f.condition) || undefined,
                }))
            : undefined,
        },
      };
    }
    case "twitter-card":
    case "twitter_card": {
      const authorName = asString(record.authorName ?? record.author ?? record.name, "Author");
      const handle = asString(record.handle ?? record.username, "user");
      const content = asString(record.content ?? record.text ?? record.body);
      if (!content) return null;
      return {
        kind: "twitter-card",
        data: {
          authorName,
          handle,
          content,
          timestamp: asString(record.timestamp ?? record.date) || undefined,
          likes:
            typeof record.likes === "number" || typeof record.likes === "string"
              ? record.likes
              : undefined,
          retweets:
            typeof record.retweets === "number" || typeof record.retweets === "string"
              ? record.retweets
              : undefined,
          replies:
            typeof record.replies === "number" || typeof record.replies === "string"
              ? record.replies
              : undefined,
          url: asString(record.url ?? record.href) || undefined,
        },
      };
    }
    case "pricing-card":
    case "pricing_card": {
      const tier = asString(record.tier ?? record.title ?? record.name);
      const price = asString(record.price);
      if (!tier || !price) return null;
      return {
        kind: "pricing-card",
        data: {
          tier,
          price,
          interval: asString(record.interval) || undefined,
          description: asString(record.description ?? record.subtitle) || undefined,
          features: asStringArray(record.features),
          highlighted: Boolean(record.highlighted),
          ctaLabel: asString(record.ctaLabel ?? record.cta_label) || undefined,
          ctaHref: asString(record.ctaHref ?? record.cta_href ?? record.href) || undefined,
        },
      };
    }
    case "github-stars-button":
    case "github_stars_button": {
      const repo = asString(record.repo ?? record.title);
      if (!repo) return null;
      return {
        kind: "github-stars-button",
        data: {
          repo,
          stars:
            typeof record.stars === "number" || typeof record.stars === "string" ? record.stars : 0,
          label: asString(record.label) || undefined,
          href: asString(record.href ?? record.url) || undefined,
        },
      };
    }
    case "author-tooltip":
    case "author_tooltip": {
      const name = asString(record.name ?? record.title);
      if (!name) return null;
      return {
        kind: "author-tooltip",
        data: {
          name,
          role: asString(record.role ?? record.subtitle) || undefined,
          handle: asString(record.handle) || undefined,
          bio: asString(record.bio ?? record.content) || undefined,
          href: asString(record.href ?? record.url) || undefined,
        },
      };
    }
    case "holo-card":
    case "holo_card": {
      const title = asString(record.title);
      const description = asString(record.description ?? record.content);
      if (!title || !description) return null;
      return {
        kind: "holo-card",
        data: {
          title,
          subtitle: asString(record.subtitle) || undefined,
          badge: asString(record.badge) || undefined,
          description,
          metrics: Array.isArray(record.metrics)
            ? record.metrics
                .filter((m): m is Record<string, unknown> => Boolean(m && typeof m === "object"))
                .map((m) => ({
                  label: asString(m.label, "Metric"),
                  value: typeof m.value === "number" || typeof m.value === "string" ? m.value : "",
                }))
            : undefined,
          href: asString(record.href ?? record.url) || undefined,
        },
      };
    }
    case "raised-button":
    case "raised_button": {
      const label = asString(record.label ?? record.title);
      if (!label) return null;
      return {
        kind: "raised-button",
        data: {
          label,
          href: asString(record.href ?? record.url) || undefined,
          variant: record.variant === "secondary" ? "secondary" : "primary",
          description: asString(record.description) || undefined,
        },
      };
    }
    default:
      return null;
  }
}

export function parseSharedWidgetPayload(source: string): ParsedSharedWidget | null {
  try {
    const parsed = JSON.parse(source);
    return parseSharedWidgetObject(parsed);
  } catch {
    return null;
  }
}

export function SharedRichWidgetCard({ widget }: { widget: ParsedSharedWidget }) {
  switch (widget.kind) {
    case "email-compose":
      return <EmailComposeCard data={widget.data} readOnly className="my-3" />;
    case "calendar-event":
      return <CalendarEventCard data={widget.data} readOnly className="my-3" />;
    case "weather-card":
      return <WeatherCard data={widget.data} />;
    case "twitter-card":
      return <TwitterCard data={widget.data} />;
    case "pricing-card":
      return <PricingCard data={widget.data} />;
    case "github-stars-button":
      return <GitHubStarsButton data={widget.data} />;
    case "author-tooltip":
      return <AuthorTooltip data={widget.data} />;
    case "holo-card":
      return <HoloCard data={widget.data} />;
    case "raised-button":
      return <RaisedButton data={widget.data} />;
  }
}
