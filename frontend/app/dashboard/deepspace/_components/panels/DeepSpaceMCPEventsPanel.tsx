"use client";

import { useCallback, useEffect, useState } from "react";
import { Radio, RefreshCw, Trash2 } from "lucide-react";
import { clearLiveMCPEvents, listLiveMCPEvents, type MCPLiveEventItem } from "@/lib/domain/mcp-api";

/**
 * Displays live notification events pushed by connected MCP servers
 * during active DeepSpace sessions.
 */
export default function DeepSpaceMCPEventsPanel() {
  const [events, setEvents] = useState<MCPLiveEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [clearing, setClearing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadEvents = useCallback(async () => {
    setLoading(true);
    try {
      const response = await listLiveMCPEvents(undefined, 50);
      setEvents(Array.isArray(response.events) ? response.events : []);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load MCP events.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const run = () => {
      listLiveMCPEvents(undefined, 50)
        .then((response) => {
          if (!active) return;
          setEvents(Array.isArray(response.events) ? response.events : []);
          setError(null);
        })
        .catch((err: unknown) => {
          if (!active) return;
          setError(err instanceof Error ? err.message : "Failed to load MCP events.");
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    };
    run();
    const timer = window.setInterval(run, 8000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const handleClear = async () => {
    setClearing(true);
    try {
      await clearLiveMCPEvents();
      setEvents([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear MCP events.");
    } finally {
      setClearing(false);
    }
  };

  return (
    <div className="flex h-full flex-col overflow-hidden p-3 text-xs">
      <div className="border-border-subtle mb-3 flex items-center justify-between border-b pb-2">
        <div className="flex items-center gap-2">
          <Radio size={14} className="text-accent" />
          <span className="text-text-primary font-medium">Live MCP Events</span>
          <span className="bg-surface-2 text-text-muted rounded-full px-1.5 py-0.5 text-[10px]">
            {events.length}
          </span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => void loadEvents()}
            disabled={loading}
            title="Refresh MCP events"
            className="text-text-muted hover:text-text-primary hover:bg-surface-2 rounded p-1 transition-colors disabled:opacity-50"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
          </button>
          <button
            type="button"
            onClick={() => void handleClear()}
            disabled={clearing || events.length === 0}
            title="Clear MCP events"
            className="text-text-muted hover:text-text-primary hover:bg-surface-2 rounded p-1 transition-colors disabled:opacity-40"
          >
            <Trash2 size={13} />
          </button>
        </div>
      </div>

      {error ? (
        <div className="border-danger/30 bg-danger/10 text-danger mb-2 rounded-md border px-2.5 py-2 text-[11px]">
          {error}
        </div>
      ) : null}

      <div className="flex-1 space-y-2 overflow-y-auto pr-1">
        {events.length === 0 && !loading ? (
          <div className="border-border-subtle bg-surface-1 text-text-muted rounded-lg border border-dashed p-4 text-center">
            No live MCP notifications recorded yet. Connected MCP servers push resource updates and
            tool-list changes here automatically.
          </div>
        ) : null}

        {events.map((item) => (
          <div key={item.id} className="border-border-subtle bg-surface-1 rounded-lg border p-2.5">
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="text-text-primary truncate font-mono text-[11px] font-medium">
                {item.event}
              </span>
              <span className="text-text-muted shrink-0 text-[10px]">
                {new Date(item.created_at).toLocaleTimeString()}
              </span>
            </div>
            <div className="text-text-secondary mb-1 truncate text-[11px]">
              Server: <span className="font-mono">{item.server}</span>
            </div>
            {item.description ? (
              <p className="text-text-muted mb-1 text-[11px]">{item.description}</p>
            ) : null}
            {item.data !== null && item.data !== undefined ? (
              <pre className="bg-surface-2 text-text-secondary max-h-28 overflow-auto rounded p-1.5 font-mono text-[10px]">
                {JSON.stringify(item.data, null, 2)}
              </pre>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}
