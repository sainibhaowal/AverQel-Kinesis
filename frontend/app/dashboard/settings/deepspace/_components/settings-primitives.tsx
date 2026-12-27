"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Check,
  ShieldCheck,
  TriangleAlert,
  Sparkles,
  SlidersHorizontal,
  ChevronDown,
  RefreshCw,
  Brain,
  Bot,
  Code,
  FileText,
  Layers,
  SquareTerminal,
  X as XIcon,
  Sparkle,
  Puzzle,
  Trash2,
} from "lucide-react";
import { fetchWithAuth } from "@/lib/api";
import DashboardSectionHeader from "@/app/components/ui/navigation/DashboardSectionHeader";
import RoundedSelect from "@/app/components/ui/navigation/RoundedSelect";
import PluginInventoryTab from "./PluginInventoryTab";
import { listPluginCatalogue, type PluginCatalogue } from "../_lib/plugin-api";
import {
  broadcastDefaultPresetChanged,
  subscribeDefaultPresetChanged,
} from "@/app/dashboard/deepspace/_lib/api/agent-mode-api";

export type SandboxStatus = {
  configured?: string;
  selected?: string;
  available?: boolean;
  network?: boolean;
  network_enforced?: boolean;
  network_isolation_supported?: boolean;
  full_filesystem_isolation?: boolean;
  required_for_restricted_modes?: boolean;
  platform?: string;
  enforcement?: string;
  boundary?: "full" | "partial" | "none" | string;
  error_code?: string | null;
  runner_options?: string[];
};

export type RuntimeStatus = {
  contract_version?: number;
  observed_at?: string;
  sandbox?: SandboxStatus;
  isolated_sandbox?: {
    enabled?: boolean;
    configured?: boolean;
    executor?: "local" | "remote" | null;
    available?: boolean;
    languages?: string[];
  };
  model_selection_mode?: "auto" | "manual";
  model_auto_choice_enabled?: boolean;
  agent_team_enabled?: boolean;
  ssh_runtime_enabled?: boolean;
  approval_mode?: string;
  permission_mode?: string;
  permission_default?: string;
  permission_maximum?: string;
  restricted_modes_fail_closed?: boolean;
  shell_enabled?: boolean;
  terminal_enabled?: boolean;
  max_concurrent_tools?: number;
  spill_threshold_chars?: number;
  ptc_enabled?: boolean;
  plan_mode_enabled?: boolean;
  acp_enabled?: boolean;
  browser_automation?: {
    enabled?: boolean;
    available?: boolean;
    browser_type?: string;
    reason?: string | null;
  };
  computer_use?: {
    enabled?: boolean;
    available?: boolean;
    provider?: string;
    reason?: string | null;
    operations?: Record<string, { available?: boolean; reason?: string | null }>;
  };
  activity?: {
    status?: string;
    reason?: string;
    observed_at?: string;
    scope?: string;
    workers?: {
      mode?: string;
      status?: string;
      worker_count?: number;
      capacity?: number;
    };
    execution_gate?: {
      status?: string;
    };
    jobs?: {
      queued?: number;
      running?: number;
      failed_last_24h?: number;
    };
    agents?: {
      label: string;
      status: string;
      depth: number;
      updated_at?: string | null;
    }[];
    active_tools?: {
      tool_name: string;
      agent: string;
      started_at?: string | null;
    }[];
  };
};

export type Preset = {
  id: string;
  name: string;
  description: string;
  ptc_enabled: boolean;
  plan_mode_by_default: boolean;
  editable: boolean;
  tools: string[];
  sandbox_mode: string | null;
  reasoning_effort: string | null;
  subagent_max_depth: number | null;
  spill_threshold_chars: number | null;
  settings?: PresetSettings;
};

export type PresetsResponse = {
  presets: Preset[];
  default: string;
};

export type UserDefaultPresetResponse = {
  preset: string;
  recorded: string | null;
  settings?: PresetSettings | null;
  custom_settings?: PresetSettings | null;
  deployment_default: string;
};

export type EnablementResponse = {
  enablement: { preset_id: string; enabled: boolean }[];
};

