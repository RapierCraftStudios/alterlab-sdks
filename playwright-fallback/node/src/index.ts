import { isBlocked, unblockFetch, UnblockOptions } from "unblock-fetch";

export const VERSION = "0.1.0";

/** The part of Playwright's `Response` that is used; no `playwright` import is needed. */
export interface GotoResponse {
  status(): number;
  url(): string;
  text(): Promise<string>;
}

export interface FallbackResult {
  /** `browser`: page.goto was served. `alterlab`: the page was re-fetched through AlterLab. */
  via: "browser" | "alterlab";
  status: number;
  url: string;
  text: string;
  response: GotoResponse | null;
}

export type FallbackOptions = Omit<UnblockOptions, "headers">;

/**
 * `await withFallback(page.goto(url))`: if the navigation landed on a challenge or block page
 * (status plus generic challenge signals, never a domain list) fetch it via AlterLab, which
 * starts at its lowest tier. Pages that loaded normally are returned unchanged.
 */
export async function withFallback(
  navigation: Promise<GotoResponse | null>,
  opts: FallbackOptions = {},
): Promise<FallbackResult> {
  const response = await navigation;
  if (!response) return { via: "browser", status: 0, url: "", text: "", response: null };
  const status = response.status();
  const url = response.url();
  const text = await response.text();
  const browser: FallbackResult = { via: "browser", status, url, text, response };
  if (!isBlocked(status, text)) return browser;

  // Replay the body already downloaded so unblock-fetch does not request the origin again.
  const real = opts.fetch ?? fetch;
  let replayed = false;
  const replayFetch = (async (input: any, init?: any) => {
    if (!replayed) {
      replayed = true;
      return new Response(text, { status });
    }
    return real(input, init);
  }) as typeof fetch;
  const result = await unblockFetch(url, { ...opts, fetch: replayFetch });
  if (result.via !== "alterlab") return browser;
  return { via: "alterlab", status: result.status, url, text: result.text, response };
}

export { isBlocked };
