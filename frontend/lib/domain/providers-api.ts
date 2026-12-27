import { fetchWithAuth } from "@/lib/api";

export type ProviderCatalogEntry = {
  provider_type: string;
  display_name: string;
  auth_modes: string[];
  supports_chat: boolean;
  supports_embeddings: boolean;
  supports_reranking?: boolean;
  supports_web_search?: boolean;
  supports_model_listing: boolean;
  supports_model_install: boolean;
  supports_account_linking: boolean;
  is_local: boolean;
};

export type ProviderSecretSummary = {
  secret_type: string;
  masked_value: string;
  expires_at: string | null;
  metadata: Record<string, unknown>;
};

export type ProviderHealth = {
  status: string;
  latency_ms: number | null;
  http_status: number | null;
  error_code: string | null;
  error_message_redacted: string | null;
  metadata_json: Record<string, unknown>;
  checked_at: string | null;
};

export type ProviderConfig = {
  id: string;
  tenant_id: string;
  workspace_id: string | null;
  owner_user_id?: string | null;
  visibility_scope?: string;
  provider_type: string;
  display_name: string;
  api_base_url: string | null;
  auth_mode: string;
  enabled: boolean;
  is_local: boolean;
  supports_chat: boolean;
  supports_embeddings: boolean;
  supports_reranking?: boolean;
  supports_web_search?: boolean;
  supports_model_listing: boolean;
  supports_model_install: boolean;
  default_chat_model: string | null;
  default_embedding_model: string | null;
  default_reranker_model?: string | null;
  timeout_seconds: number;
  priority: number;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  secrets: ProviderSecretSummary[];
  latest_health: ProviderHealth | null;
};

export type ProviderModel = {
  id: string | null;
  provider_config_id: string | null;
  model_name: string;
  model_kind: string;
  display_name: string | null;
  context_window: number | null;
  capabilities_json: Record<string, unknown>;
  is_available: boolean;
  last_seen_at: string | null;
};

export type ModelReasoningCapabilities = {
  provider_type: string;
  model_name: string;
  base_url: string | null;
  supports_reasoning: boolean;
  reasoning_capabilities_known: boolean;
  reasoning_visibility: string;
  supports_thinking_summary_stream: boolean;
  supported_reasoning_efforts: string[];
  supports_thinking_toggle: boolean;
  request_controls_on: string[];
  request_controls_off: string[];
  reasoning_effort_values: Record<string, string>;
  response_formats: string[];
  source: string;
  cached: boolean;
  fetched_at: number | null;
};

export type ProviderAssignment = {
  id: string;
  tenant_id: string;
  workspace_id: string | null;
  owner_user_id?: string | null;
  visibility_scope?: string;
  feature_scope: string;
  provider_config_id: string;
  model_name: string | null;
  enabled: boolean;
  priority: number;
  created_at: string;
  updated_at: string;
};

export type PreviewProviderModelsInput = {
  workspace_id?: string | null;
  provider_type: string;
  api_base_url?: string | null;
  auth_mode: string;
  supports_chat?: boolean;
  supports_embeddings?: boolean;
  supports_reranking?: boolean;
  supports_web_search?: boolean;
  supports_model_listing?: boolean;
  metadata_json?: Record<string, unknown>;
  api_key?: string | null;
};

export type ProviderOAuthStatus = {
  available: boolean;
  connected: boolean;
  provider_type: string;
  message: string;
};

export type ProviderTestResult = ProviderHealth & { provider_id: string | null };

export type CreateProviderInput = {
  workspace_id?: string | null;
  provider_type: string;
  display_name: string;
  api_base_url?: string | null;
  auth_mode: string;
  enabled?: boolean;
  is_local?: boolean;
  supports_chat?: boolean;
  supports_embeddings?: boolean;
  supports_reranking?: boolean;
  supports_web_search?: boolean;
  supports_model_listing?: boolean;
  supports_model_install?: boolean;
  default_chat_model?: string | null;
  default_embedding_model?: string | null;
  default_reranker_model?: string | null;
  timeout_seconds?: number;
  priority?: number;
  metadata_json?: Record<string, unknown>;
  api_key?: string | null;
};

