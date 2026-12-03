"""
CertPulse Client Bundle Loader.
Loads the self-contained frontend script from src/builders/static/app.js.
"""

from __future__ import annotations

from pathlib import Path

_STATIC_APP_JS = Path(__file__).resolve().parent / "static" / "app.js"
JS_TEMPLATE = _STATIC_APP_JS.read_text(encoding="utf-8") if _STATIC_APP_JS.exists() else ""


def generate_client_bundle(
    offers_json: str = "[]",
    news_json: str = "[]",
    last_sync_iso: str = "",
) -> str:
    """Returns the self-contained vanilla JavaScript controller for the dashboard."""
    del offers_json, news_json, last_sync_iso  # Injected via JSON <script> tags in HTML template
    if _STATIC_APP_JS.exists():
        return _STATIC_APP_JS.read_text(encoding="utf-8")
    return JS_TEMPLATE
