import fs from "node:fs";
import path from "node:path";

/**
 * Reads `app/globals.css` and expands local `./styles/...` `@import` partials
 * so static CSS contract tests stay valid after modularizing `globals.css`.
 */
export function readExpandedGlobalCss(): string {
  const appDir = path.resolve(process.cwd(), "app");
  const entryPath = path.join(appDir, "globals.css");
  const entry = fs.readFileSync(entryPath, "utf8");
  return entry.replace(/@import\s+"(\.\/styles\/[^"]+)";/g, (_match, relPath: string) => {
    const partialPath = path.join(appDir, relPath);
    return fs.readFileSync(partialPath, "utf8");
  });
}
