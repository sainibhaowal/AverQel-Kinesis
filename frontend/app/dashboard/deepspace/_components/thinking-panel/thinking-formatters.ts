"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { memo, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { BrainCircuit } from "lucide-react";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  Copy,
  Eye,
  FileText,
  FlaskConical,
  ListChecks,
  Maximize2,
  MessageCircleQuestion,
  Minimize2,
  ShieldCheck,
  Terminal,
  Wrench,
  XCircle,
} from "lucide-react";
import { renderHighlightedLineTokens } from "../../../query/_components/blocks/CodeBlock";
import DeepSpaceMarkdownRenderer from "../visuals/DeepSpaceMarkdownRenderer";
import {
  parseTimestampMs,
  type AgentStep,
  type SubagentActivityTimeline,
  type TimelineStep,
} from "../../_lib/streaming/deepspace-stream";

export const MAX_DETAIL_LENGTH = 2400;
export const MAX_EXPANDED_DETAIL_LENGTH = 20000;

export function truncateDetail(value: string, limit = MAX_DETAIL_LENGTH): string {
  if (value.length <= limit) return value;
  return `${value.slice(0, limit)}\n… (${value.length - limit} more characters)`;
}

export function sanitizeDetail(value: unknown, depth = 0): unknown {
  if (depth > 4) return "[nested value hidden]";
  if (typeof value === "string") {
    return value
      .replace(/Bearer\s+[A-Za-z0-9._~-]+/gi, "Bearer [redacted]")
      .replace(/(sk-[A-Za-z0-9_-]{12,})/g, "[redacted key]");
  }
  if (Array.isArray(value))
    return value.slice(0, 40).map((item) => sanitizeDetail(item, depth + 1));
  if (value && typeof value === "object") {
    return Object.entries(value as Record<string, unknown>).reduce<Record<string, unknown>>(
      (result, [key, item]) => {
        if (
          /(token|secret|password|authorization|cookie|api[_-]?key|private[_-]?key|credential)/i.test(
            key,
          )
        ) {
          result[key] = "[redacted]";
        } else {
          result[key] = sanitizeDetail(item, depth + 1);
        }
        return result;
      },
      {},
    );
  }
  return value;
}

export function humanizeKey(value: string): string {
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

export function readableValue(value: unknown, indent = ""): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  if (Array.isArray(value)) {
    if (!value.length) return "None";
    return value
      .map((item) => {
        const formatted = readableValue(item, `${indent}  `);
        return `${indent}• ${formatted.replace(/\n/g, `\n${indent}  `)}`;
      })
      .join("\n");
  }
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => {
        const formatted = readableValue(item, `${indent}  `);
        return `${indent}${humanizeKey(key)}: ${formatted.replace(/\n/g, `\n${indent}`)}`;
      })
      .join("\n");
  }
  return String(value);
}

export function readablePartialStructuredText(value: string): string | null {
  if (!/^\s*[\[{]/.test(value)) return null;
  const fields = [
    ...value.matchAll(/"([^"\\]+)"\s*:\s*(?:"([^"\\]*)|([-\d.]+)|(true|false|null))/g),
  ];
  if (!fields.length) return "Collecting tool details…";
  return fields
    .map(
      (field) => `${humanizeKey(field[1] ?? "Detail")}: ${field[2] ?? field[3] ?? field[4] ?? "—"}`,
    )
    .join("\n");
}

export function formatDetail(value: unknown, limit = MAX_DETAIL_LENGTH): string | null {
  if (value === undefined || value === null || value === "") return null;
  if (typeof value === "string") {
    const sanitized = String(sanitizeDetail(value));
    try {
      return truncateDetail(readableValue(sanitizeDetail(JSON.parse(sanitized))), limit);
    } catch {
      return truncateDetail(readablePartialStructuredText(sanitized) ?? sanitized, limit);
    }
  }
  try {
    return truncateDetail(readableValue(sanitizeDetail(value)), limit);
  } catch {
    return "[detail unavailable]";
  }
}

export function detailPreview(value: string | null): string | null {
  if (!value) return null;
  const firstLine = value
    .split("\n")
    .map((line) => line.trim())
    .find(Boolean);
  if (!firstLine) return null;
  return firstLine.length > 120 ? `${firstLine.slice(0, 117)}…` : firstLine;
}

export function formatElapsed(ms: number): string {
  const seconds = Math.max(0, Math.round(ms / 1000));
  if (seconds < 60) return `${seconds} second${seconds === 1 ? "" : "s"}`;
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return `${minutes}m ${remainder}s`;
}

export function timelineDurationMs(
  timeline: TimelineStep[],
  now: number,
  messageStartedAtValue: string | undefined,
  isStreaming: boolean,
): number | null {
  const stepTimestamps = timeline
    .flatMap((step) => [parseTimestampMs(step.startedAt), parseTimestampMs(step.completedAt ?? "")])
    .filter((timestamp) => Number.isFinite(timestamp));
  if (!stepTimestamps.length) return null;

  // For streaming: use message start time as baseline, current time as end
  if (isStreaming || timeline.some((step) => step.status === "running")) {
    const messageStartedAt = messageStartedAtValue
      ? parseTimestampMs(messageStartedAtValue)
      : Number.NaN;
    const startedTimestamp = Number.isFinite(messageStartedAt)
      ? messageStartedAt
      : Math.min(...stepTimestamps);
    return Math.max(0, now - startedTimestamp);
  }

  // For completed: use actual timeline step timestamps only
  // (not message.createdAt which may be from a previous turn)
  const startedTimestamp = Math.min(...stepTimestamps);
  const completedTimestamp = Math.max(...stepTimestamps);
  return Math.max(0, completedTimestamp - startedTimestamp);
}