export type UpdateProviderInput = Partial<
  Omit<
    CreateProviderInput,
    | "provider_type"
    | "is_local"
    | "supports_chat"
    | "supports_embeddings"
    | "supports_reranking"
    | "supports_web_search"
    | "supports_model_listing"
    | "supports_model_install"
  >
>;

export type CreateAssignmentInput = {
  workspace_id?: string | null;
  feature_scope: string;
  provider_config_id: string;
  model_name?: string | null;
  enabled?: boolean;
  priority?: number;
};

export type UpdateAssignmentInput = {
  provider_config_id?: string;
  model_name?: string | null;
  enabled?: boolean;
  priority?: number;
};

async function parseJson<T>(response: Response): Promise<T> {
  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text) as unknown;
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    if (
      data &&
      typeof data === "object" &&
      "error" in data &&
      data.error &&
      typeof data.error === "object" &&
      "message" in data.error &&
      typeof data.error.message === "string"
    ) {
      throw new Error(data.error.message);
    }
    if (text) {
      throw new Error(text);
    }
    throw new Error(`HTTP ${response.status}`);
  }
  return data as T;
}

async function request<T>(
  endpoint: string,
  options?: RequestInit & { timeoutMs?: number; silentTimeout?: boolean },
): Promise<T> {
  const response = (await fetchWithAuth(endpoint, options)) as Response;
  return parseJson<T>(response);
}

export async function listProviders(workspaceId?: string | null): Promise<ProviderConfig[]> {
  const query = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
  const data = await request<{ items: ProviderConfig[] }>(`/providers${query}`);
  return data.items;
}

