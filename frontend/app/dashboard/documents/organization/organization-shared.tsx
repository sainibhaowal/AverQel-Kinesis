"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import {
  Check,
  ChevronDown,
  Copy,
  Folder,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  KeyRound,
  Save,
  Tag,
  Trash2,
} from "lucide-react";
import { fetchWithAuth } from "@/lib/api";
import { useAuth } from "@/app/context/AuthContext";
import { hasAdminRole, normalizeRole } from "@/lib/auth/roles";
import { averqelConfirm, averqelPrompt } from "@/app/components/ui/overlays/AverQelDialogHost";
import toast from "react-hot-toast";
import SavedViewsPanel from "./SavedViewsPanel";
import ClassificationRulesPanel from "./ClassificationRulesPanel";
import AutomationSchedulesPanel from "./AutomationSchedulesPanel";
import SmartCollectionsPanel from "./SmartCollectionsPanel";
import WebhookGuideSection, { type WebhookUseCaseTemplate } from "./WebhookGuideSection";
import OrganizationGuideCard, {
  DocumentsHubBackButton,
  type GuidePipelineStep,
  type GuideUseCaseTemplate,
} from "./OrganizationGuideCard";

export const TAG_STEPS: GuidePipelineStep[] = [
  {
    step: "01",
    title: "Create Label & Color",
    detail: "Define reusable workspace tags with distinct colors for fast scanning.",
    icon: Tag,
  },
  {
    step: "02",
    title: "Select Documents",
    detail: "Check one or more documents below in the Apply Tags workspace.",
    icon: Check,
  },
  {
    step: "03",
    title: "Bulk Tag or Untag",
    detail: "Apply or remove selected tags across multiple documents in one click.",
    icon: Save,
  },
  {
    step: "04",
    title: "Filter & Automate",
    detail: "Use tags inside Saved Views, Classification Rules, and Smart Collections.",
    icon: Play,
  },
];

export const TAG_TEMPLATES: GuideUseCaseTemplate<{ name: string; color: string }>[] = [
  {
    id: "finance",
    title: "Finance & Invoices",
    badge: "Emerald",
    description: "Label billing statements, invoices, and tax filings for fast quarterly audits.",
    whyItMatters: "Lets finance teams filter all billing records across any folder.",
    tags: ["color: emerald"],
    payload: { name: "Finance", color: "emerald" },
  },
  {
    id: "contracts",
    title: "Contracts & Legal",
    badge: "Blue",
    description: "Mark MSAs, NDAs, and vendor agreements for legal review and retention.",
    whyItMatters: "Pairs with Classification Rules to auto-tag incoming agreements.",
    tags: ["color: blue"],
    payload: { name: "Contracts", color: "blue" },
  },
  {
    id: "needs-review",
    title: "Needs Review",
    badge: "Amber",
    description: "Flag newly uploaded or low-confidence OCR files awaiting human verification.",
    whyItMatters: "Creates an actionable review queue in Saved Views.",
    tags: ["color: amber"],
    payload: { name: "Needs Review", color: "amber" },
  },
  {
    id: "confidential",
    title: "Confidential / Restricted",
    badge: "Rose",
    description: "Highlight sensitive HR, board, or security documents visually.",
    whyItMatters: "Makes sensitive records stand out immediately in document lists.",
    tags: ["color: rose"],
    payload: { name: "Confidential", color: "rose" },
  },
];

export const FOLDER_STEPS: GuidePipelineStep[] = [
  {
    step: "01",
    title: "Create Folder Tree",
    detail: "Build top-level or nested folders in the left explorer sidebar.",
    icon: Folder,
  },
  {
    step: "02",
    title: "Upload or Drag & Drop",
    detail: "Drop files directly onto a folder or click Add here to upload into it.",
    icon: Plus,
  },
  {
    step: "03",
    title: "Bulk Move Files",
    detail: "Select multiple documents and move them between folders cleanly.",
    icon: Save,
  },
  {
    step: "04",
    title: "Automate Routing",
    detail: "Target any folder from Classification Rules for hands-free filing.",
    icon: Play,
  },
];

