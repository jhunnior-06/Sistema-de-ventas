"""Tras publicar, el navegador debe pedir los CSS/JS nuevos y no usar los viejos."""
import re

from app.web import ASSET_VERSION


def test_pages_link_versioned_static_files(client):
    html = client.get("/tienda").text
    assert f'<meta name="vf-v" content="{ASSET_VERSION}">' in html
    static_urls = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
    assert static_urls
    assert all(f"?v={ASSET_VERSION}" in url for url in static_urls), static_urls


def test_cache_headers(client):
    page = client.get("/tienda")
    assert page.headers["cache-control"] == "no-store"
    versioned = client.get(f"/static/css/app.css?v={ASSET_VERSION}")
    assert versioned.status_code == 200
    assert "immutable" in versioned.headers["cache-control"]
    assert client.get("/static/css/app.css").headers["cache-control"] == "no-cache"
    assert client.get("/health").headers.get("cache-control") is None