export function createProvider(payload: CreateProviderInput): Promise<ProviderConfig> {
  return request<ProviderConfig>("/providers", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getProvider(id: string): Promise<ProviderConfig> {
  return request<ProviderConfig>(`/providers/${id}`);
}

export function updateProvider(id: string, payload: UpdateProviderInput): Promise<ProviderConfig> {
  return request<ProviderConfig>(`/providers/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteProvider(id: string): Promise<{ provider_id: string; status: string }> {
  return request<{ provider_id: string; status: string }>(`/providers/${id}`, { method: "DELETE" });
}

export function testProvider(id: string): Promise<ProviderTestResult> {
  return request<ProviderTestResult>(`/providers/${id}/test`, { method: "POST" });
}

export function getProviderHealth(id: string): Promise<ProviderHealth> {
  return request<ProviderHealth>(`/providers/${id}/health`);
}

export async function refreshProviderModels(id: string): Promise<ProviderModel[]> {
  const data = await request<{ items: ProviderModel[] }>(`/providers/${id}/models/refresh`, {
    method: "POST",
  });
  return data.items;
}

export async function getModelReasoningCapabilities(
  providerId: string,
  modelName: string,
): Promise<ModelReasoningCapabilities> {
  const data = await request<ModelReasoningCapabilities>(
    `/providers/${providerId}/models/reasoning-capabilities`,
    {
      method: "POST",
      body: JSON.stringify({ model_name: modelName }),
    },
  );
  return data;
}

export async function listProviderModels(
  id: string,
  options?: { timeoutMs?: number; silentTimeout?: boolean },
): Promise<ProviderModel[]> {
  const data = await request<{ items: ProviderModel[] }>(`/providers/${id}/models`, options);
  return data.items;
}

export async function previewProviderModels(
  payload: PreviewProviderModelsInput,
): Promise<ProviderModel[]> {
  const data = await request<{ items: ProviderModel[] }>("/providers/models/preview", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return data.items;
}

export function pullProviderModel(
  id: string,
  modelName: string,
): Promise<{ status: string; message: string }> {
  return request<{ status: string; message: string }>(`/providers/${id}/models/pull`, {
    method: "POST",
    body: JSON.stringify({ model_name: modelName }),
  });
}

export async function listAssignments(workspaceId?: string | null): Promise<ProviderAssignment[]> {
  const query = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
  const data = await request<{ items: ProviderAssignment[] }>(`/providers/assignments${query}`);
  return data.items;
}

export function createAssignment(payload: CreateAssignmentInput): Promise<ProviderAssignment> {
  return request<ProviderAssignment>("/providers/assignments", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAssignment(
  id: string,
  payload: UpdateAssignmentInput,
): Promise<ProviderAssignment> {
  return request<ProviderAssignment>(`/providers/assignments/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteAssignment(id: string): Promise<void> {
  return request<void>(`/providers/assignments/${id}`, {
    method: "DELETE",
  });
}

export async function listSupportedProviderTypes(): Promise<ProviderCatalogEntry[]> {
  const data = await request<{ items: ProviderCatalogEntry[] }>(
    "/providers/catalog/supported-types",
  );
  return data.items;
}

export interface LocalOnnxModelStatus {
  ready: boolean;
  downloading: boolean;
  error: string | null;
  model_id: string;
  path: string;
}

export interface LocalOnnxStatusResponse {
  ocr: {
    ready: boolean;
    downloading?: boolean;
    error?: string | null;
    engine: string;
    detail: string;
    path?: string;
  };
  embedding: LocalOnnxModelStatus;
  reranker: LocalOnnxModelStatus;
  embedding_configured?: boolean;
  reranker_configured?: boolean;
  embedding_ready: boolean;
  reranker_ready: boolean;
  query_ready: boolean;
}

export function fetchLocalOnnxStatus(): Promise<LocalOnnxStatusResponse> {
  return request<LocalOnnxStatusResponse>("/providers/local-onnx/status");
}

export function installLocalOnnxModel(
  kind: "ocr" | "embedding" | "reranker",
): Promise<LocalOnnxStatusResponse> {
  return request<LocalOnnxStatusResponse>("/providers/local-onnx/install", {
    method: "POST",
    body: JSON.stringify({ kind }),
  });
}

export function startOpenAIOAuth(accountId?: string | null): Promise<{
  available: boolean;
  authorization_url: string | null;
  flow_id: string | null;
  message: string;
}> {
  return request<{
    available: boolean;
    authorization_url: string | null;
    flow_id: string | null;
    message: string;
  }>("/providers/oauth/openai/start", {
    method: "POST",
    body: JSON.stringify({
      provider_type: "openai",
      ...(accountId ? { account_id: accountId } : {}),
    }),
  });
}

export function fetchOpenAIOAuthFlowStatus(flowId: string): Promise<{
  status: "pending" | "complete" | "failed";
  message: string | null;
  account_id: string | null;
}> {
  return request<{
    status: "pending" | "complete" | "failed";
    message: string | null;
    account_id: string | null;
  }>(`/providers/oauth/openai/flows/${encodeURIComponent(flowId)}`);
}

export function disconnectOpenAIOAuthAccount(
  accountId: string,
): Promise<{ account_id: string; revoked: boolean }> {
  return request<{ account_id: string; revoked: boolean }>(
    `/providers/oauth/openai/accounts/${encodeURIComponent(accountId)}/disconnect`,
    { method: "POST" },
  );
}

export function getOpenAIOAuthStatus(): Promise<ProviderOAuthStatus> {
  return request<ProviderOAuthStatus>("/providers/oauth/openai/status");
}

export function disconnectProvider(
  id: string,
): Promise<{ provider_id: string; revoked_secret_count: number }> {
  return request<{ provider_id: string; revoked_secret_count: number }>(
    `/providers/${id}/disconnect`,
    { method: "POST" },
  );
}

export function refreshProviderToken(
  id: string,
): Promise<{ provider_id: string; revoked_secret_count: number }> {
  return request<{ provider_id: string; revoked_secret_count: number }>(
    `/providers/${id}/refresh-token`,
    { method: "POST" },
  );
}

export function rotateProviderSecret(
  id: string,
  secretValue: string,
  secretType = "api_key",
): Promise<{ provider_id: string; revoked_secret_count: number }> {
  return request<{ provider_id: string; revoked_secret_count: number }>(
    `/providers/${id}/rotate-secret`,
    {
      method: "POST",
      body: JSON.stringify({ secret_type: secretType, secret_value: secretValue }),
    },
  );
}

export function fetchLocalCodexStatus(): Promise<{
  available: boolean;
  chatgptSignInAvailable?: boolean;
  accounts: CodexAccount[];
  models?: CodexModel[];
  cliMessage?: string;
  message?: string;
}> {
  return request<{
    available: boolean;
    chatgptSignInAvailable?: boolean;
    accounts: CodexAccount[];
    models?: CodexModel[];
    cliMessage?: string;
    message?: string;
  }>("/providers/codex-local/status");
}

export function fetchLocalCodexModels(accountId?: string | null): Promise<CodexModel[]> {
  const query = accountId ? `?account_id=${encodeURIComponent(accountId)}` : "";
  return request<CodexModel[]>(`/providers/codex-local/models${query}`);
}

export type OpenSourceEmbeddingModel = {
  model_id: string;
  display_name: string;
  author: string;
  description: string;
  dimensions: number;
  context_window: number;
  size_mb: number;
  speed_tier: "ultra_fast" | "fast" | "accurate";
  category: "lightweight" | "sota" | "multilingual" | "long_context" | "custom";
  huggingface_url: string;
  is_installed: boolean;
  is_active?: boolean;
  local_path?: string | null;
};

export type EmbeddingHubData = {
  storage_directory: string;
  models: OpenSourceEmbeddingModel[];
};

export function fetchEmbeddingHub(): Promise<EmbeddingHubData> {
  return request<EmbeddingHubData>("/providers/embeddings/hub");
}

export function installEmbeddingHubModel(modelId: string): Promise<{
  status: string;
  message: string;
  model: OpenSourceEmbeddingModel;
}> {
  return request<{
    status: string;
    message: string;
    model: OpenSourceEmbeddingModel;
  }>("/providers/embeddings/hub/install", {
    method: "POST",
    body: JSON.stringify({ model_id: modelId }),
  });
}

export function uninstallEmbeddingHubModel(modelId: string): Promise<{
  status: string;
  message: string;
}> {
  return request<{
    status: string;
    message: string;
  }>("/providers/embeddings/hub/uninstall", {
    method: "DELETE",
    body: JSON.stringify({ model_id: modelId }),
  });
}

export type OpenSourceRerankerModel = {
  model_id: string;
  display_name: string;
  author: string;
  description: string;
  architecture: string;
  context_window: number;
  size_mb: number;
  speed_tier: "ultra_fast" | "fast" | "accurate";
  category: "lightweight" | "sota" | "multilingual" | "accurate" | "custom";
  huggingface_url: string;
  is_installed: boolean;
  is_active?: boolean;
  local_path?: string | null;
};

export type RerankerHubData = {
  storage_directory: string;
  models: OpenSourceRerankerModel[];
};

export function fetchRerankerHub(): Promise<RerankerHubData> {
  return request<RerankerHubData>("/providers/rerankers/hub");
}

export function installRerankerHubModel(modelId: string): Promise<{
  status: string;
  message: string;
  model: OpenSourceRerankerModel;
}> {
  return request<{
    status: string;
    message: string;
    model: OpenSourceRerankerModel;
  }>("/providers/rerankers/hub/install", {
    method: "POST",
    body: JSON.stringify({ model_id: modelId }),
  });
}

export function uninstallRerankerHubModel(modelId: string): Promise<{
  status: string;
  message: string;
}> {
  return request<{
    status: string;
    message: string;
  }>("/providers/rerankers/hub/uninstall", {
    method: "DELETE",
    body: JSON.stringify({ model_id: modelId }),
  });
}
