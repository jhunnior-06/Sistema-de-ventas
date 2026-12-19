"""App instalable (PWA): manifest, service worker y página sin conexión.

El service worker NO guarda páginas: las pide siempre a la red para que cada
publicación se vea al instante. Solo guarda:

* la página "Sin conexión", que se muestra si no hay internet;
* los CSS/JS/íconos versionados (``?v=``), que nunca cambian para una misma URL.

Su código lleva la versión de la publicación, así que en cada despliegue el
navegador instala uno nuevo y borra lo que guardó el anterior.
"""
import json
import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from app.business import business
from app.web import ASSET_VERSION, asset, render

router = APIRouter()

OFFLINE_PATH = "/sin-conexion"
THEME_COLOR = "#5b2bff"
NO_CACHE = {"Cache-Control": "no-cache"}

# Huella SHA-256 del certificado con que se firma el APK (app de Android).
# Con ella Android confía en que el APK y la web son del mismo dueño y abre la
# tienda a pantalla completa, sin barra de dirección. Varias se separan con coma.
ANDROID_PACKAGE = "app.ventafacil.tienda"
ANDROID_CERT_SHA256 = os.getenv("ANDROID_CERT_SHA256", "")


def _short_name(name: str) -> str:
    return name if len(name) <= 12 else name.split()[0][:12]


@router.get("/manifest.webmanifest", include_in_schema=False)
def manifest() -> Response:
    name = business.get("name") or "VentaFácil"
    data = {
        "id": "/tienda",
        "name": name,
        "short_name": _short_name(name),
        "description": f"Compra en {name}: ofertas, carrito, seguimiento de pedidos y más.",
        "lang": "es",
        "start_url": "/tienda?origen=app",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#ffffff",
        "theme_color": THEME_COLOR,
        "categories": ["shopping", "business"],
        "icons": [
            {"src": asset("pwa/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": asset("pwa/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": asset("pwa/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Ofertas", "url": "/tienda?ofertas=1"},
            {"name": "Carrito", "url": "/carrito"},
            {"name": "Mis pedidos", "url": "/mis-pedidos"},
        ],
    }
    return Response(
        json.dumps(data, ensure_ascii=False),
        media_type="application/manifest+json",
        headers=NO_CACHE,
    )


SERVICE_WORKER = """\
// Generado por el servidor: cambia en cada publicación.
const VERSION = %(version)s;
const CACHE = "vf-" + VERSION;
const OFFLINE = %(offline)s;
const PRECACHE = %(precache)s;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("vf-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Páginas: siempre de la red (nunca versiones viejas). Sin internet, aviso.
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match(OFFLINE)));
    return;
  }

  // CSS/JS/íconos versionados: la misma URL nunca cambia, se pueden guardar.
  if (url.pathname.startsWith("/static/") && url.searchParams.has("v")) {
    event.respondWith(
      caches.open(CACHE).then((cache) =>
        cache.match(req).then((hit) => hit || fetch(req).then((res) => {
          if (res.ok) cache.put(req, res.clone());
          return res;
        }))
      )
    );
  }
  // Lo demás (API, fotos, etc.) va directo a la red, como sin service worker.
});
"""


@router.get("/sw.js", include_in_schema=False)
def service_worker() -> Response:
    precache = [
        OFFLINE_PATH,
        asset("pwa/icon-192.png"),
        asset("favicon.svg"),
    ]
    body = SERVICE_WORKER % {
        "version": json.dumps(ASSET_VERSION),
        "offline": json.dumps(OFFLINE_PATH),
        "precache": json.dumps(precache),
    }
    return Response(
        body,
        media_type="text/javascript",
        headers={**NO_CACHE, "Service-Worker-Allowed": "/"},
    )


@router.get(OFFLINE_PATH, include_in_schema=False)
def offline(request: Request):
    return render(request, "offline.html")


@router.get("/.well-known/assetlinks.json", include_in_schema=False)
def asset_links() -> JSONResponse:
    fingerprints = [f.strip().upper() for f in ANDROID_CERT_SHA256.split(",") if f.strip()]
    statements = [{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": ANDROID_PACKAGE,
            "sha256_cert_fingerprints": fingerprints,
        },
    }] if fingerprints else []
    return JSONResponse(statements, headers=NO_CACHE)
