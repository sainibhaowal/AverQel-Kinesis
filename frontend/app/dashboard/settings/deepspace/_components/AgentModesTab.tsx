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

import {
  PRESET_DETAILS,
  presetIcon,
  ModeFlag,
  Row,
  Toggle,
  AgentModeToggle,
  type Preset,
  type PresetsResponse,
  type EnablementResponse,
  type PresetSettings,
  type UserDefaultPresetResponse,
} from "./settings-primitives";

export function AgentModesTab() {
  const [presets, setPresets] = useState<Preset[]>([]);
  const [enabledModes, setEnabledModes] = useState<Record<string, boolean>>({});
  const [defaultPreset, setDefaultPreset] = useState<string>("standard");
  const [deploymentDefault, setDeploymentDefault] = useState<string>("standard");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [presetsRes, enablementRes, defaultRes] = await Promise.all([
        fetchWithAuth("/deepspace/chats/presets"),
        fetchWithAuth("/deepspace/chats/presets/enablement"),
        fetchWithAuth("/deepspace/chats/presets/default"),
      ]);
      if (!presetsRes.ok) throw new Error("presets");
      const presetsData = (await presetsRes.json()) as PresetsResponse;
      setPresets(presetsData.presets);
      if (enablementRes.ok) {
        const enablementData = (await enablementRes.json()) as EnablementResponse;
        const states: Record<string, boolean> = {};
        enablementData.enablement.forEach((entry) => {
          states[entry.preset_id] = entry.enabled;
        });
        setEnabledModes(states);
      }
      if (defaultRes.ok) {
        const defaultData = (await defaultRes.json()) as UserDefaultPresetResponse;
        setDefaultPreset(defaultData.preset);
        setDeploymentDefault(defaultData.deployment_default);
      }
      setError(null);
    } catch {
      setError("The agent modes could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const handle = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(handle);
  }, [load]);

  useEffect(() => {
    return subscribeDefaultPresetChanged(({ preset, deploymentDefault: depDef }) => {
      setDefaultPreset(preset);
      if (depDef) setDeploymentDefault(depDef);
    });
  }, []);

  const setModeEnabled = useCallback(async (presetId: string, enabled: boolean) => {
    const response = (await fetchWithAuth("/deepspace/chats/presets/enablement", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset_id: presetId, enabled }),
    })) as Response;
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const message =
        body && typeof body === "object" && "detail" in body && typeof body.detail === "string"
          ? body.detail
          : "The agent mode could not be changed.";
      throw new Error(message);
    }
    const data = (await response.json()) as EnablementResponse;
    const states: Record<string, boolean> = {};
    data.enablement.forEach((entry) => {
      states[entry.preset_id] = entry.enabled;
    });
    setEnabledModes(states);
  }, []);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <AverQelLoader size={28} className="text-muted-foreground animate-spin" />
      </div>
    );
  }

  if (error) {
    return (
      <div
        className="border-destructive/30 bg-destructive/10 text-destructive/90 rounded-xl border p-4 text-sm"
        role="alert"
      >
        <TriangleAlert size={14} className="mr-2" />
        {error}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="settings-card border-border/30 bg-card/50 rounded-2xl border p-6">
        <h2 className="text-foreground mb-4 text-sm font-bold tracking-tight">Available modes</h2>
        <p className="text-muted-foreground mb-6 text-xs">
          Toggle which modes the mode selector offers. A hidden mode is removed from the selector
          and cannot be recorded on a conversation. Active default modes cannot be hidden.
        </p>
        <div className="divide-border/30 divide-y">
          {presets.map((p) => {
            const isUserDefault = p.id === defaultPreset;
            const isDeploymentDefault = p.id === deploymentDefault;
            return (
              <div
                key={p.id}
                className="deepspace-mode-row flex items-center justify-between gap-4 py-4"
              >
                <div className="flex min-w-0 items-center gap-4">
                  <div
                    className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                      p.editable
                        ? "border border-violet-400/20 bg-violet-500/10"
                        : "border-primary/20 bg-primary/10 border"
                    }`}
                  >
                    {presetIcon(p.id)}
                  </div>
                  <div className="min-w-0">
                    <p className="text-foreground text-sm font-medium">{p.name}</p>
                    <p className="text-muted-foreground text-xs">{p.description}</p>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      {isUserDefault ? (
                        <span className="inline-block rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[9px] font-medium text-emerald-400">
                          User default
                        </span>
                      ) : null}
                      {isDeploymentDefault ? (
                        <span className="border-primary/25 bg-primary/10 text-primary inline-block rounded border px-2 py-0.5 text-[9px] font-medium">
                          Deployment default
                        </span>
                      ) : null}
                    </div>
                  </div>
                </div>
                <AgentModeToggle
                  label={p.name}
                  checked={enabledModes[p.id] ?? true}
                  disabled={isDeploymentDefault || isUserDefault || pending === p.id}
                  onChange={async (v) => {
                    setPending(p.id);
                    setNotice(null);
                    try {
                      await setModeEnabled(p.id, v);
                      setNotice(`${p.name} is ${v ? "available" : "hidden"} in the mode selector.`);
                    } catch (cause) {
                      setNotice(
                        cause instanceof Error
                          ? cause.message
                          : "The agent mode could not be changed.",
                      );
                    } finally {
                      setPending(null);
                    }
                  }}
                />
              </div>
            );
          })}
        </div>
      </div>

      {notice ? (
        <div className="border-border/30 bg-card/50 text-muted-foreground rounded-xl border p-3 text-xs">
          {notice}
        </div>
      ) : null}

      <div className="settings-card border-border/30 bg-card/50 rounded-2xl border p-6">
        <h2 className="text-foreground mb-4 text-sm font-bold tracking-tight">Mode details</h2>
        <p className="text-muted-foreground mb-4 text-xs">
          Each mode carries its own tool set, sandbox, reasoning effort, and delegation depth.
          Customize a mode on the Presets tab.
        </p>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {presets.map((p) => (
            <div
              key={p.id}
              className="deepspace-mode-details-card border-glass-border bg-surface-0/65 rounded-xl border p-4"
            >
              <div className="mb-3 flex items-center gap-3">
                <div
                  className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
                    p.editable
                      ? "border border-violet-400/20 bg-violet-500/10"
                      : "border-primary/20 bg-primary/10 border"
                  }`}
                >
                  {presetIcon(p.id)}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-foreground text-sm font-medium">{p.name}</p>
                  <p className="text-muted-foreground text-xs">{p.description}</p>
                </div>
              </div>
              <p className="text-muted-foreground mb-3 text-xs">
                Tools:{" "}
                {p.tools.length > 0
                  ? `${p.tools.slice(0, 5).join(", ")}${p.tools.length > 5 ? "…" : ""}`
                  : "All"}
              </p>
              <div className="flex flex-wrap gap-2">
                <ModeFlag label="PTC" enabled={p.ptc_enabled} />
                <ModeFlag label="Plan" enabled={p.plan_mode_by_default} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function PresetCard({
  preset,
  settingsOverride,
  isDefault,
  isDeploymentDefault,
  isEditing,
  onEdit,
  onDetails,
  onSetDefault,
  onDelete,
}: {
  preset: Preset;
  settingsOverride?: PresetSettings;
  isDefault: boolean;
  isDeploymentDefault?: boolean;
  isEditing: boolean;
  onEdit: () => void;
  onDetails: (tab: "details" | "how-to-use") => void;
  onSetDefault: () => void;
  onDelete?: () => void;
}) {
  const effectiveSettings = settingsOverride ?? preset.settings;
  const hasExplicitToolSelection =
    effectiveSettings && Object.prototype.hasOwnProperty.call(effectiveSettings, "tools");
  const toolSummary = hasExplicitToolSelection
    ? `${effectiveSettings?.tools?.length ?? 0} selected`
    : preset.tools.length > 0
      ? `${preset.tools.length} selected`
      : "All available";

  return (
    <div
      data-default={isDefault}
      className={`deepspace-preset-card flex flex-col rounded-xl border p-4 ${
        isDefault ? "border-primary/40 bg-primary/5" : "border-border/30 bg-card/50"
      } ${isEditing ? "ring-primary/50 ring-2" : ""}`}
    >
      <div className="mb-3 flex items-start gap-3">
        <div
          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
            preset.editable ? "bg-violet-500/10" : "bg-muted/50"
          }`}
        >
          {presetIcon(preset.id)}
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-foreground text-sm font-medium">{preset.name}</p>
          <p className="text-muted-foreground mt-0.5 text-xs">{preset.description}</p>
        </div>
      </div>

      <div className="mb-3 flex min-h-5 flex-wrap items-center gap-2">
        {isDefault ? (
          <span className="bg-primary/15 text-primary rounded-full px-2 py-0.5 text-[10px] font-semibold tracking-[0.05em] uppercase">
            Default
          </span>
        ) : null}
        {isDeploymentDefault && !isDefault ? (
          <span className="border-border/40 bg-surface-2 text-muted-foreground rounded-full border px-2 py-0.5 text-[10px] font-semibold tracking-[0.05em] uppercase">
            Deployment default
          </span>
        ) : null}
        {preset.editable ? (
          <span className="rounded-full bg-violet-500/10 px-2 py-0.5 text-[10px] font-semibold tracking-[0.05em] text-violet-300 uppercase">
            Customizable
          </span>
        ) : (
          <span className="bg-muted/60 text-muted-foreground rounded-full px-2 py-0.5 text-[10px] font-semibold tracking-[0.05em] uppercase">
            Built-in
          </span>
        )}
      </div>

      <div className="text-muted-foreground mb-3 flex items-center justify-between text-xs">
        <span>Tools: {toolSummary}</span>
        <span>PTC: {preset.ptc_enabled ? "On" : "Off"}</span>
      </div>

      <div className="mt-auto flex gap-2">
        {preset.editable ? (
          <button
            type="button"
            onClick={onEdit}
            className={`flex-1 rounded-xl px-3 py-1.5 text-xs font-semibold tracking-[0.12em] uppercase transition-colors focus-visible:outline-none ${
              isEditing
                ? "bg-primary text-primary-foreground"
                : "border-border/30 text-muted-foreground hover:border-primary/30 hover:bg-primary/10 hover:text-primary border"
            }`}
          >
            {isEditing ? (
              <>
                <Check size={10} className="mr-1" /> Editing
              </>
            ) : (
              "Customize"
            )}
          </button>
        ) : (
          <>
            <button
              type="button"
              onClick={() => onDetails("details")}
              className="border-border/30 text-muted-foreground hover:border-primary/30 hover:bg-primary/10 hover:text-primary flex-1 rounded-xl border px-3 py-1.5 text-xs font-semibold tracking-[0.12em] uppercase transition-colors"
            >
              View details
            </button>
            <button
              type="button"
              onClick={() => onDetails("how-to-use")}
              className="border-border/30 text-muted-foreground hover:border-primary/30 hover:bg-primary/10 hover:text-primary flex-1 rounded-xl border px-3 py-1.5 text-xs font-semibold tracking-[0.12em] uppercase transition-colors"
            >
              How to use
            </button>
          </>
        )}
        {!isDefault ? (
          <button
            type="button"
            onClick={onSetDefault}
            className="border-border/30 text-muted-foreground hover:border-primary/30 hover:bg-primary/10 hover:text-primary rounded-lg border px-3 py-1.5 text-xs font-semibold tracking-[0.12em] uppercase transition-colors"
            title="Use this preset for new conversations"
          >
            <Sparkle size={10} className="mr-1" /> Set as default
          </button>
        ) : null}
        {onDelete ? (
          <button
            type="button"
            onClick={onDelete}
            className="border-destructive/30 text-destructive/80 hover:bg-destructive/10 rounded-lg border px-2 py-1.5 transition-colors"
            title="Delete custom preset"
            aria-label={`Delete ${preset.name}`}
          >
            <Trash2 size={13} aria-hidden="true" />
          </button>
        ) : null}
      </div>
    </div>
  );
}
