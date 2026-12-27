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
import PluginInventoryTab from "./_components/PluginInventoryTab";
import { listPluginCatalogue, type PluginCatalogue } from "./_lib/plugin-api";
import {
  broadcastDefaultPresetChanged,
  subscribeDefaultPresetChanged,
} from "@/app/dashboard/deepspace/_lib/api/agent-mode-api";

import { RuntimeTab } from "./_components/RuntimeTab";
import { PresetsTab } from "./_components/PresetsTab";
import { AgentModesTab } from "./_components/AgentModesTab";

type Tab = "runtime" | "presets" | "agent-modes" | "plugins";

const TABS: { id: Tab; label: string; icon: typeof ShieldCheck }[] = [
  { id: "runtime", label: "Runtime", icon: ShieldCheck },
  { id: "presets", label: "Presets", icon: Sparkles },
  { id: "agent-modes", label: "Agent Modes", icon: Bot },
  { id: "plugins", label: "Plugins", icon: Puzzle },
];

export default function DeepSpaceSettingsPage() {
  const [activeTab, setActiveTab] = useState<Tab>("runtime");

  return (
    <div className="deepspace-settings-scope w-full space-y-6">
      <DashboardSectionHeader
        title="DeepSpace"
        subtitle="Configure the agent runtime, presets, and agent modes"
        icon={ShieldCheck}
        accentClassName="bg-emerald-500 text-emerald-500"
        accentGlowClassName="shadow-[0_0_24px_-4px_rgba(16,185,129,0.35)]"
        backHref="/dashboard/settings"
        backLabel="Back To Settings"
      />

      <div className="border-border flex flex-wrap gap-2 border-b" role="tablist">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            aria-selected={activeTab === tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`flex items-center gap-2 rounded-t-xl px-4 py-2.5 text-sm font-semibold tracking-[0.05em] uppercase transition-colors ${
              activeTab === tab.id
                ? "border-primary bg-primary/10 text-foreground border-b-2"
                : "text-muted-foreground hover:bg-primary/10 hover:text-primary"
            }`}
          >
            <tab.icon size={14} className="shrink-0" />
            {tab.label}
          </button>
        ))}
      </div>

      <AnimatePresence mode="wait">
        <motion.div
          key={activeTab}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.2 }}
        >
          {activeTab === "runtime" && <RuntimeTab />}
          {activeTab === "presets" && <PresetsTab />}
          {activeTab === "agent-modes" && <AgentModesTab />}
          {activeTab === "plugins" && <PluginInventoryTab />}
        </motion.div>
      </AnimatePresence>
    </div>
  );
}
