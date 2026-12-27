"use client";

import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, Play, Plus, ShieldCheck, Trash2, X } from "lucide-react";
import toast from "react-hot-toast";
import { SourceLogo } from "@/app/components/icons/SourceLogos";
import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";
import {
  type BuiltInIntegration,
  checkConnectorHealth,
  type ConnectorRecord,
  createConnector,
  deleteConnector,
  listConnectors,
  listIntegrations,
  syncConnector,
} from "@/lib/api/connectors";

interface BuiltInSourcesModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSynced: () => void;
}

const DEFAULT_CONFIG_BY_SLUG: Record<string, Record<string, string>> = {
  "web-crawler": { url: "", max_depth: "1", max_pages: "20", render_js: "auto" },
  "git-repo": { provider: "github", repo_url: "", branch: "", base_url: "", max_files: "80" },
  "youtube-transcript": { url: "", languages: "en", include_timestamps: "true" },
  "obsidian-vault": { vault_path: "", max_notes: "200" },
  confluence: { base_url: "", space_key: "", email: "", max_pages: "50" },
  "paperless-ngx": { base_url: "", query: "", max_documents: "50" },
};

export default function BuiltInSourcesModal({
  isOpen,
  onClose,
  onSynced,
}: BuiltInSourcesModalProps) {
  const [mounted, setMounted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [integrations, setIntegrations] = useState<BuiltInIntegration[]>([]);
  const [connectors, setConnectors] = useState<ConnectorRecord[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string>("web-crawler");
  const [name, setName] = useState<string>("");
  const [syncFrequency, setSyncFrequency] = useState<string>("daily");
  const [fields, setFields] = useState<Record<string, string>>(
    DEFAULT_CONFIG_BY_SLUG["web-crawler"],
  );
  const [secretToken, setSecretToken] = useState<string>("");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [ints, conns] = await Promise.all([listIntegrations(), listConnectors()]);
      setIntegrations(ints);
      setConnectors(conns);
      if (ints.length > 0 && !ints.some((item) => item.slug === selectedSlug)) {
        const firstSlug = ints[0].slug;
        setSelectedSlug(firstSlug);
        setFields(DEFAULT_CONFIG_BY_SLUG[firstSlug] ?? {});
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to load sources");
    } finally {
      setLoading(false);
    }
  }, [selectedSlug]);

  useEffect(() => {
    const timer = window.setTimeout(() => setMounted(true), 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (isOpen) {
      queueMicrotask(() => void loadData());
    }
  }, [isOpen, loadData]);

  const selectedIntegration = integrations.find((item) => item.slug === selectedSlug);
  const integrationById = new Map(integrations.map((item) => [item.id, item]));

  const selectSource = (slug: string) => {
    setSelectedSlug(slug);
    setFields({ ...(DEFAULT_CONFIG_BY_SLUG[slug] ?? {}) });
    setSecretToken("");
    setName("");
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedIntegration) return;
    setSaving(true);
    try {
      const config: Record<string, unknown> = { ...fields };
      for (const numericKey of [
        "max_depth",
        "max_pages",
        "max_files",
        "max_notes",
        "max_documents",
      ]) {
        if (numericKey in config && config[numericKey] !== "") {
          config[numericKey] = Number(config[numericKey]);
        }
      }
      if (selectedSlug === "youtube-transcript") {
        config.languages = String(fields.languages || "en")
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
        config.include_timestamps = fields.include_timestamps !== "false";
      }

      const credentials: Record<string, string> = {};
      if (secretToken.trim()) {
        if (selectedSlug === "git-repo") {
          credentials.access_token = secretToken.trim();
        } else {
          credentials.api_token = secretToken.trim();
        }
      }

      const created = await createConnector({
        integration_id: selectedIntegration.id,
        name: name.trim() || `${selectedIntegration.name} Source`,
        config,
        credentials: Object.keys(credentials).length > 0 ? credentials : undefined,
        sync_frequency: syncFrequency,
      });
      toast.success(`Added ${created.name}`);
      setSecretToken("");
      setName("");
      await loadData();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not add source");
    } finally {
      setSaving(false);
    }
  };

  const handleSync = async (connectorId: string) => {
    setBusyId(connectorId);
    try {
      const res = await syncConnector(connectorId);
      const status = String(res.status || "success");
      if (status === "error") {
        toast.error(String(res.message || "Sync failed"));
      } else {
        toast.success(String(res.message || "Sync completed"));
        onSynced();
      }
      await loadData();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Sync failed");
    } finally {
      setBusyId(null);
    }
  };

  const handleHealth = async (connectorId: string) => {
    setBusyId(connectorId);
    try {
      const res = await checkConnectorHealth(connectorId);
      if (res.healthy) {
        toast.success("Source is healthy and reachable");
      } else {
        toast.error(String(res.message || "Health check failed"));
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Health check failed");
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (connectorId: string) => {
    setBusyId(connectorId);
    try {
      await deleteConnector(connectorId);
      toast.success("Source removed");
      await loadData();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to remove source");
    } finally {
      setBusyId(null);
    }
  };

  if (!mounted) return null;

  return createPortal(
    <AnimatePresence>
      {isOpen && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={(e) => {
            if (e.target === e.currentTarget) onClose();
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
        >
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 12 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 12 }}
            className="theme-panel border-glass-border bg-background/95 relative flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-3xl border shadow-2xl"
          >
            <div className="border-glass-border flex items-center justify-between border-b px-6 py-4">
              <div>
                <h2 className="text-foreground text-lg font-black tracking-tight">
                  Built-in Knowledge Sources
                </h2>
                <p className="text-muted-foreground text-xs">
                  Zero-broker ingestion directly into Documents Hub — no Composio key required.
                </p>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close built-in sources"
                className="text-muted-foreground hover:text-foreground rounded-xl p-2 transition"
              >
                <X size={18} />
              </button>
            </div>

            <div className="grid flex-1 gap-6 overflow-y-auto p-6 md:grid-cols-12">
              <div className="space-y-3 md:col-span-5">
                <p className="text-muted-foreground text-[11px] font-bold tracking-widest uppercase">
                  Select a Built-in Loader
                </p>
                {loading && integrations.length === 0 ? (
                  <div className="flex items-center gap-2 py-6 text-sm">
                    <AverQelLoader size={18} /> Loading sources...
                  </div>
                ) : (
                  <div className="grid gap-2">
                    {integrations.map((item) => {
                      const active = item.slug === selectedSlug;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => selectSource(item.slug)}
                          className={`flex items-start gap-3 rounded-2xl border p-3 text-left transition ${
                            active
                              ? "border-primary bg-primary/10"
                              : "border-glass-border bg-foreground/[0.02] hover:bg-foreground/[0.05]"
                          }`}
                        >
                          <div className="bg-background/80 border-glass-border mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border">
                            <SourceLogo slug={item.slug} className="h-5 w-5" />
                          </div>
                          <div className="min-w-0">
                            <div className="text-foreground text-sm font-bold">{item.name}</div>
                            <div className="text-muted-foreground line-clamp-2 text-xs">
                              {item.description}
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>

              <div className="space-y-6 md:col-span-7">
                <form
                  onSubmit={handleCreate}
                  className="border-glass-border bg-foreground/[0.02] space-y-3 rounded-2xl border p-4"
                >
                  <div className="flex items-center gap-2">
                    <SourceLogo slug={selectedSlug} className="h-5 w-5" />
                    <h3 className="text-foreground text-sm font-black">
                      Configure {selectedIntegration?.name || selectedSlug}
                    </h3>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="block text-xs">
                      <span className="text-muted-foreground mb-1 block font-semibold">
                        Display Name
                      </span>
                      <input
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        placeholder={`${selectedIntegration?.name || "Source"} Sync`}
                        className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                      />
                    </label>
                    <label className="block text-xs">
                      <span className="text-muted-foreground mb-1 block font-semibold">
                        Sync Schedule
                      </span>
                      <select
                        value={syncFrequency}
                        onChange={(e) => setSyncFrequency(e.target.value)}
                        className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                      >
                        <option value="manual">Manual</option>
                        <option value="hourly">Hourly</option>
                        <option value="daily">Daily</option>
                        <option value="weekly">Weekly</option>
                      </select>
                    </label>
                  </div>

                  {selectedSlug === "web-crawler" && (
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="block text-xs sm:col-span-2">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Start URL
                        </span>
                        <input
                          required
                          value={fields.url || ""}
                          onChange={(e) => setFields({ ...fields, url: e.target.value })}
                          placeholder="https://docs.example.com"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Max Depth (0–3)
                        </span>
                        <input
                          type="number"
                          min={0}
                          max={3}
                          value={fields.max_depth || "1"}
                          onChange={(e) => setFields({ ...fields, max_depth: e.target.value })}
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Max Pages (1–50)
                        </span>
                        <input
                          type="number"
                          min={1}
                          max={50}
                          value={fields.max_pages || "20"}
                          onChange={(e) => setFields({ ...fields, max_pages: e.target.value })}
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                    </div>
                  )}

                  {selectedSlug === "git-repo" && (
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Git Host
                        </span>
                        <select
                          value={fields.provider || "github"}
                          onChange={(e) => setFields({ ...fields, provider: e.target.value })}
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        >
                          <option value="github">GitHub</option>
                          <option value="gitlab">GitLab</option>
                          <option value="gitea">Gitea</option>
                        </select>
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Repository (owner/repo or URL)
                        </span>
                        <input
                          required
                          value={fields.repo_url || ""}
                          onChange={(e) => setFields({ ...fields, repo_url: e.target.value })}
                          placeholder="owner/repo"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Branch (optional)
                        </span>
                        <input
                          value={fields.branch || ""}
                          onChange={(e) => setFields({ ...fields, branch: e.target.value })}
                          placeholder="main"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Access Token (encrypted, optional)
                        </span>
                        <input
                          type="password"
                          value={secretToken}
                          onChange={(e) => setSecretToken(e.target.value)}
                          placeholder="ghp_... / glpat-..."
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                    </div>
                  )}

                  {selectedSlug === "youtube-transcript" && (
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="block text-xs sm:col-span-2">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          YouTube Video URL
                        </span>
                        <input
                          required
                          value={fields.url || ""}
                          onChange={(e) => setFields({ ...fields, url: e.target.value })}
                          placeholder="https://www.youtube.com/watch?v=..."
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Preferred Languages
                        </span>
                        <input
                          value={fields.languages || "en"}
                          onChange={(e) => setFields({ ...fields, languages: e.target.value })}
                          placeholder="en, de"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                    </div>
                  )}

                  {selectedSlug === "obsidian-vault" && (
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="block text-xs sm:col-span-2">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Local Vault Directory Path
                        </span>
                        <input
                          required
                          value={fields.vault_path || ""}
                          onChange={(e) => setFields({ ...fields, vault_path: e.target.value })}
                          placeholder="/home/user/Documents/MyVault"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                    </div>
                  )}

                  {selectedSlug === "confluence" && (
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Confluence Base URL
                        </span>
                        <input
                          required
                          value={fields.base_url || ""}
                          onChange={(e) => setFields({ ...fields, base_url: e.target.value })}
                          placeholder="https://your-org.atlassian.net"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Space Key
                        </span>
                        <input
                          required
                          value={fields.space_key || ""}
                          onChange={(e) => setFields({ ...fields, space_key: e.target.value })}
                          placeholder="ENG"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Email (Cloud)
                        </span>
                        <input
                          value={fields.email || ""}
                          onChange={(e) => setFields({ ...fields, email: e.target.value })}
                          placeholder="you@company.com"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          API Token (encrypted)
                        </span>
                        <input
                          type="password"
                          value={secretToken}
                          onChange={(e) => setSecretToken(e.target.value)}
                          placeholder="Atlassian API token"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                    </div>
                  )}

                  {selectedSlug === "paperless-ngx" && (
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          Paperless-ngx URL
                        </span>
                        <input
                          required
                          value={fields.base_url || ""}
                          onChange={(e) => setFields({ ...fields, base_url: e.target.value })}
                          placeholder="https://paperless.example.com"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                      <label className="block text-xs">
                        <span className="text-muted-foreground mb-1 block font-semibold">
                          API Token (encrypted)
                        </span>
                        <input
                          type="password"
                          value={secretToken}
                          onChange={(e) => setSecretToken(e.target.value)}
                          placeholder="Paperless API token"
                          className="border-glass-border bg-background w-full rounded-xl border px-3 py-2 text-xs"
                        />
                      </label>
                    </div>
                  )}

                  <div className="flex justify-end pt-1">
                    <button
                      type="submit"
                      disabled={saving || !selectedIntegration}
                      className="bg-primary text-primary-foreground inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition hover:brightness-110 disabled:opacity-50"
                    >
                      <Plus size={14} />
                      {saving ? "Saving..." : "Connect Source"}
                    </button>
                  </div>
                </form>

                <div className="space-y-2">
                  <p className="text-muted-foreground text-[11px] font-bold tracking-widest uppercase">
                    Connected Sources ({connectors.length})
                  </p>
                  {connectors.length === 0 ? (
                    <div className="border-glass-border text-muted-foreground rounded-2xl border border-dashed p-4 text-xs">
                      No sources connected yet. Add one above to sync directly into Documents Hub.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {connectors.map((conn) => {
                        const parent = integrationById.get(conn.integration_id);
                        const slug = parent?.slug || "web-crawler";
                        const isBusy = busyId === conn.id;
                        return (
                          <div
                            key={conn.id}
                            className="border-glass-border bg-foreground/[0.02] flex items-center justify-between gap-3 rounded-2xl border p-3"
                          >
                            <div className="flex min-w-0 items-center gap-3">
                              <SourceLogo slug={slug} className="h-5 w-5 shrink-0" />
                              <div className="min-w-0">
                                <div className="flex items-center gap-2">
                                  <span className="text-foreground truncate text-xs font-bold">
                                    {conn.name}
                                  </span>
                                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-400">
                                    <CheckCircle2 size={10} />
                                    {conn.status}
                                  </span>
                                </div>
                                <div className="text-muted-foreground truncate text-[11px]">
                                  {parent?.name || slug} • {conn.sync_frequency}
                                  {conn.last_sync_at
                                    ? ` • Last sync ${new Date(conn.last_sync_at).toLocaleString()}`
                                    : ""}
                                </div>
                              </div>
                            </div>
                            <div className="flex shrink-0 items-center gap-1.5">
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void handleHealth(conn.id)}
                                title="Check health"
                                className="border-glass-border hover:bg-foreground/10 rounded-lg border p-1.5 text-xs transition"
                              >
                                <ShieldCheck size={14} />
                              </button>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void handleSync(conn.id)}
                                title="Sync now"
                                className="bg-primary/15 text-primary hover:bg-primary/25 inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-bold transition"
                              >
                                <Play size={12} />
                                Sync
                              </button>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void handleDelete(conn.id)}
                                title="Remove source"
                                className="rounded-lg p-1.5 text-rose-400 transition hover:bg-rose-500/15"
                              >
                                <Trash2 size={14} />
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
