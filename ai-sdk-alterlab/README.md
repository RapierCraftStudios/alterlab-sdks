# @alterlab/ai-sdk

Vercel AI SDK tool that reads a URL with your own fetch and retries through AlterLab only when
the fetch is blocked (HTTP 403/429, a bot-protection challenge page, a CAPTCHA, or an empty
JavaScript shell). Normal pages, 404s and network errors never reach AlterLab.

```ts
import { generateText } from "ai";
import { alterlabFallbackTool } from "@alterlab/ai-sdk";

await generateText({
  model,
  tools: { readPage: alterlabFallbackTool() }, // uses ALTERLAB_API_KEY
  prompt: "Summarize https://example.com",
});
```

Pass `{ fetch, apiKey, baseUrl }` to use your own fetch or credentials.
