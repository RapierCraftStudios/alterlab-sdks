# alterlab-playwright-fallback

Wrap `page.goto(...)` so a challenge or block page is fetched through AlterLab instead. Pages that load normally are returned as they are.

Keywords: playwright, anti-bot, cloudflare, captcha, stealth.

**[Get a free API key](https://alterlab.io/signup?utm_source=npm&utm_medium=readme&utm_campaign=alterlab-playwright-fallback)**: up to 5,000 free requests, no card required.

Need actions on websites too, such as signing in, filling forms or clicking through steps? [AlterLab Hands](https://www.npmjs.com/package/alterlab-hands) lets your AI tool do them in your own Chrome, with your approval: `npm i -g alterlab-hands` (free, early release).

## Install

```bash
npm install alterlab-playwright-fallback    # Node
pip install alterlab-playwright-fallback    # Python
```

Not on npm yet? Build from source, then `npm install` the tarball in your project:

```bash
git clone https://github.com/RapierCraftStudios/alterlab-sdks.git
cd alterlab-sdks/playwright-fallback/node && npm install && npm run build && npm pack
```

## Usage

```ts
import { withFallback } from "alterlab-playwright-fallback";

const result = await withFallback(page.goto(url));
console.log(result.via, result.status); // "browser" or "alterlab"
console.log(result.text);
```

```python
from alterlab_playwright_fallback import with_fallback

result = with_fallback(page.goto(url))  # async: await async_with_fallback(page.goto(url))
print(result.via, result.status_code)
```

Detection uses the response status and generic challenge signals, not domain lists. The AlterLab call starts at the lowest tier; set `ALTERLAB_API_KEY`, or a free trial key is requested.
