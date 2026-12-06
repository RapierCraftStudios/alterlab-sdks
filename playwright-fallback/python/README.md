# alterlab-playwright-fallback

Wrap `page.goto(...)` so a challenge or block page is fetched through [AlterLab](https://alterlab.io) instead. Pages that load normally are returned as they are.

Keywords: playwright, anti-bot, cloudflare, captcha, stealth.

## Install

```bash
npm install alterlab-playwright-fallback    # Node
pip install alterlab-playwright-fallback    # Python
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
