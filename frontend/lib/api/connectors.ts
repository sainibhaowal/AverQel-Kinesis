import { fetchWithAuth } from "@/lib/api";

export interface BuiltInIntegration {
  id: string;
  name: string;
  slug: string;
  description?: string | null;
  is_active: boolean;
  ui_metadata: {
    category?: string;
    icon_key?: string;
    zero_broker?: boolean;
    [key: string]: unknown;
  };
}

export interface ConnectorRecord {
  id: string;
  integration_id: string;
  collection_id?: string | null;
  name: string;
  status: string;
  config: Record<string, unknown>;
  sync_frequency: string;
  last_sync_at?: string | null;
  next_sync_at?: string | null;
  last_error?: string | null;
  error_count: number;
  created_at: string;
  updated_at: string;
}

export interface CreateConnectorInput {
  integration_id: string;
  name: string;
  config: Record<string, unknown>;
  credentials?: Record<string, string>;
  sync_frequency: string;
}

export async function listIntegrations(): Promise<BuiltInIntegration[]> {
  const res = await fetchWithAuth("/integrations");
  if (!res.ok) throw new Error("Failed to load built-in sources");
  return (await res.json()) as BuiltInIntegration[];
}

export async function listConnectors(): Promise<ConnectorRecord[]> {
  const res = await fetchWithAuth("/integrations/connectors");
  if (!res.ok) throw new Error("Failed to load connected sources");
  return (await res.json()) as ConnectorRecord[];
}

export async function createConnector(input: CreateConnectorInput): Promise<ConnectorRecord> {
  const res = await fetchWithAuth("/integrations/connectors", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(detail || "Failed to create source connector");
  }
  return (await res.json()) as ConnectorRecord;
}

export async function syncConnector(connectorId: string): Promise<Record<string, unknown>> {
  const res = await fetchWithAuth(`/integrations/connectors/${connectorId}/sync`, {
    method: "POST",
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(detail || "Sync failed");
  }
  return (await res.json()) as Record<string, unknown>;
}

export async function checkConnectorHealth(connectorId: string): Promise<Record<string, unknown>> {
  const res = await fetchWithAuth(`/integrations/connectors/${connectorId}/health`);
  if (!res.ok) throw new Error("Health check failed");
  return (await res.json()) as Record<string, unknown>;
}

export async function deleteConnector(connectorId: string): Promise<void> {
  const res = await fetchWithAuth(`/integrations/connectors/${connectorId}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error("Failed to remove source");
}
