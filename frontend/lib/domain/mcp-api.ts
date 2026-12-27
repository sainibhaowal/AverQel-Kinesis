import { fetchWithAuth } from "@/lib/api";

export type MCPRiskLabel = "read" | "write" | "delete" | "external_message";
export type MCPToolMode = "always_allow" | "needs_approval" | "blocked";
export type MCPTransport = "streamable_http" | "sse" | "stdio" | "ssh" | string;

export type MCPHealth = {
  status: string;
  last_checked_at?: string | null;
  detail?: string | null;
};

export type MCPMarketplaceTool = {
  name: string;
  description?: string | null;
  category?: string | null;
  risk_labels: string[];
};

export type MCPMarketplaceEntry = {
  id: string;
  name: string;
  version?: string | null;
  server_name?: string;
  publisher?: string | null;
  description?: string | null;
  transport?: MCPTransport | null;
  remote_url?: string | null;
  categories: string[];
  official: boolean;
  verified: boolean;
  source: string;
  action: "connect" | "install";
  tool_count: number;
  last_catalog_sync_at?: string | null;
  last_seen_at?: string | null;
  docs_url?: string | null;
  logo_url?: string | null;
  capabilities: string[];
  tool_preview: MCPMarketplaceTool[];
  tools?: MCPMarketplaceTool[];
  catalog_status: string;
  auth_type: string;
  trust_status: string;
  verification_source?: string | null;
  popularity_rank?: number | null;
  provider_slug?: string | null;
  publisher_type?: "official" | "community" | null;
  author_name?: string | null;
  author_website_url?: string | null;
  support_url?: string | null;
  privacy_policy_url?: string | null;
  badges: Record<string, boolean>;
  availability?: string | null;
  trusted_logo_key?: string | null;
  supported_products: string[];
  tool_categories: string[];
  risk_policy: Record<string, unknown>;
  health: MCPHealth;
  reviewed_at?: string | null;
  review_due_at?: string | null;
  requested_scopes: string[];
  scope_mode?: string | null;
  scope_note?: string | null;
  connectable: boolean;
  connectability_reason?: string | null;
  stdio_launch?: { command: string; args: string[] } | null;
  composio_toolkit?: string | null;
};

