"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import {
  AlertCircle,
  History,
  Settings2,
  Check,
  ChevronDown,
  X,
  Sparkles,
  Brain,
  Hash,
  MessageSquareDashed,
  PanelRight,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import toast from "react-hot-toast";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "framer-motion";

import ChatSidebar from "@/app/components/dashboard/ChatSidebar";
import BtwSidePanel from "@/app/components/ui/navigation/BtwSidePanel";
import PDFPreviewModal from "@/app/dashboard/query/_components/panels/PDFPreviewModal";
import ConfirmationModal from "@/app/components/ui/overlays/ConfirmationModal";
import { useAuth } from "@/app/context/AuthContext";
import { fetchWithAuth } from "@/lib/api";
import type { LocalOnnxStatusResponse } from "@/lib/domain/providers-api";
import {
  installLocalOnnxModel,
  listProviders,
  listProviderModels,
  listAssignments,
  createAssignment,
  updateAssignment,
} from "@/lib/domain/providers-api";

import { useQueryStream } from "../../_hooks/useQueryStream";
import { initialQueryThreadState, queryThreadReducer } from "../../_lib/query-thread-reducer";
import { resolveLatestEditableMessageId } from "../../_lib/edit-target";
import { type QueryHistoryMessage } from "../../_lib/stream-protocol";
import QuerySidePanel from "../panels/QuerySidePanel";
import {
  addExistingQueryDocument,
  addQueryFiles,
  clearQueryDraftFiles,
  getQueryUploadsSnapshot,
  QUERY_DRAFT_ID,
  removeQueryFile,
  retryQueryFile,
  subscribeQueryUploads,
} from "../../_lib/query-uploads";
import { MAX_QUERY_ATTACHMENTS } from "../../_lib/query-limits";
import { useVisibilityAwareInterval } from "@/app/hooks/useVisibilityAwareInterval";
import QelConnectMark from "@/app/components/ui/brand/QelConnectMark";

import MessageThread from "../messages/MessageThread";
import QueryDatasetPreview from "../panels/QueryDatasetPreview";
import QueryComposer, {
  MAX_QUERY_QUEUE_ITEMS,
  type QueryComposerAttachment,
  type QueryComposerQueueItem,
} from "../composer/QueryComposer";

export const DEFAULT_QUERY_TOP_K = 5;

export interface DashboardOverview {
  stats?: Record<string, number>;
  document_breakdown?: Record<string, number>;
  provider_runtimes?: Array<Record<string, unknown>>;
}

export function IconTooltipButton({
  label,
  active,
  icon,
  onClick,
}: {
  label: string;
  active: boolean;
  icon: ReactNode;
  onClick: () => void;
}) {
  const [open, setOpen] = useState(false);
  const pressTimerRef = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (pressTimerRef.current) window.clearTimeout(pressTimerRef.current);
    },
    [],
  );

  const hide = () => {
    setOpen(false);
    if (pressTimerRef.current) {
      window.clearTimeout(pressTimerRef.current);
      pressTimerRef.current = null;
    }
  };

  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      onPointerEnter={(event) => {
        if (event.pointerType === "mouse") setOpen(true);
      }}
      onPointerLeave={hide}
      onFocus={() => setOpen(true)}
      onBlur={hide}
      onPointerDown={(event) => {
        if (event.pointerType === "touch" || event.pointerType === "pen") {
          pressTimerRef.current = window.setTimeout(() => setOpen(true), 450);
        }
      }}
      onPointerUp={hide}
      onPointerCancel={hide}
      className={`group relative inline-flex h-8 w-8 items-center justify-center rounded-full transition-all sm:h-10 sm:w-10 ${
        active
          ? "bg-primary text-primary-foreground shadow-[0_0_15px_rgba(var(--primary),0.3)]"
          : "text-foreground/70 hover:bg-surface-2 hover:text-primary"
      }`}
    >
      {icon}
      <span
        role="tooltip"
        aria-hidden={!open}
        className={`workspace-icon-tooltip pointer-events-none absolute top-full left-1/2 z-40 mt-2 -translate-x-1/2 rounded-full border border-white/10 bg-black/85 px-3 py-1 text-[10px] font-semibold tracking-[0.22em] whitespace-nowrap text-white uppercase shadow-[0_12px_30px_rgba(0,0,0,0.35)] transition ${
          open ? "translate-y-0 opacity-100" : "translate-y-1 opacity-0"
        }`}
      >
        {label}
      </span>
    </button>
  );
}

export interface CollectionScopeItem {
  id: string;
  name: string;
}

export interface QueuedQuery extends QueryComposerQueueItem {
  documentIds: string[];
  filters: { document_ids?: string[]; collection_id?: string };
  searchMode: "hybrid" | "semantic" | "keyword";
  retrievalDepth: "adaptive" | "quick" | "standard" | "deep" | "ultra";
  thinkingEnabled: boolean;
  webSearchEnabled?: boolean;
}
