import type { DeepSpaceWorkspaceFile } from "../streaming/deepspace-stream";

export function normalizeWorkspaceFiles(raw: unknown): DeepSpaceWorkspaceFile[] | undefined {
  if (!Array.isArray(raw)) return undefined;
  const items: DeepSpaceWorkspaceFile[] = [];
  const seen = new Set<string>();
  for (const entry of raw) {
    if (!entry || typeof entry !== "object") continue;
    const item = entry as Record<string, unknown>;
    const path = String(item.path ?? "").trim();
    if (!path || seen.has(path)) continue;
    seen.add(path);
    const name = String(item.name ?? path.split(/[\\/]/).filter(Boolean).at(-1) ?? path).trim();
    const dotIndex = name.lastIndexOf(".");
    const fallbackExtension = dotIndex > 0 ? name.slice(dotIndex + 1).toLowerCase() : "";
    items.push({
      path,
      name: name || path,
      extension: String(item.extension ?? fallbackExtension).toLowerCase(),
      mime_type: String(item.mime_type ?? "application/octet-stream"),
      size_bytes:
        typeof item.size_bytes === "number" && Number.isFinite(item.size_bytes)
          ? item.size_bytes
          : 0,
      ...(typeof item.change_type === "string" ? { change_type: item.change_type } : {}),
    });
  }
  return items.length ? items : undefined;
}

export function mergeWorkspaceFiles(
  existing: DeepSpaceWorkspaceFile[] | undefined,
  incoming: DeepSpaceWorkspaceFile[] | undefined,
): DeepSpaceWorkspaceFile[] | undefined {
  if (!incoming?.length) return existing;
  const byPath = new Map<string, DeepSpaceWorkspaceFile>();
  for (const item of existing ?? []) byPath.set(item.path, item);
  for (const item of incoming) byPath.set(item.path, item);
  const merged = [...byPath.values()];
  return merged.length ? merged : undefined;
}