export const FOLDER_TEMPLATES: GuideUseCaseTemplate<{ name: string }>[] = [
  {
    id: "invoices-folder",
    title: "Invoices & Billing",
    badge: "Finance",
    description: "Dedicated folder for vendor bills, receipts, and monthly statements.",
    whyItMatters: "Keeps accounting documents separate from general workspace uploads.",
    tags: ["folder: Invoices"],
    payload: { name: "Invoices" },
  },
  {
    id: "contracts-folder",
    title: "Contracts & NDAs",
    badge: "Legal",
    description: "Central folder for signed agreements, renewals, and vendor NDAs.",
    whyItMatters: "Easy target for legal Classification Rules and Smart Collections.",
    tags: ["folder: Contracts & NDAs"],
    payload: { name: "Contracts & NDAs" },
  },
  {
    id: "hr-folder",
    title: "HR & Onboarding",
    badge: "People Ops",
    description: "Store handbooks, policy updates, and onboarding packets in one tree.",
    whyItMatters: "Keeps internal team policies organized by department.",
    tags: ["folder: HR & Onboarding"],
    payload: { name: "HR & Onboarding" },
  },
  {
    id: "specs-folder",
    title: "Engineering & Specs",
    badge: "Product",
    description: "Organize architecture docs, RFCs, and technical manuals.",
    whyItMatters: "Clean structure for DeepSpace and RAG project collections.",
    tags: ["folder: Engineering & Specs"],
    payload: { name: "Engineering & Specs" },
  },
];

export type Item = Record<string, unknown> & {
  id: string;
  name?: string;
  color?: string;
  usage_count?: number;
};
export type DocumentItem = {
  document_id: string;
  filename: string;
  status: string;
  quarantined?: boolean;
};
export type PageKind =
  | "tags"
  | "folders"
  | "saved-views"
  | "classification-rules"
  | "automation-schedules"
  | "webhooks"
  | "smart-collections";

export const pageMeta: Record<
  PageKind,
  { title: string; description: string; path: string; admin?: boolean; editor?: boolean }
> = {
  tags: {
    title: "Tags",
    description: "Create reusable labels and apply them to selected documents.",
    path: "/documents/organization/tags",
  },
  folders: {
    title: "Folders",
    description: "Manage your document folder tree and move selected files into a folder.",
    path: "/documents/organization/folders",
  },
  "saved-views": {
    title: "Saved Views",
    description: "Save repeatable document filters and reopen them as live views.",
    path: "/documents/organization/saved-views",
    editor: true,
  },
  "classification-rules": {
    title: "Classification Rules",
    description: "Automatically classify new documents with filename and content rules.",
    path: "/documents/organization/classification-rules",
    editor: true,
  },
  "automation-schedules": {
    title: "Automation Schedules",
    description: "Run recurring classification and processing maintenance safely.",
    path: "/documents/organization/automation-schedules",
    editor: true,
  },
  webhooks: {
    title: "Webhooks",
    description: "Manage signed external notifications and inspect delivery attempts.",
    path: "/documents/organization/webhooks",
    admin: true,
  },
  "smart-collections": {
    title: "Smart Collections",
    description: "Dynamic document groups that recalculate from live rules.",
    path: "/documents/organization/smart-collections",
    admin: true,
  },
};

export function apiPath(kind: PageKind) {
  return kind === "webhooks" ? "/documents/webhooks" : `/documents/organization/${kind}`;
}

export async function readApiErrorMessage(response: Response, fallback: string): Promise<string> {
  const raw = await response.text();
  if (!raw) return fallback;
  try {
    const parsed = JSON.parse(raw) as {
      error?: { message?: string };
      detail?: string;
      message?: string;
    };
    return parsed.error?.message || parsed.detail || parsed.message || raw;
  } catch {
    return raw;
  }
}

export const tagColorOptions = [
  ["emerald", "Emerald"],
  ["blue", "Blue"],
  ["violet", "Violet"],
  ["amber", "Amber"],
  ["rose", "Rose"],
] as const;

export const webhookEventOptions = [
  ["document.indexed", "Document indexed"],
  ["document.failed", "Document failed"],
  ["document.status.updated", "Document status updated"],
] as const;

export function RoundedColorSelect({
  value,
  onChange,
}: {
  value: string;
  onChange: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const selected = tagColorOptions.find(([option]) => option === value)?.[1] ?? "Emerald";

  useEffect(() => {
    const close = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        aria-label="Tag color"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
        className="theme-input flex w-full items-center justify-between rounded-xl px-3 py-3 text-left text-sm"
      >
        {selected}
        <ChevronDown size={15} className={`transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div
          role="listbox"
          className="bg-background border-primary/25 absolute inset-x-0 top-full z-50 mt-1 overflow-hidden rounded-xl border p-1 shadow-xl"
        >
          {tagColorOptions.map(([option, label]) => (
            <button
              key={option}
              type="button"
              role="option"
              aria-selected={option === value}
              onClick={() => {
                onChange(option);
                setOpen(false);
              }}
              className={`w-full rounded-lg px-3 py-2 text-left text-sm ${option === value ? "bg-primary/10 text-primary" : "text-foreground hover:bg-primary/5"}`}
            >
              {label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