export type MCPMarketplacePage = {
  items: MCPMarketplaceEntry[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
};

export type MCPMarketplaceFacets = {
  categories: string[];
  transports: string[];
  auth_types: string[];
  trust_statuses: string[];
};

export type MCPSafeAccountIdentity = {
  email?: string;
  display_name?: string;
  provider_subject?: string;
  account_id?: string;
  identity_source?: string;
};

export type MCPSafeConfig = {
  server_url?: string;
  oauth_mode?: string;
  auth_type?: string;
  transport?: string;
  provider_slug?: string;
  vendor_slug?: string;
  source?: string;
  categories?: string[];
  mcp_catalog_tool_count?: number;
  mcp_catalog_last_sync_at?: string | null;
  catalog_revision?: number;
  command?: string;
  args?: string[];
};

export type MCPConnectionPolicy = {
  id: string;
  tenant_id: string;
  user_id: string;
  server_id: string;
  allowed_tools: string[];
  denied_tools: string[];
  read_only: boolean;
  risk_ceiling: MCPRiskLabel;
  approval_rules: Record<string, MCPToolMode>;
  tool_modes: Record<string, MCPToolMode>;
  default_tool_mode: MCPToolMode;
  default_enabled: boolean;
  deepspace_overrides: Record<string, boolean>;
  conversation_overrides: Record<string, boolean>;
  created_at: string;
  updated_at: string;
};

export type MCPConnection = {
  id: string;
  name: string;
  transport: MCPTransport;
  config?: MCPSafeConfig;
  enabled: boolean;
  registry_entry_id?: string | null;
  provider_slug?: string | null;
  account_identity: MCPSafeAccountIdentity;
  granted_scopes?: string[];
  connection_policy_id?: string | null;
  catalog_revision: number;
  status: string;
  last_error?: string | null;
  reconnect_attempts: number;
  policy?: MCPConnectionPolicy | null;
};

export type MCPTool = {
  name: string;
  description?: string | null;
  category?: string | null;
  risk_labels: string[];
  mode: MCPToolMode;
};

export type MCPToolCatalog = {
  server_id: string;
  catalog_revision: number;
  tools: MCPTool[];
};

export type MCPScope = "deepspace" | "conversation";

export type MCPScopedConnectionList = {
  scope: MCPScope;
  scope_id: string;
  connections: Array<{ server: MCPConnection; enabled: boolean }>;
};

export type MCPInspector = {
  server: MCPConnection;
  diagnostics: {
    credential_configured: boolean;
    oauth_configured: boolean;
    reconnect_attempts: number;
    last_error?: string | null;
    last_catalog_sync_at?: string | null;
    active_tools: Array<{
      name: string;
      description?: string | null;
      input_schema?: unknown;
    }>;
  };
  events: Array<{
    event_type: string;
    sequence: number;
    created_at: string;
    tool?: string | null;
    error_code?: string | null;
    content_item_count?: number | null;
    is_error?: boolean | null;
  }>;
};

export type MarketplaceQuery = {
  q: string;
  category: string;
  transport: string;
  official?: boolean | null;
  verified?: boolean | null;
  authType?: string;
  trustStatus?: string;
  sort?: "default" | "popular" | "trending" | "new" | "alphabetical";
  page: number;
};

export function buildMarketplaceQuery(params: MarketplaceQuery): string {
  const query = new URLSearchParams();
  if (params.q.trim()) query.set("q", params.q.trim());
  if (params.category) query.set("category", params.category);
  if (params.transport) query.set("transport", params.transport);
  if (params.official !== undefined && params.official !== null)
    query.set("official", String(params.official));
  if (params.verified !== undefined && params.verified !== null)
    query.set("verified", String(params.verified));
  if (params.authType) query.set("auth_type", params.authType);
  if (params.trustStatus) query.set("trust_status", params.trustStatus);
  if (params.sort && params.sort !== "default") query.set("sort", params.sort);
  query.set("page", String(params.page));
  return `/mcp/marketplace?${query.toString()}`;
}

export function safeExternalUrl(value?: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    if ((url.protocol !== "https:" && url.protocol !== "http:") || url.username || url.password)
      return null;
    return url.toString();
  } catch {
    return null;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetchWithAuth(path, {
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers || {}),
    },
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as {
      detail?: unknown;
      error?: { message?: string; code?: string };
    } | null;
    const message =
      typeof payload?.detail === "string"
        ? payload.detail
        : typeof payload?.error?.message === "string"
          ? payload.error.message
          : "MCP request failed";
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function getMarketplace(query: MarketplaceQuery): Promise<MCPMarketplacePage> {
  return request<MCPMarketplacePage>(buildMarketplaceQuery(query));
}

export function getMarketplaceFacets(): Promise<MCPMarketplaceFacets> {
  return request<MCPMarketplaceFacets>("/mcp/marketplace/facets");
}

export function getMarketplaceEntry(entryId: string): Promise<MCPMarketplaceEntry> {
  return request<MCPMarketplaceEntry>(`/mcp/marketplace/${encodeURIComponent(entryId)}`);
}

export function connectMarketplaceEntry(
  entryId: string,
  options: { confirmLocalLaunch?: boolean } = {},
): Promise<{
  server: MCPConnection;
  authorization_url?: string | null;
  setup_required?: boolean;
  message?: string | null;
}> {
  return request(`/mcp/marketplace/${encodeURIComponent(entryId)}/connect`, {
    method: "POST",
    ...(options.confirmLocalLaunch ? { body: JSON.stringify({ confirm_local_launch: true }) } : {}),
  });
}

export function mcpStdioLaunchConfirmation(entry: MCPMarketplaceEntry): string | null {
  if (entry.transport !== "stdio") return null;
  const launch = entry.stdio_launch;
  if (!launch?.command || !Array.isArray(launch.args)) return null;
  return localMCPLaunchConfirmation(entry.name, launch.command, launch.args);
}

export function localMCPLaunchConfirmation(
  name: string,
  command: string,
  args: string[],
): string | null {
  if (!command.trim() || args.some((argument) => typeof argument !== "string")) return null;
  return [
    `Start the local MCP server “${name}”?`,
    "",
    "Exact command arguments:",
    JSON.stringify([command, ...args], null, 2),
    "",
    "It runs on the host where the MCP worker executes, under that worker’s operating-system account. In the desktop app, this is the local desktop account. It can use the files and network that account can access; DeepSpace’s shell sandbox does not contain this MCP process. Continue only if you trust this approved provider.",
  ].join("\n");
}

export function listMCPServers(): Promise<MCPConnection[]> {
  return request<MCPConnection[]>("/mcp/servers");
}

export function getMCPServer(serverId: string): Promise<MCPConnection> {
  return request<MCPConnection>(`/mcp/servers/${encodeURIComponent(serverId)}`);
}

export function deleteMCPServer(serverId: string): Promise<void> {
  return request<void>(`/mcp/servers/${encodeURIComponent(serverId)}`, { method: "DELETE" });
}

export function toggleMCPServer(serverId: string): Promise<MCPConnection> {
  return request<MCPConnection>(`/mcp/servers/${encodeURIComponent(serverId)}/toggle`, {
    method: "POST",
  });
}

export function updateMCPServer(
  serverId: string,
  payload: { enabled?: boolean },
): Promise<MCPConnection> {
  return request<MCPConnection>(`/mcp/servers/${encodeURIComponent(serverId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function getMCPPolicy(serverId: string): Promise<MCPConnectionPolicy> {
  return request<MCPConnectionPolicy>(`/mcp/servers/${encodeURIComponent(serverId)}/policy`);
}

export function updateMCPPolicy(
  serverId: string,
  policy: Omit<
    MCPConnectionPolicy,
    "id" | "tenant_id" | "user_id" | "server_id" | "created_at" | "updated_at"
  >,
): Promise<MCPConnectionPolicy> {
  return request<MCPConnectionPolicy>(`/mcp/servers/${encodeURIComponent(serverId)}/policy`, {
    method: "PUT",
    body: JSON.stringify(policy),
  });
}

export function getMCPTools(serverId: string): Promise<MCPToolCatalog> {
  return request<MCPToolCatalog>(`/mcp/servers/${encodeURIComponent(serverId)}/tools`);
}

export function updateMCPToolPolicy(
  serverId: string,
  toolName: string,
  mode: MCPToolMode,
): Promise<MCPTool> {
  return request<MCPTool>(
    `/mcp/servers/${encodeURIComponent(serverId)}/tools/${encodeURIComponent(toolName)}/policy`,
    {
      method: "PUT",
      body: JSON.stringify({ mode }),
    },
  );
}

export function getMCPScopedConnections(
  scope: MCPScope,
  scopeId: string,
): Promise<MCPScopedConnectionList> {
  return request<MCPScopedConnectionList>(
    `/mcp/${scope === "deepspace" ? "deepspaces" : "conversations"}/${encodeURIComponent(scopeId)}/connections`,
  );
}

export function updateMCPScopedConnection(
  scope: MCPScope,
  scopeId: string,
  serverId: string,
  enabled: boolean,
): Promise<unknown> {
  return request(
    `/mcp/${scope === "deepspace" ? "deepspaces" : "conversations"}/${encodeURIComponent(scopeId)}/connections/${encodeURIComponent(serverId)}`,
    {
      method: "PUT",
      body: JSON.stringify({ enabled }),
    },
  );
}

export function refreshMCPServer(serverId: string): Promise<{ status: string; server_id: string }> {
  return request(`/mcp/servers/${encodeURIComponent(serverId)}/refresh`, { method: "POST" });
}

export function startMCPServerOAuth(serverId: string): Promise<{ authorization_url: string }> {
  return request(`/mcp/servers/${encodeURIComponent(serverId)}/oauth/start`, { method: "POST" });
}

export function disconnectMCPServerOAuth(serverId: string): Promise<void> {
  return request<void>(`/mcp/servers/${encodeURIComponent(serverId)}/oauth`, { method: "DELETE" });
}

export function getMCPInspector(serverId: string): Promise<MCPInspector> {
  return request<MCPInspector>(`/mcp/servers/${encodeURIComponent(serverId)}/inspector`);
}

export function saveMCPDirectToken(
  serverId: string,
  token: string,
  tokenType: string = "Bearer",
  accountEmail?: string,
  accountName?: string,
): Promise<MCPConnection> {
  return request<MCPConnection>(`/mcp/servers/${encodeURIComponent(serverId)}/token`, {
    method: "POST",
    body: JSON.stringify({
      token,
      token_type: tokenType,
      account_email: accountEmail,
      account_name: accountName,
    }),
  });
}

export function startComposioConnect(
  serverId: string,
  apiKey?: string,
): Promise<{ authorization_url: string | null; server?: MCPConnection }> {
  return request<{ authorization_url: string | null; server?: MCPConnection }>(
    `/mcp/servers/${encodeURIComponent(serverId)}/composio/connect`,
    {
      method: "POST",
      body: JSON.stringify({ api_key: apiKey }),
    },
  );
}

export type MCPCustomServerCreateRequest = {
  name: string;
  server_url: string;
  transport?: "streamable_http" | "sse" | "stdio";
  auth_token?: string;
  auth_header?: string;
  headers?: Record<string, string>;
  command?: string;
  args?: string[];
  confirm_local_launch?: boolean;
  description?: string;
  categories?: string[];
};

export function createCustomMCPServer(
  payload: MCPCustomServerCreateRequest,
): Promise<MCPConnection> {
  return request<MCPConnection>("/mcp/servers/custom", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export type ComposioSettingsResponse = {
  configured: boolean;
  masked_key: string | null;
  status?: string;
};

export type MCPComposioToolkit = {
  slug: string;
  name: string;
  description?: string | null;
  logo_url?: string | null;
  categories: string[];
  tool_count: number;
  trigger_count: number;
  requires_authorization: boolean;
};

export type MCPComposioToolkitPage = {
  items: MCPComposioToolkit[];
  next_cursor?: string | null;
};

export type MCPComposioAuthComplete = {
  status: "connecting" | "failed";
  server_id: string;
};

export function listComposioToolkits(limit = 24, cursor?: string): Promise<MCPComposioToolkitPage> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return request<MCPComposioToolkitPage>(`/mcp/composio/toolkits?${params.toString()}`);
}

export function connectComposioToolkit(toolkitSlug: string): Promise<{
  server: MCPConnection;
  authorization_url?: string | null;
}> {
  return request(`/mcp/composio/toolkits/${encodeURIComponent(toolkitSlug)}/connect`, {
    method: "POST",
  });
}

export function completeComposioOAuth(input: {
  toolkitSlug: string;
  connectedAccountId: string;
  status: "success" | "failed";
}): Promise<MCPComposioAuthComplete> {
  return request<MCPComposioAuthComplete>("/mcp/composio/oauth/complete", {
    method: "POST",
    body: JSON.stringify({
      toolkit_slug: input.toolkitSlug,
      connected_account_id: input.connectedAccountId,
      status: input.status,
    }),
  });
}

export function getComposioSettings(): Promise<ComposioSettingsResponse> {
  return request<ComposioSettingsResponse>("/mcp/composio/settings");
}

export function saveComposioSettings(apiKey: string): Promise<ComposioSettingsResponse> {
  return request<ComposioSettingsResponse>("/mcp/composio/settings", {
    method: "POST",
    body: JSON.stringify({ api_key: apiKey }),
  });
}

export function deleteComposioSettings(): Promise<ComposioSettingsResponse> {
  return request<ComposioSettingsResponse>("/mcp/composio/settings", {
    method: "DELETE",
  });
}

export interface MCPLiveEventItem {
  id: string;
  server: string;
  event: string;
  description: string | null;
  args: Record<string, unknown> | null;
  data: unknown;
  created_at: string;
}

export function listLiveMCPEvents(
  server?: string,
  limit = 50,
): Promise<{ events: MCPLiveEventItem[]; count: number }> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (server) params.set("server", server);
  return request<{ events: MCPLiveEventItem[]; count: number }>(`/mcp/events?${params.toString()}`);
}

export function clearLiveMCPEvents(server?: string): Promise<{ cleared: number }> {
  const params = new URLSearchParams();
  if (server) params.set("server", server);
  const qs = params.toString();
  return request<{ cleared: number }>(`/mcp/events${qs ? `?${qs}` : ""}`, {
    method: "DELETE",
  });
}
