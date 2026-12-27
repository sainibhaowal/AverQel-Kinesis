"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import {
  ArrowLeftToLine,
  Bot,
  Check,
  Copy,
  Folder,
  User2,
  Edit3,
  RotateCw,
  ChevronLeft,
  ChevronRight,
  X,
  AlertCircle,
  ThumbsUp,
  ThumbsDown,
  Download,
  Flag,
  FileCode,
  FileText,
  FileType,
  GitBranch,
  History,
  ShieldCheck,
  Database,
  ArrowUp,
  MessageCircleQuestion,
  Activity,
  Timer,
} from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { memo, useCallback, useId, useMemo, useState, useEffect, useRef } from "react";
import { createPortal } from "react-dom";

import { fetchWithAuth } from "@/lib/api";
import { exportToDocx, exportToMarkdown, exportToPDF } from "@/lib/export/exportUtils";
import DeepSpaceWormhole from "@/app/components/ui/brand/DeepSpaceWormhole";

import DeepSpaceThinkingPanel from "../DeepSpaceThinkingPanel";
import DeepSpacePlanReviewCard from "../cards/DeepSpacePlanReviewCard";
import DeepSpaceQuestionCard, {
  type MCPConnectionPromptOption,
} from "../cards/DeepSpaceQuestionCard";
import DeepSpaceMarkdownRenderer from "../visuals/DeepSpaceMarkdownRenderer";
import DeepSpaceSourcesPanel, { extractDeepSpaceSources } from "../panels/DeepSpaceSourcesPanel";
import DeepSpaceMediaArtifacts from "../library/DeepSpaceMediaArtifacts";
import DeepSpaceRichContent from "../visuals/DeepSpaceRichContent";
import DeepSpaceStartCards from "../cards/DeepSpaceStartCards";
import DeepSpaceApprovalCard from "../cards/DeepSpaceApprovalCard";
import type {
  GalleryAssetRef,
  GalleryAssetRetention,
} from "../../../query/_components/blocks/GalleryBlock";

import { extractStructuredQuestions } from "../../_lib/deepspace-thread";
import type {
  DeepSpaceMediaArtifact,
  DeepSpaceMessage,
  StructuredBlock,
} from "../../_lib/streaming/deepspace-stream";
import type { TerminalShell, WorkspaceEntry } from "../../_lib/workspace/workspace-panel-api";
import { collectMessageWrapFiles } from "../../_lib/workspace/workspace-wrap-files";
import { formatWorkspaceBytes, workspaceFileBadge } from "../library/DeepSpaceLibraryFormats";

import {
  LARGE_THREAD_THRESHOLD,
  RECENT_MESSAGE_WINDOW,
  VIRTUAL_WINDOW_MIN_MESSAGES,
  VIRTUAL_WINDOW_OVERSCAN_ROWS,
  type MessageLayout,
  type MessageWindow,
} from "./thread-shared";

export function areMessageBubblesEqual(
  previous: DeepSpaceMessage,
  next: DeepSpaceMessage,
): boolean {
  return (
    previous.clientRequestId === next.clientRequestId &&
    previous.id === next.id &&
    previous.role === next.role &&
    previous.content === next.content &&
    previous.rawContent === next.rawContent &&
    previous.createdAt === next.createdAt &&
    previous.status === next.status &&
    previous.thinkingContent === next.thinkingContent &&
    previous.error?.code === next.error?.code &&
    previous.error?.message === next.error?.message &&
    previous.activeVersionId === next.activeVersionId &&
    previous.activeVersionIndex === next.activeVersionIndex &&
    previous.versionCount === next.versionCount &&
    previous.versions === next.versions &&
    previous.isEditing === next.isEditing &&
    previous.draftContent === next.draftContent &&
    previous.metrics === next.metrics &&
    previous.agentSteps === next.agentSteps &&
    previous.timeline === next.timeline &&
    previous.blocks === next.blocks &&
    previous.structured === next.structured &&
    previous.mission === next.mission &&
    previous.compaction === next.compaction &&
    previous.memoryUsed === next.memoryUsed &&
    previous.artifacts === next.artifacts &&
    previous.workspaceFiles === next.workspaceFiles &&
    previous.mediaStatus === next.mediaStatus
  );
}

