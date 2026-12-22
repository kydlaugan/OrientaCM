"""Tag {% asset_url 'style.css' %} ajoutant ?v=<mtime> pour invalider le cache navigateur."""

from __future__ import annotations

from pathlib import Path

from django import template
from django.conf import settings
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def asset_url(filename: str) -> str:
    base_url = static(filename)
    candidate = Path(settings.BASE_DIR) / "scoguide" / "static" / filename
    version = "1"
    if candidate.is_file():
        try:
            version = str(int(candidate.stat().st_mtime))
        except OSError:
            pass
    return f"{base_url}?v={version}"