export type PresetSettings = {
  name?: string;
  description?: string;
  persona_prefix?: string;
  persona_suffix?: string;
  persona_include_runtime_context?: boolean;
  tools?: string[] | null;
  tool_allowlist?: string[] | null;
  sandbox_mode?: string | null;
  reasoning_effort?: string | null;
  subagent_max_depth?: number | null;
  spill_threshold_chars?: number | null;
  ptc_enabled?: boolean;
  plan_mode_by_default?: boolean;
};

export const PRESET_DETAILS: Record<string, { included: string; when: string }> = {
  standard: {
    included:
      "Every tool allowed by the deployment policy, with delegation available and programmatic tool calling off.",
    when: "Use it for normal coding, file, research, and workspace tasks.",
  },
  ptc: {
    included:
      "The native tool catalogue plus programmatic tool calling, with one level of delegation and medium reasoning effort.",
    when: "Use it when several independent tool calls should be coordinated in one generated program.",
  },
  minimal: {
    included: "Read-only tools, no shell, no writes, and no delegation.",
    when: "Use it for quick questions, inspection, and comparison work where changing state is not needed.",
  },
  creator: {
    included:
      "Notes, Library files, artifacts, memory, and their supporting read tools, without shell or delegation.",
    when: "Use it when the result should be written into AverQel content rather than into an operating-system workspace.",
  },
};

export type SelectOption = { value: string | number | null; label: string; description?: string };

export const SANDBOX_MODES: SelectOption[] = [
  { value: null, label: "Deployment default", description: "Use the deployment's sandbox policy" },
  {
    value: "read-only",
    label: "Read-only",
    description: "Inspect files and use read tools; the OS sandbox blocks persistent writes.",
  },
  {
    value: "workspace-write",
    label: "Workspace write",
    description: "Change files inside the selected workspace; host paths require Full access.",
  },
  {
    value: "danger-full-access",
    label: "Full access",
    description: "Use paths this desktop user can access; risky host actions require approval.",
  },
];

export const REASONING_EFFORTS: SelectOption[] = [
  { value: null, label: "Default", description: "Use the model's default reasoning" },
  { value: "low", label: "Low", description: "Light reasoning; balanced speed/quality" },
  { value: "medium", label: "Medium", description: "Standard reasoning effort" },
  { value: "high", label: "High", description: "Deep reasoning; more tokens for complex problems" },
];

export const DELEGATION_DEPTHS: SelectOption[] = [
  { value: null, label: "Deployment default", description: "Use the deployment's max depth" },
  { value: 0, label: "No delegation", description: "Cannot spawn subagents" },
  { value: 1, label: "Depth 1", description: "Can spawn direct children only" },
  { value: 2, label: "Depth 2", description: "Children can spawn their own children" },
  { value: 3, label: "Depth 3", description: "Three levels of delegation" },
  { value: 4, label: "Depth 4", description: "Four levels of delegation" },
  { value: 5, label: "Depth 5", description: "Five levels of delegation" },
];

/** The icon a preset's card shows. */
export function presetIcon(presetId: string) {
  if (presetId === "standard") return <FileText size={18} className="text-primary" />;
  if (presetId === "ptc") return <Code size={18} className="text-primary" />;
  if (presetId === "minimal") return <SquareTerminal size={18} className="text-primary" />;
  if (presetId === "creator") return <Layers size={18} className="text-primary" />;
  return <Sparkles size={18} className="text-primary" />;
}