export function estimateMessageHeight(message: DeepSpaceMessage): number {
  // Initial height estimate before ResizeObserver measures the actual DOM row.
  const bodyLength =
    (message.content?.length ?? 0) +
    (message.thinkingContent?.length ?? 0) +
    (message.error ? 80 : 0);
  const baseHeight = message.role === "user" ? 100 : 160;
  const lineHeight = message.role === "user" ? 22 : 24;
  const estimatedLines = Math.max(1, Math.ceil(bodyLength / (message.role === "user" ? 95 : 75)));
  const responseMetricsHeight =
    message.metrics?.tokensPerSecond !== undefined ||
    message.metrics?.timeToFirstTokenMs !== undefined
      ? 24
      : 0;
  const agentChromeHeight =
    (message.agentSteps?.length ?? 0) * 44 +
    (message.timeline?.length ?? 0) * 36 +
    (message.blocks?.length ?? 0) * 140 +
    (message.artifacts?.length ?? 0) * 56;
  return baseHeight + estimatedLines * lineHeight + responseMetricsHeight + agentChromeHeight;
}

export function buildMessageLayout(
  messages: DeepSpaceMessage[],
  measuredHeights?: ReadonlyMap<string, number>,
): MessageLayout {
  const heights = new Array<number>(messages.length);
  const offsets = new Array<number>(messages.length);
  let runningTop = 0;

  for (let index = 0; index < messages.length; index += 1) {
    const message = messages[index];
    const measured = measuredHeights?.get(message.id);
    const height =
      measured !== undefined && measured > 0 ? measured : estimateMessageHeight(message);
    heights[index] = height;
    offsets[index] = runningTop;
    runningTop += height;
  }

  return {
    heights,
    offsets,
    totalHeight: runningTop,
  };
}

export function findFirstVisibleIndex(
  offsets: number[],
  heights: number[],
  visibleStart: number,
): number {
  let low = 0;
  let high = offsets.length - 1;
  let result = offsets.length;

  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    const messageBottom = offsets[mid] + heights[mid];
    if (messageBottom >= visibleStart) {
      result = mid;
      high = mid - 1;
    } else {
      low = mid + 1;
    }
  }

  return result;
}

export function findFirstInvisibleIndex(
  offsets: number[],
  visibleEnd: number,
  startIndex: number,
): number {
  let low = startIndex;
  let high = offsets.length - 1;
  let result = offsets.length;

  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    if (offsets[mid] < visibleEnd) {
      low = mid + 1;
    } else {
      result = mid;
      high = mid - 1;
    }
  }

  return result;
}

export function buildWindowedMessages(
  messages: DeepSpaceMessage[],
  scrollMetrics: { scrollTop: number; viewportHeight: number } | null | undefined,
  measuredHeights?: ReadonlyMap<string, number>,
): MessageWindow {
  if (messages.length === 0) {
    return {
      startIndex: 0,
      endIndex: 0,
      topSpacerHeight: 0,
      bottomSpacerHeight: 0,
      visibleMessages: [],
    };
  }

  if (!scrollMetrics || messages.length <= VIRTUAL_WINDOW_MIN_MESSAGES) {
    return {
      startIndex: 0,
      endIndex: messages.length,
      topSpacerHeight: 0,
      bottomSpacerHeight: 0,
      visibleMessages: messages,
    };
  }

  const { heights, offsets, totalHeight } = buildMessageLayout(messages, measuredHeights);
  const visibleStart = Math.max(0, scrollMetrics.scrollTop);
  const visibleEnd = Math.min(totalHeight, scrollMetrics.scrollTop + scrollMetrics.viewportHeight);

  const rawStart = findFirstVisibleIndex(offsets, heights, visibleStart);
  if (rawStart >= messages.length) {
    const startIndex = Math.max(0, messages.length - 1 - VIRTUAL_WINDOW_OVERSCAN_ROWS);
    return {
      startIndex,
      endIndex: messages.length,
      topSpacerHeight: offsets[startIndex] ?? 0,
      bottomSpacerHeight: 0,
      visibleMessages: messages.slice(startIndex),
    };
  }

  const rawEnd = findFirstInvisibleIndex(offsets, visibleEnd, rawStart);
  const startIndex = Math.max(0, rawStart - VIRTUAL_WINDOW_OVERSCAN_ROWS);
  const clampedRawEnd = Math.max(rawStart + 1, rawEnd);
  const endIndex = Math.min(messages.length, clampedRawEnd + VIRTUAL_WINDOW_OVERSCAN_ROWS);

  const lastVisibleIndex = Math.min(messages.length - 1, endIndex - 1);
  return {
    startIndex,
    endIndex,
    topSpacerHeight: offsets[startIndex] ?? 0,
    bottomSpacerHeight: Math.max(
      0,
      totalHeight - (offsets[lastVisibleIndex] ?? 0) - (heights[lastVisibleIndex] ?? 0),
    ),
    visibleMessages: messages.slice(startIndex, endIndex),
  };
}
