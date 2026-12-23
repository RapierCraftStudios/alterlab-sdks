"""scrapy-alterlab: retry a response through AlterLab only when it is a challenge or block."""

__version__ = "0.1.0"

from scrapy_alterlab import middleware  # noqa: E402  (middleware reads __version__)

__all__ = ["middleware", "__version__"]