export function ModeFlag({ label, enabled }: { label: string; enabled: boolean }) {
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-1 text-[10px] font-semibold tracking-[0.08em] uppercase ${
        enabled
          ? "border-primary/30 bg-primary/10 text-primary"
          : "border-glass-border bg-surface-2/70 text-muted-foreground"
      }`}
    >
      {label} {enabled ? "on" : "off"}
    </span>
  );
}

export function Row({
  label,
  value,
  tone = "neutral",
}: {
  label: string;
  value: string;
  tone?: "neutral" | "good" | "warn";
}) {
  return (
    <div className="deepspace-info-row border-border/30 flex items-start justify-between gap-4 border-b py-3 last:border-b-0">
      <span className="text-body text-sm font-medium">{label}</span>
      <span
        className={`max-w-[65%] min-w-0 text-right text-sm font-semibold break-words ${
          tone === "good" ? "text-primary" : tone === "warn" ? "text-warning" : "text-foreground"
        }`}
      >
        {value}
      </span>
    </div>
  );
}

export function Select({
  label,
  value,
  onChange,
  options,
  disabled = false,
  description,
}: {
  label: string;
  value: string | number | null;
  onChange: (v: string | number | null) => void;
  options: SelectOption[];
  disabled?: boolean;
  description?: string;
}) {
  const roundedOptions = options.map((opt) => ({
    value: opt.value === null ? "" : String(opt.value),
    label: opt.label,
  }));
  if (!roundedOptions.some((opt) => opt.value === "")) {
    roundedOptions.unshift({ value: "", label: "— Select —" });
  }

  return (
    <div className="deepspace-setting-row border-border/30 flex flex-col gap-1.5 border-b py-4 last:border-b-0">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <label className="text-body text-sm font-medium">{label}</label>
        {description && <span className="text-muted-foreground text-xs">{description}</span>}
      </div>
      <RoundedSelect
        label={label}
        value={value === null ? "" : String(value)}
        onChange={(next) => {
          if (next === "") {
            onChange(null);
            return;
          }
          onChange(isNaN(Number(next)) ? next : Number(next));
        }}
        options={roundedOptions}
        disabled={disabled}
        triggerClassName="border-border/50 bg-background text-foreground hover:bg-surface-1 focus-visible:outline-primary/70 w-full rounded-xl border px-3 py-2.5 text-sm font-medium focus-visible:outline-offset-2"
      />
    </div>
  );
}

export function Toggle({
  label,
  description,
  checked,
  onChange,
  disabled = false,
  compact = false,
}: {
  label: string;
  description?: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  compact?: boolean;
}) {
  return (
    <div
      className={
        compact
          ? "flex items-center"
          : "deepspace-setting-row border-border/30 flex items-center justify-between gap-4 border-b py-4 last:border-b-0"
      }
    >
      {!compact ? (
        <div className="min-w-0 flex-1">
          {label && <label className="text-body text-sm font-medium">{label}</label>}
          {description && <p className="text-muted-foreground mt-0.5 text-xs">{description}</p>}
        </div>
      ) : null}
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label || undefined}
        onClick={() => !disabled && onChange(!checked)}
        disabled={disabled}
        className={`relative h-6 w-12 shrink-0 rounded-full border transition-colors ${
          checked
            ? "border-primary/40 bg-primary shadow-[0_0_14px_color-mix(in_srgb,hsl(var(--primary))_24%,transparent)]"
            : "border-glass-border bg-surface-2"
        } ${disabled ? "cursor-not-allowed opacity-40" : "hover:border-primary/40 hover:opacity-90"}`}
      >
        <span
          className={`absolute top-0.5 bottom-0.5 w-5 rounded-full bg-white shadow-sm transition-transform ${
            checked ? "translate-x-6" : "translate-x-0.5"
          }`}
          aria-hidden="true"
        />
      </button>
    </div>
  );
}

export function AgentModeToggle({
  label,
  checked,
  onChange,
  disabled = false,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      title={`${label}: ${checked ? "ON" : "OFF"}`}
      data-checked={checked ? "true" : "false"}
      data-disabled={disabled ? "true" : "false"}
      disabled={disabled}
      onClick={() => !disabled && onChange(!checked)}
      className={`deepspace-agent-mode-toggle ${checked ? "is-on" : "is-off"}`}
    >
      <span className="deepspace-agent-mode-toggle__state" aria-hidden="true">
        {checked ? "ON" : "OFF"}
      </span>
      <motion.span
        className="deepspace-agent-mode-toggle__thumb"
        aria-hidden="true"
        initial={false}
        animate={{ x: checked ? 28 : 0 }}
        transition={{ type: "spring", stiffness: 520, damping: 30, mass: 0.7 }}
      >
        {checked ? <Check size={12} strokeWidth={3} /> : null}
      </motion.span>
    </button>
  );
}

export function NumberInput({
  label,
  description,
  value,
  onChange,
  min,
  max,
  disabled = false,
}: {
  label: string;
  description?: string;
  value: number | null;
  onChange: (v: number | null) => void;
  min: number;
  max: number;
  disabled?: boolean;
}) {
  return (
    <div className="deepspace-setting-row border-border/30 flex flex-col gap-1.5 border-b py-4 last:border-b-0">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <label className="text-body text-sm font-medium">{label}</label>
        {description && <span className="text-muted-foreground text-xs">{description}</span>}
      </div>
      <div className="flex items-center gap-2">
        <input
          type="number"
          value={value === null ? "" : String(value)}
          placeholder="Default"
          aria-label={`${label}${value === null ? " (deployment default)" : ""}`}
          onChange={(e) =>
            onChange(
              e.target.value === "" ? null : Math.min(max, Math.max(min, Number(e.target.value))),
            )
          }
          min={min}
          max={max}
          disabled={disabled}
          className="border-border/50 bg-background text-foreground placeholder:text-muted-foreground/70 focus:border-primary/50 focus:ring-primary/20 w-32 rounded-lg border px-3 py-2.5 text-sm font-medium transition-colors focus:ring-2 focus:outline-none disabled:cursor-not-allowed disabled:opacity-40"
        />
        {value === null ? (
          <span className="text-muted-foreground text-xs">Using deployment default</span>
        ) : null}
      </div>
    </div>
  );
}

export function CollapsibleSection({
  title,
  icon,
  children,
  defaultOpen = true,
  className,
}: {
  title: string;
  icon: React.ReactNode;
  children: React.ReactNode;
  defaultOpen?: boolean;
  className?: string;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div
      className={`deepspace-collapsible border-glass-border bg-surface-1/70 overflow-hidden rounded-xl border ${className ?? ""}`}
    >
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="hover:bg-primary/10 hover:text-primary flex w-full items-center justify-between gap-3 p-4 text-left transition-colors"
        aria-expanded={open}
      >
        <div className="text-foreground flex min-w-0 items-center gap-2 text-sm font-semibold">
          <span className="text-primary">{icon}</span>
          <span className="truncate">{title}</span>
        </div>
        <motion.span
          animate={{ rotate: open ? 0 : -90 }}
          transition={{ duration: 0.15, ease: [0.22, 1, 0.36, 1] }}
          className="shrink-0"
        >
          <ChevronDown size={16} className="text-muted-foreground" />
        </motion.span>
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            key="content"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16, ease: "easeOut" }}
            className="overflow-hidden"
          >
            <div className="px-4 pt-0 pb-4">{children}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function ToolAllowlistEditor({
  catalogue,
  value,
  onChange,
}: {
  catalogue: PluginCatalogue | null;
  value: string[] | null | undefined;
  onChange: (tools: string[] | undefined) => void;
}) {
  const tools = useMemo(() => {
    const records = new Map<
      string,
      { name: string; description: string; mode: string; available: boolean }
    >();
    for (const plugin of catalogue?.globalPlugins ?? []) {
      for (const tool of plugin.tools) {
        const existing = records.get(tool.name);
        records.set(tool.name, {
          name: tool.name,
          description: tool.description,
          mode: tool.mode,
          available:
            (existing?.available ?? false) ||
            (plugin.deployment_enabled !== false && plugin.available !== false),
        });
      }
    }
    return [...records.values()].sort((left, right) => left.name.localeCompare(right.name));
  }, [catalogue]);
  const [query, setQuery] = useState("");
  const allNames = useMemo(
    () => tools.filter((tool) => tool.available).map((tool) => tool.name),
    [tools],
  );
  const allSelected = value === undefined || value === null;
  const selected = useMemo(() => new Set(value ?? allNames), [allNames, value]);
  const selectedAvailableCount = allSelected
    ? allNames.length
    : allNames.reduce((count, name) => count + (selected.has(name) ? 1 : 0), 0);
  const visibleTools = useMemo(() => {
    const normalized = query.trim().toLocaleLowerCase();
    if (!normalized) return tools;
    return tools.filter(
      (tool) =>
        tool.name.toLocaleLowerCase().includes(normalized) ||
        tool.description.toLocaleLowerCase().includes(normalized),
    );
  }, [query, tools]);

  if (catalogue === null) {
    return (
      <p className="text-muted-foreground flex items-center gap-2 py-3 text-xs">
        <AverQelLoader size={14} className="text-primary" aria-hidden="true" />
        Loading the native tool catalogue…
      </p>
    );
  }
  if (tools.length === 0) {
    return (
      <p className="text-muted-foreground py-3 text-xs">
        No DeepSpace tools are available from the runtime catalogue.
      </p>
    );
  }

  const updateTool = (name: string, checked: boolean) => {
    const next = allSelected ? new Set(allNames) : new Set(selected);
    if (checked) next.add(name);
    else next.delete(name);
    if (next.size === allNames.length) {
      onChange(undefined);
      return;
    }
    onChange([...next].sort());
  };

  return (
    <div className="space-y-3 pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-foreground text-sm font-medium">Native DeepSpace tools</p>
          <p className="text-muted-foreground/70 mt-0.5 text-xs">
            Select the real registered tools this custom mode may discover and call.
          </p>
        </div>
        <span
          className="deepspace-tool-selection-count text-primary inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold"
          aria-live="polite"
        >
          {allSelected
            ? `All ${allNames.length} available tools selected`
            : `${selectedAvailableCount} of ${allNames.length} available tools selected`}
        </span>
      </div>
      <label className="border-border/50 bg-background/40 flex items-center gap-2 rounded-lg border px-3 py-2">
        <span className="sr-only">Search native tools</span>
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.currentTarget.value)}
          placeholder="Search native tools"
          className="text-foreground placeholder:text-muted-foreground/60 min-w-0 flex-1 bg-transparent text-sm outline-none"
        />
      </label>
      <label
        className={`deepspace-tool-option deepspace-tool-option--all border-border/30 bg-background/30 flex items-center gap-3 rounded-lg border px-3 py-2.5 text-sm ${allSelected ? "is-selected" : ""}`}
      >
        <input
          type="checkbox"
          checked={allSelected}
          onChange={(event) => onChange(event.currentTarget.checked ? undefined : [])}
          className="peer sr-only"
          aria-label="Use all available tools"
        />
        <span
          aria-hidden="true"
          className={`deepspace-tool-checkbox ${allSelected ? "is-checked" : ""}`}
        >
          {allSelected ? <Check size={12} strokeWidth={3} /> : null}
        </span>
        <span className="min-w-0 flex-1">
          <span className="text-foreground block font-medium">All available tools</span>
          <span className="text-muted-foreground block text-xs">
            Uses the same native handlers, policy, and permissions as Standard mode.
          </span>
        </span>
      </label>
      <div className="border-border/30 max-h-72 divide-y overflow-y-auto rounded-lg border">
        {visibleTools.map((tool) => (
          <label
            key={tool.name}
            data-selected={tool.available && selected.has(tool.name) ? "true" : "false"}
            data-available={tool.available ? "true" : "false"}
            className={`deepspace-tool-option flex items-start gap-3 px-3 py-2.5 transition-colors ${tool.available ? "hover:bg-primary/10 cursor-pointer" : "cursor-not-allowed opacity-60"}`}
          >
            <input
              type="checkbox"
              checked={tool.available && selected.has(tool.name)}
              onChange={(event) => updateTool(tool.name, event.currentTarget.checked)}
              disabled={!tool.available}
              className="peer sr-only"
              aria-label={`Use ${tool.name}`}
            />
            <span
              aria-hidden="true"
              className={`deepspace-tool-checkbox mt-0.5 ${tool.available && selected.has(tool.name) ? "is-checked" : ""} ${!tool.available ? "is-disabled" : ""}`}
            >
              {tool.available && selected.has(tool.name) ? (
                <Check size={12} strokeWidth={3} />
              ) : null}
            </span>
            <span className="min-w-0 flex-1">
              <span className="text-foreground block text-xs font-medium">{tool.name}</span>
              <span className="text-muted-foreground block truncate text-[11px]">
                {tool.mode} · {tool.description || "Registered DeepSpace tool"}
                {!tool.available ? " · Disabled by deployment" : ""}
              </span>
            </span>
          </label>
        ))}
      </div>
    </div>
  );
}
