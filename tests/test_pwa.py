"""La tienda se puede instalar como app sin volver a mostrar versiones viejas."""
from app.web import ASSET_VERSION


def test_manifest(client):
    res = client.get("/manifest.webmanifest")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/manifest+json")
    data = res.json()
    assert data["display"] == "standalone"
    assert data["start_url"].startswith("/tienda")
    sizes = {icon["sizes"] for icon in data["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(icon["purpose"] == "maskable" for icon in data["icons"])
    for icon in data["icons"]:
        assert client.get(icon["src"]).status_code == 200


def test_service_worker_changes_each_release_and_never_caches_pages(client):
    res = client.get("/sw.js")
    assert res.status_code == 200
    assert "javascript" in res.headers["content-type"]
    assert res.headers["cache-control"] == "no-cache"
    body = res.text
    assert f'"{ASSET_VERSION}"' in body
    # Páginas siempre desde la red; solo el aviso sin conexión sale de la caché.
    assert 'req.mode === "navigate"' in body
    assert "fetch(req).catch(() => caches.match(OFFLINE))" in body


def test_offline_page(client):
    res = client.get("/sin-conexion")
    assert res.status_code == 200
    assert "Sin conexión" in res.text


def test_pages_link_manifest_and_install_script(client):
    for path in ("/tienda", "/login"):
        html = client.get(path).text
        assert '<link rel="manifest" href="/manifest.webmanifest">' in html
        assert f"/static/js/pwa.js?v={ASSET_VERSION}" in html
        assert f"/static/pwa/apple-touch-icon.png?v={ASSET_VERSION}" in html


def test_assetlinks_is_valid_json(client):
    res = client.get("/.well-known/assetlinks.json")
    assert res.status_code == 200
    assert isinstance(res.json(), list)
