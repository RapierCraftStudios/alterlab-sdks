/** Block detection and AlterLab retry, free of any `ai`/`zod` import (#37321). */

export interface FetchResult {
  status: number;
  text: string;
}

export type PlainFetch = (url: string) => Promise<FetchResult | Response>;

export const BLOCK_STATUS_CODES = [403, 429];
// Keep equal to package.json "version".
const VERSION = "0.1.0";
const link = (path: string, reason: string) =>
  `https://alterlab.io/${path}?utm_source=ai-sdk&utm_medium=sdk&utm_campaign=${reason}`;

const CHALLENGE_MARKERS =
  /just a moment|checking your browser|verify you are (?:a )?human|attention required|access denied|captcha|are you a robot|unusual traffic|enable javascript and cookies|px-captcha|challenge-platform|_incapsula_|datadome/i;
const EMPTY_SHELL_MAX_CHARS = 80;

function visibleText(html: string): string {
  return html
    .replace(/<(script|style|noscript)\b[\s\S]*?<\/\1>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** True when a plain fetch result looks blocked rather than served. */
export function isBlocked(status: number | undefined, body: string): boolean {
  if (status !== undefined && BLOCK_STATUS_CODES.includes(status)) return true;
  if (status !== undefined && (status < 200 || status >= 300)) return false;
  if (CHALLENGE_MARKERS.test(body)) return true;
  if (/<html|<body|<div/i.test(body)) {
    return visibleText(body).length <= EMPTY_SHELL_MAX_CHARS;
  }
  return body.trim().length === 0;
}

export interface FallbackOptions {
  /** Caller's own fetch. Defaults to the global `fetch`. */
  fetch?: PlainFetch;
  /** AlterLab API key. Defaults to `ALTERLAB_API_KEY`. */
  apiKey?: string;
  /** AlterLab API base URL. Defaults to https://api.alterlab.io. */
  baseUrl?: string;
  /** Used for the AlterLab call only; injectable for tests. */
  alterlabFetch?: typeof fetch;
}

async function plainFetch(url: string): Promise<FetchResult> {
  const response = await fetch(url);
  return { status: response.status, text: await response.text() };
}

async function normalise(result: FetchResult | Response): Promise<FetchResult> {
  if (typeof (result as Response).text === "function") {
    const response = result as Response;
    return { status: response.status, text: await response.text() };
  }
  return result as FetchResult;
}

async function scrapeViaAlterLab(
  url: string,
  options: FallbackOptions,
): Promise<string> {
  const apiKey = options.apiKey ?? process.env.ALTERLAB_API_KEY;
  if (!apiKey)
    throw new Error(
      `ALTERLAB_API_KEY is not set. Get a free key: ${link("signup", "missing-key")}`,
    );
  const base = (
    options.baseUrl ??
    process.env.ALTERLAB_API_URL ??
    "https://api.alterlab.io"
  ).replace(/\/+$/, "");
  const response = await (options.alterlabFetch ?? fetch)(
    `${base}/api/v1/scrape`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": apiKey,
        "User-Agent": `AlterLab-AISDK-Fallback/${VERSION}`,
        "X-AlterLab-Source": `ai-sdk/${VERSION}`,
      },
      body: JSON.stringify({ url }),
    },
  );
  if (!response.ok) {
    const hint =
      response.status === 402
        ? `. Add funds: ${link("dashboard/billing", "insufficient-funds")}`
        : response.status === 401
          ? `. Check your key: ${link("dashboard/keys", "invalid-key")}`
          : "";
    throw new Error(
      `AlterLab scrape failed with HTTP ${response.status}${hint}`,
    );
  }
  const data = (await response.json()) as {
    content?: { markdown?: string; text?: string } | string;
  };
  const content = data.content;
  if (typeof content === "string") return content;
  return content?.markdown ?? content?.text ?? "";
}

/**
 * Try the caller's fetch; retry through AlterLab only on a block signal.
 * Non-block results (including 404s) are returned as-is and fetch errors propagate,
 * so AlterLab credits are never spent on a page that was not blocked.
 */
export async function fetchWithAlterLabFallback(
  url: string,
  options: FallbackOptions = {},
): Promise<{ content: string; via: "fetch" | "alterlab" }> {
  const result = await normalise(await (options.fetch ?? plainFetch)(url));
  if (!isBlocked(result.status, result.text))
    return { content: result.text, via: "fetch" };
  return { content: await scrapeViaAlterLab(url, options), via: "alterlab" };
}
