"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import toast from "react-hot-toast";
import { BellRing, CheckCheck, RefreshCw, Trash2 } from "lucide-react";
import DashboardSectionHeader from "@/app/components/ui/navigation/DashboardSectionHeader";
import { fetchWithAuth } from "@/lib/api";

type Item = {
  id: string;
  source: "application" | "collection";
  event_domain?: string;
  event_type: string;
  title: string;
  message: string;
  href?: string | null;
  collection_id?: string | null;
  collection_name?: string;
  created_at: string;
  read_at: string | null;
};

export default function NotificationsPage() {
  const router = useRouter();
  const [items, setItems] = useState<Item[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [offsets, setOffsets] = useState({ application: 0, collection: 0 });
  const [hasOlder, setHasOlder] = useState({ application: false });
  const [loadingOlder, setLoadingOlder] = useState(false);

  const refresh = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const app = await fetchWithAuth("/notifications?limit=100&offset=0");
      if (!app.ok) throw new Error("Notification feed unavailable");
      const applicationItems = (await app.json()) as Array<Omit<Item, "source">>;
      const merged: Item[] = applicationItems.map((item) => ({
        ...item,
        source: "application" as const,
      }));
      merged.sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
      setItems((current) => {
        const newestKeys = new Set(merged.map((item) => `${item.source}:${item.id}`));
        return [
          ...merged,
          ...current.filter((item) => !newestKeys.has(`${item.source}:${item.id}`)),
        ].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
      });
      setOffsets({
        application: Math.max(100, applicationItems.length),
        collection: 0,
      });
      setHasOlder({
        application: app.headers.get("X-Has-More") === "true",
      });
    } catch (error) {
      console.error(error);
      if (!silent) toast.error("Could not load notifications.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  const loadOlder = async () => {
    if (loadingOlder || !hasOlder.application) return;
    setLoadingOlder(true);
    try {
      const app = await fetchWithAuth(`/notifications?limit=100&offset=${offsets.application}`);
      if (app.ok) {
        const rows = (await app.json()) as Array<Omit<Item, "source">>;
        const older: Item[] = rows.map((item) => ({ ...item, source: "application" as const }));
        setOffsets((current) => ({ ...current, application: current.application + rows.length }));
        setHasOlder({
          application: app.headers.get("X-Has-More") === "true",
        });
        setItems((current) => {
          const existing = new Set(current.map((item) => `${item.source}:${item.id}`));
          return [
            ...current,
            ...older.filter((item) => !existing.has(`${item.source}:${item.id}`)),
          ].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
        });
      }
    } catch (error) {
      console.error(error);
      toast.error("Could not load older notifications.");
    } finally {
      setLoadingOlder(false);
    }
  };

  useEffect(() => {
    queueMicrotask(() => void refresh());
    const timer = window.setInterval(() => void refresh(true), 30_000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const updateOne = async (item: Item, action: "read" | "dismiss") => {
    const base = "/notifications";
    setBusy(`${item.source}:${item.id}`);
    try {
      const response = await fetchWithAuth(
        action === "read" ? `${base}/${item.id}/read` : `${base}/${item.id}`,
        { method: action === "read" ? "POST" : "DELETE" },
      );
      if (!response.ok) throw new Error(`Notification update failed (${response.status})`);
      if (action === "dismiss")
        setItems((current) =>
          current.filter((entry) => !(entry.id === item.id && entry.source === item.source)),
        );
      else
        setItems((current) =>
          current.map((entry) =>
            entry.id === item.id && entry.source === item.source
              ? { ...entry, read_at: new Date().toISOString() }
              : entry,
          ),
        );
    } catch (error) {
      console.error(error);
      toast.error("Could not update this notification.");
    } finally {
      setBusy(null);
    }
  };

  const openItem = async (item: Item) => {
    if (!item.read_at) await updateOne(item, "read");
    router.push(item.href || "/dashboard/deepspace");
  };

  return (
    <div className="dashboard-theme-scope w-full space-y-6">
      <DashboardSectionHeader
        title="Notification Center"
        subtitle="Workspace activity, support, Query, provider and storage alerts"
        icon={BellRing}
      />
      <section className="theme-panel max-w-5xl rounded-2xl p-5">
        <div className="mb-4 flex items-center justify-between gap-3">
          <p className="text-muted-foreground text-xs">
            {items.filter((item) => !item.read_at).length} unread · showing the latest page from
            each feed
          </p>
          <button
            onClick={() => void refresh()}
            disabled={loading}
            className="border-border text-foreground inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-xs disabled:opacity-50"
          >
            {loading ? <AverQelLoader size={14} aria-hidden="true" /> : <RefreshCw size={14} />}
            {loading ? "Refreshing" : "Refresh"}
          </button>
        </div>
        {loading ? (
          <div
            className="text-muted-foreground flex items-center justify-center gap-2 py-16 text-center text-sm"
            role="status"
          >
            <AverQelLoader size={18} className="text-primary" aria-hidden="true" />
            Loading notifications…
          </div>
        ) : items.length === 0 ? (
          <div className="border-border text-muted-foreground rounded-xl border border-dashed py-16 text-center text-sm">
            You’re all caught up.
          </div>
        ) : (
          <div className="space-y-2">
            {items.map((item) => (
              <article
                key={`${item.source}:${item.id}`}
                className={`flex flex-wrap items-start gap-3 rounded-xl border p-4 ${item.read_at ? "border-border bg-background/40" : "border-primary/30 bg-primary/5"}`}
              >
                <button onClick={() => void openItem(item)} className="min-w-0 flex-1 text-left">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong className="text-foreground text-sm">{item.title}</strong>
                    {item.event_domain && (
                      <span className="border-border text-muted-foreground rounded-full border px-2 py-0.5 text-[10px] capitalize">
                        {item.event_domain}
                      </span>
                    )}
                    <time className="text-muted-foreground text-[10px]">
                      {new Date(item.created_at).toLocaleString()}
                    </time>
                  </div>
                  <p className="text-muted-foreground mt-1 text-xs leading-relaxed">
                    {item.message}
                  </p>
                </button>
                <div className="flex gap-1">
                  {!item.read_at && (
                    <button
                      title="Mark read"
                      disabled={busy !== null}
                      onClick={() => void updateOne(item, "read")}
                      className="text-muted-foreground hover:bg-background hover:text-foreground rounded-lg p-2"
                    >
                      <CheckCheck size={15} />
                    </button>
                  )}
                  <button
                    title="Dismiss"
                    disabled={busy !== null}
                    onClick={() => void updateOne(item, "dismiss")}
                    className="text-muted-foreground hover:bg-background hover:text-destructive rounded-lg p-2"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </article>
            ))}
            {hasOlder.application && (
              <button
                onClick={() => void loadOlder()}
                disabled={loadingOlder}
                className="border-border text-foreground w-full rounded-lg border px-4 py-3 text-xs font-semibold disabled:opacity-50"
              >
                {loadingOlder ? (
                  <>
                    <AverQelLoader size={14} aria-hidden="true" /> Loading older notifications…
                  </>
                ) : (
                  "Load older notifications"
                )}
              </button>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
