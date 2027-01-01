# @alterlab/ai-sdk

Vercel AI SDK tool that reads a URL with your own fetch and retries through AlterLab only when
the fetch is blocked (HTTP 403/429, a bot-protection challenge page, a CAPTCHA, or an empty
JavaScript shell). Normal pages, 404s and network errors never reach AlterLab.

**[Get a free API key](https://alterlab.io/signup?utm_source=npm&utm_medium=readme&utm_campaign=%40alterlab%2Fai-sdk)**: up to 5,000 free requests, no card required.

Need actions on websites too, such as signing in, filling forms or clicking through steps? [AlterLab Hands](https://www.npmjs.com/package/alterlab-hands) lets your AI tool do them in your own Chrome, with your approval: `npm i -g alterlab-hands` (free, early release).

```ts
import { generateText } from "ai";
import { alterlabFallbackTool } from "@alterlab/ai-sdk";

await generateText({
  model,
  tools: { readPage: alterlabFallbackTool() }, // uses ALTERLAB_API_KEY
  prompt: "Summarize https://example.com",
});
```

Pass `{ fetch, apiKey, baseUrl }` to use your own fetch or credentials. The package has no AlterLab SDK
dependency, so it does not read the key saved by `alterlab login`: set `ALTERLAB_API_KEY` or pass `apiKey`.

Not on npm yet? Build from source, then `npm install` the tarball in your project:

```bash
git clone https://github.com/RapierCraftStudios/alterlab-sdks.git
cd alterlab-sdks/ai-sdk-alterlab && npm install && npm run build && npm pack
```
