/**
 * API key resolution for the client (#41208).
 *
 * Order: explicit key, `ALTERLAB_API_KEY`, then `api_key` in
 * `$XDG_CONFIG_HOME/alterlab/credentials.json` (default `~/.config`), the file
 * written by `alterlab login`. The OS keychain is Python/CLI only.
 */
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

export function credentialsPath(): string {
  const root = process.env.XDG_CONFIG_HOME || join(homedir(), ".config");
  return join(root, "alterlab", "credentials.json");
}

function readCredentialsFile(): string | undefined {
  try {
    const parsed = JSON.parse(readFileSync(credentialsPath(), "utf8"));
    const key =
      parsed && typeof parsed === "object" ? parsed.api_key : undefined;
    return typeof key === "string" && key.trim() ? key.trim() : undefined;
  } catch {
    return undefined;
  }
}

export function resolveApiKey(explicit?: string): string | undefined {
  if (explicit && explicit.trim()) return explicit;
  const env = (process.env.ALTERLAB_API_KEY ?? "").trim();
  if (env) return env;
  return readCredentialsFile();
}
