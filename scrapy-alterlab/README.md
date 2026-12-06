# scrapy-alterlab

[![PyPI](https://img.shields.io/pypi/v/scrapy-alterlab?logo=pypi&logoColor=white)](https://pypi.org/project/scrapy-alterlab/) [![license](https://img.shields.io/badge/license-MIT-blue)](https://github.com/RapierCraftStudios/alterlab-sdks/blob/main/LICENSE)

A Scrapy downloader middleware that retries a response through [AlterLab](https://alterlab.io) only when it is a challenge or block page (a Cloudflare or DataDome interstitial, a CAPTCHA, a 403 or 429, an empty JavaScript shell). Responses that already work are never touched.

Keywords: scrapy, anti-bot, cloudflare, captcha, scraping.

## Install

```bash
pip install scrapy-alterlab
```

## Usage

```python
# settings.py
DOWNLOADER_MIDDLEWARES = {"scrapy_alterlab.middleware.AlterLabFallbackMiddleware": 950}
ALTERLAB_API_KEY = "..."  # optional: without it a free trial key is requested
```

Classification uses the response status and generic challenge signals, never a list of domains. The AlterLab request starts at the lowest tier. Set `request.meta["dont_alterlab"] = True` to opt a request out; a fallback response sets `request.meta["alterlab_via"] = "alterlab"`.
