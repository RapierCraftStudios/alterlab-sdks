import { tool } from "ai";
import { z } from "zod";

import { fetchWithAlterLabFallback, FallbackOptions } from "./fallback";

export * from "./fallback";

/** Vercel AI SDK tool: read a URL, retrying through AlterLab only when the fetch is blocked. */
export function alterlabFallbackTool(options: FallbackOptions = {}) {
  return tool({
    description:
      "Read a web page. Tries a normal fetch first and automatically retries through AlterLab when that fetch returns 403/429, a bot-protection challenge page, a CAPTCHA, or an empty JavaScript shell.",
    inputSchema: z.object({
      url: z.string().url().describe("The URL of the web page to read."),
    }),
    execute: async ({ url }) =>
      (await fetchWithAlterLabFallback(url, options)).content,
  });
}
