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
  SANDBOX_MODES,
  REASONING_EFFORTS,
  DELEGATION_DEPTHS,
  presetIcon,
  Row,
  Select,
  Toggle,
  NumberInput,
  CollapsibleSection,
  ToolAllowlistEditor,
  type Preset,
  type PresetsResponse,
  type UserDefaultPresetResponse,
  type EnablementResponse,
  type PresetSettings,
} from "./settings-primitives";
import { PresetCard } from "./AgentModesTab";

export function PresetsTab() {
  const [presets, setPresets] = useState<Preset[]>([]);
  const [defaultPreset, setDefaultPreset] = useState<string>("standard");
  const [deploymentDefault, setDeploymentDefault] = useState<string>("standard");
  const [editingPresetId, setEditingPresetId] = useState<string | null>(null);
  const [customSettings, setCustomSettings] = useState<PresetSettings>({});
  const [defaultCustomSettings, setDefaultCustomSettings] = useState<PresetSettings>({});
  const [detailsPresetId, setDetailsPresetId] = useState<string | null>(null);
  const [detailsTab, setDetailsTab] = useState<"details" | "how-to-use">("details");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState<string | null>(null);
  const [pluginCatalogue, setPluginCatalogue] = useState<PluginCatalogue | null>(null);
  const [creatingCustom, setCreatingCustom] = useState(false);
  const [newCustomName, setNewCustomName] = useState("My custom preset");
  const [newCustomDescription, setNewCustomDescription] = useState(
    "A user-configured DeepSpace preset.",
  );

  const load = useCallback(async () => {
    try {
      const [presetsRes, defaultRes] = await Promise.all([
        fetchWithAuth("/deepspace/chats/presets"),
        fetchWithAuth("/deepspace/chats/presets/default"),
      ]);
      if (!presetsRes.ok) throw new Error("presets");
      const presetsData = (await presetsRes.json()) as PresetsResponse;
      setPresets(presetsData.presets);
      if (defaultRes.ok) {
        const defaultData = (await defaultRes.json()) as UserDefaultPresetResponse;
        setDefaultPreset(defaultData.preset);
        setDefaultCustomSettings(defaultData.custom_settings ?? defaultData.settings ?? {});
        setDeploymentDefault(defaultData.deployment_default);
      } else {
        setDefaultPreset(presetsData.default);
        setDeploymentDefault(presetsData.default);
      }
      setError(null);
    } catch {
      setError("The agent presets could not be loaded.");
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
    let cancelled = false;
    void listPluginCatalogue().then(
      (catalogue) => {
        if (!cancelled) setPluginCatalogue(catalogue);
      },
      () => {
        // The preset editor remains usable when only the optional inventory
        // route is unavailable; its native-tool section reports the absence.
        if (!cancelled) setPluginCatalogue(null);
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  const saveUserDefault = useCallback(async (presetId: string, settings?: PresetSettings) => {
    const response = (await fetchWithAuth("/deepspace/chats/presets/default", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(settings ? { preset: presetId, settings } : { preset: presetId }),
    })) as Response;
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const message =
        body && typeof body === "object" && "detail" in body && typeof body.detail === "string"
          ? body.detail
          : "The preset could not be saved.";
      throw new Error(message);
    }
    const data = (await response.json()) as UserDefaultPresetResponse;
    setDefaultPreset(data.preset);
    setDefaultCustomSettings(data.custom_settings ?? data.settings ?? {});
    setDeploymentDefault(data.deployment_default);
    broadcastDefaultPresetChanged(data.preset, data.deployment_default);
  }, []);

  useEffect(() => {
    return subscribeDefaultPresetChanged(({ preset, deploymentDefault: depDef }) => {
      setDefaultPreset(preset);
      if (depDef) setDeploymentDefault(depDef);
    });
  }, []);

  const createCustomPreset = useCallback(async () => {
    const response = (await fetchWithAuth("/deepspace/chats/presets/custom", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: newCustomName.trim(),
        description: newCustomDescription.trim(),
        settings: { ptc_enabled: false, plan_mode_by_default: false },
      }),
    })) as Response;
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const message =
        body && typeof body === "object" && "detail" in body && typeof body.detail === "string"
          ? body.detail
          : "The custom preset could not be created.";
      throw new Error(message);
    }
    const data = (await response.json()) as { preset: Preset };
    await load();
    setCreatingCustom(false);
    setEditingPresetId(data.preset.id);
    setCustomSettings(data.preset.settings ?? {});
    setNotice(`${data.preset.name} was created. Configure its tools and save it.`);
  }, [load, newCustomDescription, newCustomName]);

  const updateCustomPreset = useCallback(
    async (presetId: string, settingsToSave: PresetSettings) => {
      const response = (await fetchWithAuth(
        `/deepspace/chats/presets/custom/${encodeURIComponent(presetId)}`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ settings: settingsToSave }),
        },
      )) as Response;
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        const message =
          body && typeof body === "object" && "detail" in body && typeof body.detail === "string"
            ? body.detail
            : "The custom preset could not be saved.";
        throw new Error(message);
      }
    },
    [],
  );

  const deleteCustomPreset = useCallback(
    async (presetId: string) => {
      const response = (await fetchWithAuth(
        `/deepspace/chats/presets/custom/${encodeURIComponent(presetId)}`,
        { method: "DELETE" },
      )) as Response;
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        const message =
          body && typeof body === "object" && "detail" in body && typeof body.detail === "string"
            ? body.detail
            : "The custom preset could not be deleted.";
        throw new Error(message);
      }
      await load();
      setEditingPresetId(null);
      setNotice("The custom preset was deleted.");
    },
    [load],
  );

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

  const preset = presets.find((p) => p.id === editingPresetId);

  return (
    <div className="space-y-4">
      <div className="settings-card border-border/30 bg-card/50 rounded-2xl border p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h2 className="text-foreground text-sm font-bold tracking-tight">Agent presets</h2>
            <button
              type="button"
              onClick={() => setCreatingCustom((current) => !current)}
              className="border-primary/30 bg-primary/10 text-primary hover:bg-primary/20 rounded-lg border px-3 py-1.5 text-xs font-semibold tracking-[0.08em] uppercase transition-colors"
            >
              New custom preset
            </button>
          </div>
          <span className="text-muted-foreground text-xs">
            New conversations start in{" "}
            <code className="border-primary/25 bg-primary/10 text-primary rounded border px-2 py-0.5">
              {presets.find((p) => p.id === defaultPreset)?.name ?? defaultPreset}
            </code>
          </span>
        </div>
        <p className="text-muted-foreground mb-6 text-xs">
          Customize how the agent works, then save the preset as the default for new conversations.
          Custom settings override the built-in values.
        </p>
        {creatingCustom ? (
          <div className="border-primary/25 bg-primary/5 mb-4 rounded-xl border p-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-body text-sm font-medium">
                Name
                <input
                  value={newCustomName}
                  onChange={(event) => setNewCustomName(event.currentTarget.value)}
                  className="border-border/50 bg-background text-foreground focus:border-primary/50 mt-1.5 w-full rounded-lg border px-3 py-2.5 text-sm outline-none"
                  placeholder="Research safe mode"
                />
              </label>
              <label className="text-body text-sm font-medium">
                Description
                <input
                  value={newCustomDescription}
                  onChange={(event) => setNewCustomDescription(event.currentTarget.value)}
                  className="border-border/50 bg-background text-foreground focus:border-primary/50 mt-1.5 w-full rounded-lg border px-3 py-2.5 text-sm outline-none"
                  placeholder="What this preset is for"
                />
              </label>
            </div>
            <div className="mt-3 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCreatingCustom(false)}
                className="border-border/30 text-muted-foreground hover:border-primary/30 hover:bg-primary/10 rounded-lg border px-3 py-1.5 text-xs font-semibold uppercase"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!newCustomName.trim()}
                onClick={async () => {
                  try {
                    await createCustomPreset();
                  } catch (cause) {
                    setNotice(
                      cause instanceof Error
                        ? cause.message
                        : "The custom preset could not be created.",
                    );
                  }
                }}
                className="bg-primary text-primary-foreground rounded-lg px-3 py-1.5 text-xs font-semibold uppercase disabled:cursor-not-allowed disabled:opacity-50"
              >
                Create preset
              </button>
            </div>
          </div>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {presets.map((p) => (
            <PresetCard
              key={p.id}
              preset={p}
              settingsOverride={
                p.id === "custom" ? (p.settings ?? defaultCustomSettings) : undefined
              }
              isDefault={defaultPreset === p.id}
              isDeploymentDefault={deploymentDefault === p.id}
              isEditing={editingPresetId === p.id}
              onEdit={() => {
                if (!p.editable) return;
                setEditingPresetId(editingPresetId === p.id ? null : p.id);
                setDetailsPresetId(null);
                setCustomSettings(p.settings ?? (p.id === "custom" ? defaultCustomSettings : {}));
                setNotice(null);
              }}
              onDetails={(tab) => {
                setDetailsPresetId(p.id);
                setDetailsTab(tab);
                setEditingPresetId(null);
                setNotice(null);
              }}
              onSetDefault={async () => {
                try {
                  await saveUserDefault(p.id);
                  setNotice(`New conversations now start in ${p.name}.`);
                } catch (cause) {
                  setNotice(
                    cause instanceof Error ? cause.message : "The preset could not be saved.",
                  );
                }
              }}
              onDelete={
                p.id.startsWith("custom_")
                  ? async () => {
                      try {
                        await deleteCustomPreset(p.id);
                      } catch (cause) {
                        setNotice(
                          cause instanceof Error
                            ? cause.message
                            : "The custom preset could not be deleted.",
                        );
                      }
                    }
                  : undefined
              }
            />
          ))}
        </div>
      </div>

      {detailsPresetId && PRESET_DETAILS[detailsPresetId] ? (
        <div className="settings-card border-border/30 bg-card/50 rounded-2xl border p-6">
          <div className="mb-4 flex items-center justify-between gap-3">
            <h2 className="text-foreground text-sm font-bold tracking-tight">
              {presets.find((p) => p.id === detailsPresetId)?.name ?? detailsPresetId}
            </h2>
            <button
              type="button"
              onClick={() => setDetailsPresetId(null)}
              className="border-border/30 text-muted-foreground hover:border-primary/30 hover:bg-primary/10 hover:text-primary rounded-lg border px-3 py-1.5 text-xs font-semibold tracking-[0.12em] uppercase transition-colors"
            >
              <XIcon size={12} className="mr-1" /> Close
            </button>
          </div>
          <div className="bg-surface-2/50 mb-5 flex gap-1 rounded-xl p-1" role="tablist">
            {(["details", "how-to-use"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                role="tab"
                aria-selected={detailsTab === tab}
                onClick={() => setDetailsTab(tab)}
                className={`flex-1 rounded-lg px-3 py-2 text-xs font-semibold transition-colors ${
                  detailsTab === tab
                    ? "border-primary/35 bg-surface-0 text-foreground border shadow-sm"
                    : "text-muted-foreground hover:text-primary"
                }`}
              >
                {tab === "details" ? "Details" : "How to use"}
              </button>
            ))}
          </div>
          <h3 className="text-foreground mb-2 text-sm font-semibold">
            {detailsTab === "details" ? "What is included" : "When to choose it"}
          </h3>
          <p className="text-muted-foreground text-sm leading-6">
            {detailsTab === "details"
              ? PRESET_DETAILS[detailsPresetId].included
              : PRESET_DETAILS[detailsPresetId].when}
          </p>
        </div>
      ) : null}

      {notice ? (
        <div className="border-border/30 bg-card/50 text-muted-foreground rounded-xl border p-3 text-xs">
          {notice}
        </div>
      ) : null}

      {editingPresetId && preset && (
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -10 }}
          className="border-border/30 bg-card/50 rounded-2xl border p-6"
        >
          <div className="mb-6 flex items-center justify-between gap-3">
            <h2 className="text-foreground text-sm font-bold tracking-tight">
              Customize {preset.name}
            </h2>
            <button
              type="button"
              onClick={() => setEditingPresetId(null)}
              className="border-border/30 text-muted-foreground hover:border-primary/30 hover:bg-primary/10 hover:text-primary rounded-lg border px-3 py-1.5 text-xs font-semibold tracking-[0.12em] uppercase transition-colors"
            >
              <XIcon size={12} className="mr-1" /> Done
            </button>
          </div>

          <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
            <CollapsibleSection
              title="Preset identity"
              icon={<Sparkles size={14} />}
              className="xl:col-span-2"
            >
              <div className="grid gap-3 pt-3 sm:grid-cols-2">
                <label className="text-body text-sm font-medium">
                  Name
                  <input
                    value={customSettings.name ?? preset.name}
                    onChange={(event) =>
                      setCustomSettings({ ...customSettings, name: event.currentTarget.value })
                    }
                    className="border-border/50 bg-background text-foreground focus:border-primary/50 mt-1.5 w-full rounded-lg border px-3 py-2.5 text-sm outline-none"
                  />
                </label>
                <label className="text-body text-sm font-medium">
                  Description
                  <input
                    value={customSettings.description ?? preset.description}
                    onChange={(event) =>
                      setCustomSettings({
                        ...customSettings,
                        description: event.currentTarget.value,
                      })
                    }
                    className="border-border/50 bg-background text-foreground focus:border-primary/50 mt-1.5 w-full rounded-lg border px-3 py-2.5 text-sm outline-none"
                  />
                </label>
              </div>
            </CollapsibleSection>
            <CollapsibleSection title="Sandbox & permissions" icon={<ShieldCheck size={14} />}>
              <Select
                label="Sandbox mode"
                value={customSettings.sandbox_mode ?? null}
                onChange={(v) =>
                  setCustomSettings({ ...customSettings, sandbox_mode: v as string | null })
                }
                options={SANDBOX_MODES}
                description="Filesystem, network, and shell access for the agent"
              />
            </CollapsibleSection>

            <CollapsibleSection
              title="Reasoning & delegation"
              icon={<Brain size={14} />}
              className="xl:col-span-2"
            >
              <Select
                label="Reasoning effort"
                value={customSettings.reasoning_effort ?? null}
                onChange={(v) =>
                  setCustomSettings({ ...customSettings, reasoning_effort: v as string | null })
                }
                options={REASONING_EFFORTS}
                description="How much the model reasons before answering"
              />
              <Select
                label="Delegation depth"
                value={customSettings.subagent_max_depth ?? null}
                onChange={(v) =>
                  setCustomSettings({ ...customSettings, subagent_max_depth: v as number | null })
                }
                options={DELEGATION_DEPTHS}
                description="How many levels of subagent delegation are allowed"
              />
            </CollapsibleSection>

            <CollapsibleSection title="Performance & tools" icon={<SlidersHorizontal size={14} />}>
              <NumberInput
                label="Spill threshold (chars)"
                value={customSettings.spill_threshold_chars ?? null}
                onChange={(v) => setCustomSettings({ ...customSettings, spill_threshold_chars: v })}
                min={2000}
                max={500000}
                description="Output size before spilling to storage"
              />
              <Toggle
                label="Programmatic tool calling (PTC)"
                description="Allow the agent to write and execute programs"
                checked={customSettings.ptc_enabled ?? false}
                onChange={(v) => setCustomSettings({ ...customSettings, ptc_enabled: v })}
              />
              <Toggle
                label="Plan mode by default"
                description="Start each turn in plan mode"
                checked={customSettings.plan_mode_by_default ?? false}
                onChange={(v) => setCustomSettings({ ...customSettings, plan_mode_by_default: v })}
              />
            </CollapsibleSection>

            <CollapsibleSection
              title="Persona"
              icon={<Bot size={14} />}
              className="lg:col-span-2 xl:col-span-3"
            >
              <div className="grid gap-3 pt-3 lg:grid-cols-2">
                <label className="text-body text-sm font-medium">
                  Persona prefix
                  <textarea
                    value={customSettings.persona_prefix ?? ""}
                    onChange={(event) =>
                      setCustomSettings({
                        ...customSettings,
                        persona_prefix: event.currentTarget.value,
                      })
                    }
                    rows={4}
                    className="border-border/50 bg-background text-foreground focus:border-primary/50 mt-1.5 w-full resize-y rounded-lg border px-3 py-2.5 text-sm outline-none"
                    placeholder="Instructions added before the runtime persona"
                  />
                </label>
                <label className="text-body text-sm font-medium">
                  Persona suffix
                  <textarea
                    value={customSettings.persona_suffix ?? ""}
                    onChange={(event) =>
                      setCustomSettings({
                        ...customSettings,
                        persona_suffix: event.currentTarget.value,
                      })
                    }
                    rows={4}
                    className="border-border/50 bg-background text-foreground focus:border-primary/50 mt-1.5 w-full resize-y rounded-lg border px-3 py-2.5 text-sm outline-none"
                    placeholder="Instructions added after the runtime persona"
                  />
                </label>
              </div>
              <Toggle
                label="Include runtime context"
                description="Add current deployment and workspace context to the persona"
                checked={customSettings.persona_include_runtime_context ?? true}
                onChange={(v) =>
                  setCustomSettings({ ...customSettings, persona_include_runtime_context: v })
                }
              />
            </CollapsibleSection>

            <CollapsibleSection
              title="Native tools & plugins"
              icon={<Puzzle size={14} />}
              className="lg:col-span-2 xl:col-span-3"
            >
              <ToolAllowlistEditor
                catalogue={pluginCatalogue}
                value={customSettings.tools ?? customSettings.tool_allowlist}
                onChange={(tools) => {
                  const next = { ...customSettings };
                  delete next.tool_allowlist;
                  if (tools === undefined) delete next.tools;
                  else next.tools = tools;
                  setCustomSettings(next);
                }}
              />
            </CollapsibleSection>

            <div className="border-border/30 flex justify-end gap-3 border-t pt-4 lg:col-span-2 xl:col-span-3">
              <button
                type="button"
                onClick={() => setEditingPresetId(null)}
                className="border-border/30 text-muted-foreground hover:border-primary/30 hover:bg-primary/10 hover:text-primary rounded-lg border px-4 py-2 text-sm font-semibold tracking-[0.12em] uppercase transition-colors"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={saving === preset.id}
                onClick={async () => {
                  setSaving(preset.id);
                  setNotice(null);
                  try {
                    if (preset.id.startsWith("custom_")) {
                      await updateCustomPreset(preset.id, customSettings);
                      await saveUserDefault(preset.id);
                      await load();
                    } else {
                      await saveUserDefault(preset.id, customSettings);
                    }
                    setEditingPresetId(null);
                    setNotice(`New conversations now start in ${preset.name}.`);
                  } catch (cause) {
                    setNotice(
                      cause instanceof Error ? cause.message : "The preset could not be saved.",
                    );
                  } finally {
                    setSaving(null);
                  }
                }}
                className={`bg-primary text-primary-foreground rounded-lg px-4 py-2 text-sm font-semibold tracking-[0.12em] uppercase transition-colors ${
                  saving === preset.id ? "cursor-wait opacity-60" : ""
                }`}
              >
                {saving === preset.id ? (
                  <AverQelLoader size={14} className="mr-2 animate-spin" />
                ) : null}
                Save settings
              </button>
            </div>
          </div>
        </motion.div>
      )}

      <div className="settings-card border-border/30 bg-card/50 rounded-2xl border p-6">
        <h2 className="text-foreground mb-4 text-sm font-bold tracking-tight">
          Default preset for new conversations
        </h2>
        <Select
          label="Default preset"
          value={defaultPreset}
          onChange={async (v) => {
            if (v === null) return;
            try {
              await saveUserDefault(String(v));
              setNotice("The default preset was saved.");
            } catch (cause) {
              setNotice(cause instanceof Error ? cause.message : "The preset could not be saved.");
            }
          }}
          options={presets.map((p) => ({ value: p.id, label: p.name }))}
          description="Every new conversation starts in this mode"
        />
        <p className="text-muted-foreground pt-4 text-xs">
          Deployment default:{" "}
          <code className="border-primary/25 bg-primary/10 text-primary rounded border px-2 py-0.5">
            {presets.find((p) => p.id === deploymentDefault)?.name ?? deploymentDefault}
          </code>
        </p>
      </div>
    </div>
  );
}
