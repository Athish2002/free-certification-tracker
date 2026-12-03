"""
CertPulse Theme Engine: GitHub Dark and GitHub Light design tokens and Zero-FOIT script.
"""

from __future__ import annotations

import json
from typing import Any

DEFAULT_THEME = "github-dark"

THEMES: list[dict[str, Any]] = [
    {
        "id": "github-dark",
        "name": "GitHub Dark",
        "type": "dark",
        "dot": "#58a6ff",
        "meta": "#0d1117",
        "vars": {
            "--canvas-default": "#0d1117",
            "--canvas-subtle": "#161b22",
            "--canvas-inset": "#1c2128",
            "--border-default": "#30363d",
            "--border-muted": "#21262d",
            "--fg-default": "#e6edf3",
            "--fg-muted": "#8b949e",
            "--fg-subtle": "#6e7681",
            "--accent-fg": "#58a6ff",
            "--accent-emphasis": "#1f6feb",
            "--accent-subtle": "rgba(56, 139, 253, 0.14)",
            "--success-fg": "#3fb950",
            "--success-subtle": "rgba(46, 160, 67, 0.14)",
            "--attention-fg": "#d29922",
            "--attention-subtle": "rgba(187, 128, 9, 0.15)",
            "--danger-fg": "#f85149",
            "--danger-subtle": "rgba(248, 81, 73, 0.14)",
            "--btn-primary-bg": "#1f6feb",
            "--btn-primary-hover": "#388bfd",
            "--btn-default-bg": "#21262d",
            "--btn-default-hover": "#30363d",
        },
    },
    {
        "id": "github-light",
        "name": "GitHub Light",
        "type": "light",
        "dot": "#0969da",
        "meta": "#ffffff",
        "vars": {
            "--canvas-default": "#ffffff",
            "--canvas-subtle": "#f6f8fa",
            "--canvas-inset": "#eff2f5",
            "--border-default": "#d0d7de",
            "--border-muted": "#e5e9f0",
            "--fg-default": "#1f2328",
            "--fg-muted": "#59636e",
            "--fg-subtle": "#6e7781",
            "--accent-fg": "#0969da",
            "--accent-emphasis": "#0969da",
            "--accent-subtle": "rgba(9, 105, 218, 0.08)",
            "--success-fg": "#1a7f37",
            "--success-subtle": "#dafbe1",
            "--attention-fg": "#9a6700",
            "--attention-subtle": "#fff8c5",
            "--danger-fg": "#cf222e",
            "--danger-subtle": "#ffebe9",
            "--btn-primary-bg": "#0969da",
            "--btn-primary-hover": "#0860ca",
            "--btn-default-bg": "#f6f8fa",
            "--btn-default-hover": "#eaeef2",
        },
    },
]


def generate_css_variables() -> str:
    """Generates clean CSS custom properties for GitHub Dark and GitHub Light themes."""
    blocks = []
    for theme in THEMES:
        selector = ":root, [data-theme='github-dark']" if theme["id"] == "github-dark" else f"[data-theme='{theme['id']}']"
        decls = "\n".join(f"    {k}: {v};" for k, v in theme["vars"].items())
        blocks.append(f"{selector} {{\n{decls}\n}}")
    return "\n\n".join(blocks)


def generate_zero_foit_script() -> str:
    """Inline <head> script preventing flash of unstyled content. Defaults to github-dark."""
    return """<script>
(function() {
    try {
        var saved = localStorage.getItem('certpulse_theme_v2') || localStorage.getItem('theme');
        var chosen = (saved === 'github-light' || saved === 'light') ? 'github-light' : 'github-dark';
        document.documentElement.setAttribute('data-theme', chosen);
        var metaTheme = document.querySelector('meta[name="theme-color"]');
        if (metaTheme) metaTheme.setAttribute('content', chosen === 'github-light' ? '#ffffff' : '#0d1117');
    } catch (e) {}
})();
</script>"""


def get_theme_by_id(theme_id: str) -> dict[str, Any]:
    """Retrieve theme dictionary by ID, falling back to github-dark / github-light."""
    for theme in THEMES:
        if theme["id"] == theme_id:
            return theme
    if theme_id in ("light", "github-light", "catppuccin-latte", "solarized-light"):
        return THEMES[1]
    return THEMES[0]


def get_theme_json() -> str:
    """Returns JSON string of supported themes."""
    return json.dumps(THEMES)


def generate_theme_dropdown_html() -> str:
    """Compatibility helper; theme toggle button replaces multi-theme dropdown."""
    return ""


def generate_theme_dropdown_options() -> str:
    """Emits HTML option tags for supported GitHub Dark and Light themes."""
    options = []
    for t in THEMES:
        selected = " selected" if t["id"] == DEFAULT_THEME else ""
        options.append(f'<option value="{t["id"]}"{selected}>{t["name"]} ({t["type"]})</option>')
    return "\n".join(options)
