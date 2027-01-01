# scrapy-alterlab

[![license](https://img.shields.io/badge/license-MIT-blue)](https://github.com/RapierCraftStudios/alterlab-sdks/blob/main/LICENSE)

A Scrapy downloader middleware that retries a response through AlterLab only when it is a challenge or block page (a Cloudflare or DataDome interstitial, a CAPTCHA, a 403 or 429, an empty JavaScript shell). Responses that already work are never touched.

Keywords: scrapy, anti-bot, cloudflare, captcha, scraping.

**[Get a free API key](https://alterlab.io/signup?utm_source=pypi&utm_medium=readme&utm_campaign=scrapy-alterlab)**: up to 5,000 free requests, no card required.

Need actions on websites too, such as signing in, filling forms or clicking through steps? [AlterLab Hands](https://www.npmjs.com/package/alterlab-hands) lets your AI tool do them in your own Chrome, with your approval: `npm i -g alterlab-hands` (free, early release).

## Install

```bash
pip install scrapy-alterlab
```

Not on PyPI yet? Install from source:

```bash
pip install "git+https://github.com/RapierCraftStudios/alterlab-sdks.git#subdirectory=scrapy-alterlab"
```

## Usage

```python
# settings.py
DOWNLOADER_MIDDLEWARES = {"scrapy_alterlab.middleware.AlterLabFallbackMiddleware": 950}
ALTERLAB_API_KEY = "..."  # optional: without it a free trial key is requested
```

Classification uses the response status and generic challenge signals, never a list of domains. The AlterLab request starts at the lowest tier. Set `request.meta["dont_alterlab"] = True` to opt a request out; a fallback response sets `request.meta["alterlab_via"] = "alterlab"`.
