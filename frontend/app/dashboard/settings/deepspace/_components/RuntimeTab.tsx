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
  SANDBOX_MODES,
  REASONING_EFFORTS,
  DELEGATION_DEPTHS,
  ModeFlag,
  Row,
  Select,
  Toggle,
  NumberInput,
  CollapsibleSection,
  ToolAllowlistEditor,
  type SandboxStatus,
  type RuntimeStatus,
  type SelectOption,
} from "./settings-primitives";

export function RuntimeTab() {
  const [status, setStatus] = useState<RuntimeStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const statusRef = useRef<RuntimeStatus | null>(null);
  const requestInFlight = useRef(false);
  const mounted = useRef(false);

  const refreshRuntime = useCallback(async () => {
    if (requestInFlight.current) return;
    requestInFlight.current = true;
    if (statusRef.current) setRefreshing(true);
    else setError(null);
    try {
      const response = (await fetchWithAuth("/deepspace/sandbox/runtime", {
        cache: "no-store",
      })) as Response;
      if (!response.ok) throw new Error("Runtime status request failed");
      const nextStatus = (await response.json()) as RuntimeStatus;
      statusRef.current = nextStatus;
      if (mounted.current) {
        setStatus(nextStatus);
        setError(null);
        setRefreshError(null);
      }
    } catch {
      if (mounted.current) {
        if (statusRef.current) {
          setRefreshError("Refresh failed. Showing the last successful runtime status.");
        } else {
          setError("The DeepSpace runtime settings could not be loaded.");
        }
      }
    } finally {
      requestInFlight.current = false;
      if (mounted.current) setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    const refreshWhenVisible = () => {
      if (document.visibilityState !== "hidden") void refreshRuntime();
    };
    const initialRefresh = window.setTimeout(() => void refreshRuntime(), 0);
    const interval = window.setInterval(refreshWhenVisible, 10_000);
    window.addEventListener("focus", refreshWhenVisible);
    document.addEventListener("visibilitychange", refreshWhenVisible);
    return () => {
      mounted.current = false;
      window.clearTimeout(initialRefresh);
      window.clearInterval(interval);
      window.removeEventListener("focus", refreshWhenVisible);
      document.removeEventListener("visibilitychange", refreshWhenVisible);
    };
  }, [refreshRuntime]);

  const loading = status === null && error === null;
  const sandbox = status?.sandbox;
  const runnerAvailable = sandbox?.available === true;
  const enforcement = sandbox?.enforcement ?? sandbox?.boundary;
  const legacyContract =
    typeof status?.contract_version !== "number" || status.contract_version < 4;
  const observedAt = status?.observed_at ? new Date(status.observed_at) : null;
  const readWriteCage =
    sandbox?.full_filesystem_isolation ??
    (sandbox?.enforcement === undefined ? undefined : sandbox.enforcement === "full");
  const networkIsolation =
    sandbox?.network_isolation_supported ??
    (sandbox?.enforcement === undefined ? undefined : sandbox.enforcement === "full");
  const fullBoundaryActive = runnerAvailable && enforcement === "full";
  const partialBoundaryActive = runnerAvailable && enforcement === "partial";
  const computerOperations = Object.values(status?.computer_use?.operations ?? {});
  const readyComputerOperations = computerOperations.filter(
    (operation) => operation.available === true,
  ).length;

  const runtimeSections = [
    {
      key: "sandbox",
      title: "Sandbox & Isolation",
      icon: ShieldCheck,
      description: "Operating-system cage, network, and backend",
    },
    {
      key: "permissions",
      title: "Permissions & Approvals",
      icon: ShieldCheck,
      description: "Permission mode, approval mode, shell access",
    },
    {
      key: "tools",
      title: "Tools & Performance",
      icon: SlidersHorizontal,
      description: "Parallel budget, spill threshold, PTC, Plan mode",
    },
    {
      key: "model",
      title: "Model Selection",
      icon: Brain,
      description: "Automatic or manual model selection and automatic choice",
    },
    {
      key: "features",
      title: "Advanced Features",
      icon: Sparkles,
      description: "Browser automation, computer use, ACP bridge, agent teams, SSH runtime",
    },
  ];

  return (
    <div className="space-y-4">
      <div className="border-glass-border bg-surface-1/70 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs">
        <div className="text-muted-foreground" role="status" aria-live="polite">
          {observedAt && !Number.isNaN(observedAt.getTime())
            ? `Observed ${observedAt.toLocaleString()}`
            : status
              ? "Backend observation time not reported"
              : "Loading current backend status"}
          {legacyContract && status ? " · Backend status is older or incomplete" : ""}
        </div>
        <button
          type="button"
          onClick={() => void refreshRuntime()}
          disabled={refreshing || loading}
          className="border-glass-border text-muted-foreground hover:text-foreground inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 transition-colors disabled:cursor-wait disabled:opacity-60"
          aria-label="Refresh DeepSpace runtime status"
        >
          <RefreshCw size={13} className={refreshing ? "animate-spin" : ""} />
          {refreshing ? "Refreshing" : "Refresh"}
        </button>
      </div>

      {legacyContract && status ? (
        <div
          className="border-warning/35 bg-warning/10 text-warning-foreground rounded-xl border p-3 text-xs leading-5"
          role="status"
        >
          This backend returned an older or incomplete runtime status. Capability rows use its
          reported enforcement level when possible; other missing fields show “Not reported.”
          Restart the local backend after updating it to load the current status contract.
        </div>
      ) : null}
      {refreshError ? (
        <div
          className="border-warning/35 bg-warning/10 text-warning-foreground rounded-xl border p-3 text-xs"
          role="status"
        >
          {refreshError}
        </div>
      ) : null}

      <section
        aria-label="Live agent activity"
        className="border-glass-border bg-surface-1/70 space-y-3 rounded-xl border p-4"
      >
        <div>
          <h3 className="text-sm font-medium">Live agent activity</h3>
          <p className="text-muted-foreground mt-1 text-xs">
            Read-only status, refreshed every 10 seconds. Activity counts are scoped to your
            account.
          </p>
        </div>
        {status?.activity?.status === "available" ? (
          <>
            <div className="divide-border/30 divide-y">
              <Row
                label="Background workers"
                value={`${status.activity.workers?.status ?? "Not reported"} · ${status.activity.workers?.worker_count ?? "?"} worker(s) · ${status.activity.workers?.mode ?? "unknown mode"}`}
              />
              <Row
                label="Shared tool gate"
                value={status.activity.execution_gate?.status ?? "Not reported"}
                tone={status.activity.execution_gate?.status === "available" ? "good" : "warn"}
              />
              <Row
                label="Agent jobs"
                value={`${status.activity.jobs?.running ?? 0} running · ${status.activity.jobs?.queued ?? 0} queued · ${status.activity.jobs?.failed_last_24h ?? 0} failed in 24h`}
              />
              <Row
                label="Tools currently running"
                value={String(status.activity.active_tools?.length ?? 0)}
              />
            </div>
            {(status.activity.active_tools?.length ?? 0) > 0 ? (
              <ul className="space-y-1 text-xs" aria-label="Active tools">
                {status.activity.active_tools?.map((item, index) => (
                  <li key={`${item.agent}-${item.tool_name}-${index}`}>
                    <span className="font-medium">{item.tool_name}</span>
                    <span className="text-muted-foreground"> · {item.agent}</span>
                  </li>
                ))}
              </ul>
            ) : null}
            {(status.activity.agents?.length ?? 0) > 0 ? (
              <ul className="space-y-1 text-xs" aria-label="Active agents">
                {status.activity.agents?.map((agent, index) => (
                  <li key={`${agent.label}-${agent.depth}-${index}`}>
                    <span className="font-medium">{agent.label}</span>
                    <span className="text-muted-foreground"> · {agent.status}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground text-xs">No active or queued agents.</p>
            )}
          </>
        ) : (
          <p className="text-warning-foreground text-xs" role="status">
            {status?.activity?.reason ?? "Live agent activity is not available from this backend."}
          </p>
        )}
      </section>

      {runtimeSections.map((section) => (
        <CollapsibleSection
          key={section.key}
          title={section.title}
          icon={<section.icon size={14} />}
        >
          <p className="text-muted-foreground mb-4 text-xs">{section.description}</p>
          <div className="divide-border/30 divide-y">
            {section.key === "sandbox" && status && (
              <>
                <Row
                  label="Sandbox backend"
                  value={`${sandbox?.selected ?? "Not reported"} (configured: ${sandbox?.configured ?? "Not reported"})`}
                />
                <Row
                  label="Operating-system cage"
                  value={
                    sandbox?.available === undefined
                      ? "Not reported"
                      : !runnerAvailable
                        ? "Unavailable on this host"
                        : enforcement === "full"
                          ? "Active · full boundary"
                          : enforcement === "partial"
                            ? "Available · partial boundary"
                            : "Available · boundary not reported"
                  }
                  tone={runnerAvailable && enforcement === "full" ? "good" : "warn"}
                />
                <Row
                  label="Network in Workspace mode"
                  value={
                    sandbox?.network === undefined
                      ? "Not reported"
                      : sandbox.network
                        ? "Allowed by deployment policy"
                        : "Blocked by deployment policy"
                  }
                />
                <Row label="Platform" value={sandbox?.platform ?? "Not reported"} />
                <Row label="Enforcement" value={enforcement ?? "Not reported"} />
                <Row
                  label="Runner options"
                  value={
                    sandbox?.runner_options === undefined
                      ? "Not reported"
                      : sandbox.runner_options.length
                        ? sandbox.runner_options.join(", ")
                        : "None on this platform"
                  }
                />
                <Row
                  label="Read-only / Workspace cage"
                  value={
                    readWriteCage === undefined
                      ? "Not reported"
                      : readWriteCage
                        ? "Available"
                        : "Unavailable"
                  }
                  tone={readWriteCage ? "good" : "warn"}
                />
                <Row
                  label="Network isolation support"
                  value={
                    networkIsolation === undefined
                      ? "Not reported"
                      : networkIsolation
                        ? "Available"
                        : "Unavailable"
                  }
                  tone={networkIsolation ? "good" : "warn"}
                />
                <Row
                  label="Isolated code execution"
                  value={
                    status.isolated_sandbox?.enabled === undefined
                      ? "Not reported"
                      : !status.isolated_sandbox.enabled
                        ? "Disabled"
                        : status.isolated_sandbox.available
                          ? `Ready · ${status.isolated_sandbox.executor ?? "executor"} · ${(status.isolated_sandbox.languages ?? []).join(", ")}`
                          : status.isolated_sandbox.configured
                            ? "Enabled · runtime unavailable"
                            : "Enabled · runtime not configured"
                  }
                  tone={status.isolated_sandbox?.available ? "good" : "warn"}
                />
              </>
            )}
            {section.key === "permissions" && status && (
              <>
                {status.permission_default !== undefined ||
                status.permission_maximum !== undefined ? (
                  <>
                    <Row
                      label="Deployment default"
                      value={status.permission_default ?? "Not reported"}
                    />
                    <Row
                      label="Deployment maximum"
                      value={status.permission_maximum ?? "Not reported"}
                    />
                  </>
                ) : status.permission_mode !== undefined ? (
                  <Row
                    label="Deployment permission policy (legacy)"
                    value={status.permission_mode}
                  />
                ) : (
                  <Row label="Deployment permission policy" value="Not reported" />
                )}
                <Row
                  label="Restricted modes"
                  value={
                    status.restricted_modes_fail_closed === undefined
                      ? "Not reported"
                      : status.restricted_modes_fail_closed
                        ? "Fail closed"
                        : "Not guaranteed"
                  }
                />
                <Row label="Approval mode" value={status.approval_mode ?? "Not reported"} />
                <Row
                  label="Local shell tools"
                  value={
                    status.shell_enabled === undefined
                      ? "Not reported"
                      : status.shell_enabled
                        ? "Enabled"
                        : "Disabled"
                  }
                  tone={status.shell_enabled ? "good" : "warn"}
                />
                <Row
                  label="Persistent terminal sessions"
                  value={
                    status.terminal_enabled === undefined
                      ? "Not reported"
                      : status.terminal_enabled
                        ? "Enabled"
                        : "Disabled"
                  }
                  tone={status.terminal_enabled ? "good" : "warn"}
                />
              </>
            )}
            {section.key === "tools" && status && (
              <>
                <Row
                  label="Parallel tool budget"
                  value={
                    status.max_concurrent_tools === undefined
                      ? "Not reported"
                      : `${status.max_concurrent_tools} at a time`
                  }
                />
                <Row
                  label="Spill threshold"
                  value={
                    status.spill_threshold_chars === undefined
                      ? "Not reported"
                      : `${status.spill_threshold_chars} characters`
                  }
                />
                <Row
                  label="Programmatic tool calling (PTC)"
                  value={
                    status.ptc_enabled === undefined
                      ? "Not reported"
                      : status.ptc_enabled
                        ? "Enabled"
                        : "Disabled"
                  }
                />
                <Row
                  label="Plan mode"
                  value={
                    status.plan_mode_enabled === undefined
                      ? "Not reported"
                      : status.plan_mode_enabled
                        ? "Enabled"
                        : "Disabled"
                  }
                />
              </>
            )}
            {section.key === "model" && status && (
              <>
                <Row
                  label="Model selection"
                  value={
                    status.model_selection_mode === undefined
                      ? "Not reported"
                      : status.model_selection_mode === "auto"
                        ? "DeepSpace chooses the model"
                        : "The user chooses the model"
                  }
                />
                <Row
                  label="Auto model choice"
                  value={
                    status.model_auto_choice_enabled === undefined
                      ? "Not reported"
                      : status.model_auto_choice_enabled
                        ? "Enabled"
                        : "Disabled"
                  }
                />
              </>
            )}
            {section.key === "features" && status && (
              <>
                <Row
                  label="Browser automation"
                  value={
                    status.browser_automation === undefined
                      ? "Not reported"
                      : status.browser_automation.available === true
                        ? `Available · ${status.browser_automation.browser_type ?? "browser"}`
                        : `Unavailable · ${status.browser_automation.reason ?? "runtime prerequisites missing"}`
                  }
                  tone={status.browser_automation?.available ? "good" : "warn"}
                />
                <Row
                  label="Computer use"
                  value={
                    status.computer_use === undefined
                      ? "Not reported"
                      : status.computer_use.available === true
                        ? `Available · ${status.computer_use.provider ?? "desktop"}${
                            computerOperations.length > 0
                              ? ` · ${readyComputerOperations}/${computerOperations.length} tools ready`
                              : ""
                          }`
                        : `Unavailable · ${status.computer_use.reason ?? "runtime prerequisites missing"}`
                  }
                  tone={
                    status.computer_use?.available &&
                    (computerOperations.length === 0 ||
                      readyComputerOperations === computerOperations.length)
                      ? "good"
                      : "warn"
                  }
                />
                <Row
                  label="Agent Client Protocol bridge"
                  value={
                    status.acp_enabled === undefined
                      ? "Not reported"
                      : status.acp_enabled
                        ? "Enabled"
                        : "Disabled"
                  }
                />
                <Row
                  label="Agent teams"
                  value={
                    status.agent_team_enabled === undefined
                      ? "Not reported"
                      : status.agent_team_enabled
                        ? "Enabled"
                        : "Disabled"
                  }
                />
                <Row
                  label="Remote runtime (SSH)"
                  value={
                    status.ssh_runtime_enabled === undefined
                      ? "Not reported"
                      : status.ssh_runtime_enabled
                        ? "Enabled"
                        : "Disabled"
                  }
                />
              </>
            )}
          </div>
        </CollapsibleSection>
      ))}

      {loading ? (
        <div className="flex items-center justify-center py-16">
          <AverQelLoader size={28} className="text-muted-foreground animate-spin" />
        </div>
      ) : null}

      {error ? (
        <div
          className="border-destructive/30 bg-destructive/10 text-destructive/90 rounded-xl border p-4 text-sm"
          role="alert"
        >
          <TriangleAlert size={14} className="mr-2" />
          {error}
        </div>
      ) : null}

      {sandbox?.available === false && !loading && !error ? (
        <div className="border-warning/35 bg-warning/10 text-warning-foreground flex items-start gap-3 rounded-xl border p-4 text-sm leading-5">
          <TriangleAlert size={14} className="mt-0.5 shrink-0" />
          <div>
            <p className="font-medium">No operating-system cage available</p>
            <p className="text-warning-foreground/85 mt-1">
              Read-only and Workspace shell or terminal commands will fail closed. Full access can
              run with the local operating-system account&apos;s rights and requires the applicable
              approvals.
            </p>
          </div>
        </div>
      ) : null}

      {partialBoundaryActive ? (
        <div className="border-warning/35 bg-warning/10 text-warning-foreground flex items-start gap-3 rounded-xl border p-4 text-sm leading-5">
          <TriangleAlert size={14} className="mt-0.5 shrink-0" />
          <div>
            <p className="font-medium">Partial operating-system boundary</p>
            <p className="text-warning-foreground/85 mt-1">
              {sandbox?.selected} does not enforce both filesystem and network isolation. Read-only
              and Workspace shell or terminal commands fail closed; Full access runs with the local
              operating-system account&apos;s rights.
            </p>
          </div>
        </div>
      ) : null}

      {fullBoundaryActive ? (
        <div className="border-success/35 bg-success/10 text-success-foreground flex items-start gap-3 rounded-xl border p-4 text-sm leading-5">
          <Check size={14} className="mt-0.5 shrink-0" />
          <div>
            <p className="font-medium">Operating-system cage active</p>
            <p className="text-success-foreground/85 mt-1">
              Read-only and Workspace shell or terminal commands use the{" "}
              <code className="bg-success/15 text-success-foreground rounded px-1 py-0.5">
                {sandbox?.selected}
              </code>{" "}
              boundary. Full access commands run outside this cage with the local OS account&apos;s
              permissions.
            </p>
          </div>
        </div>
      ) : null}

      {sandbox?.available === undefined && !loading && status ? (
        <div
          className="border-warning/35 bg-warning/10 text-warning-foreground rounded-xl border p-4 text-sm"
          role="status"
        >
          The backend did not report whether an operating-system cage is available.
        </div>
      ) : null}
    </div>
  );
}
