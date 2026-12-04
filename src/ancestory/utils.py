"""Shared helpers for resources and links."""

from importlib.resources import files
from urllib.parse import urlsplit

from ancestory.constants import TEXT_ENCODING


def read_rule(filename: str) -> str:
    """Read a Markdown instruction or template bundled with the agents."""
    rule = files("ancestory.agents").joinpath("rules").joinpath(filename)
    content = rule.read_text(encoding=TEXT_ENCODING).strip()
    if not content:
        raise ValueError(f"Файл правил пуст: {rule}")
    return content


def is_http_url(url: str | None) -> bool:
    """Check whether a link has an HTTP or HTTPS scheme and a host."""
    try:
        parts = urlsplit((url or "").strip())
        return parts.scheme in {"http", "https"} and bool(parts.hostname)
    except ValueError:
        return False
