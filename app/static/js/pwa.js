/* App instalable: registra el service worker y ofrece "Instalar app".
 *  - Android/Chrome/Edge: usa el aviso de instalación del navegador.
 *  - iPhone/iPad (Safari): muestra los pasos de "Agregar a inicio".
 *  - Ya instalada (abierta como app): no muestra nada.
 */
(() => {
  "use strict";

  if ("serviceWorker" in navigator) {
    addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" }).catch(() => {});
    });
  }

  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  if (standalone) { document.documentElement.classList.add("pwa-standalone"); return; }

  const ua = navigator.userAgent;
  const isIOS = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const isIOSSafari = isIOS && /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|GSA/.test(ua);
  const isMobile = isIOS || /Android|Mobi/.test(ua);
  const DISMISS_KEY = "vf_pwa_banner_hidden";
  const DISMISS_DAYS = 7;
  const appName = document.querySelector('meta[name="apple-mobile-web-app-title"]')?.content || "la tienda";
  const iconUrl = document.querySelector('link[rel="apple-touch-icon"]')?.href || "";
  let deferredPrompt = null;

  const svg = (d) => `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const ICON_INSTALL = svg('<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M12 7v7"/><path d="m9 11 3 3 3-3"/><path d="M11 18.5h2"/>');
  const ICON_SHARE = svg('<path d="M12 3v12"/><path d="m8 7 4-4 4 4"/><path d="M6 11H5a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-8a1 1 0 0 0-1-1h-1"/>');
  const ICON_PLUS = svg('<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M12 8v8M8 12h8"/>');
  const ICON_X = svg('<path d="M18 6 6 18M6 6l12 12"/>');

  const bannerHidden = () => {
    const until = Number(localStorage.getItem(DISMISS_KEY) || 0);
    return Date.now() < until;
  };

  function el(html) {
    const t = document.createElement("template");
    t.innerHTML = html.trim();
    return t.content.firstElementChild;
  }

  function showIOSSteps() {
    const sheet = el(`
      <div class="pwa-sheet" role="dialog" aria-modal="true" aria-labelledby="pwa-sheet-title">
        <div class="pwa-sheet-card">
          <button type="button" class="pwa-close" aria-label="Cerrar">${ICON_X}</button>
          ${iconUrl ? `<img src="${iconUrl}" alt="" class="pwa-sheet-icon">` : ""}
          <h3 id="pwa-sheet-title">Instala ${appName} en tu iPhone</h3>
          <ol>
            <li><span class="pwa-step">1</span><span>Toca <b>Compartir</b> ${ICON_SHARE} abajo en Safari.</span></li>
            <li><span class="pwa-step">2</span><span>Elige <b>Agregar a inicio</b> ${ICON_PLUS}</span></li>
            <li><span class="pwa-step">3</span><span>Toca <b>Agregar</b>. El ícono aparecerá en tu pantalla de inicio.</span></li>
          </ol>
          <button type="button" class="pwa-btn pwa-ok">Entendido</button>
        </div>
      </div>`);
    const close = () => sheet.remove();
    sheet.addEventListener("click", (e) => { if (e.target === sheet || e.target.closest(".pwa-close, .pwa-ok")) close(); });
    addEventListener("keydown", function onKey(e) { if (e.key === "Escape") { close(); removeEventListener("keydown", onKey); } });
    document.body.appendChild(sheet);
    sheet.querySelector(".pwa-ok").focus();
  }

  async function install() {
    if (deferredPrompt) {
      deferredPrompt.prompt();
      const { outcome } = await deferredPrompt.userChoice;
      deferredPrompt = null;
      if (outcome === "accepted") hideAll();
      return;
    }
    if (isIOS) showIOSSteps();
  }

  function hideAll() {
    document.querySelectorAll(".pwa-install, .pwa-banner").forEach((n) => n.remove());
  }

  function addHeaderButton() {
    if (document.querySelector(".pwa-install")) return;
    const target = document.querySelector(".store .header-actions") || document.querySelector(".admin-top-actions");
    if (!target) return;
    const btn = el(`<button type="button" class="pwa-install ${target.classList.contains("header-actions") ? "hicon" : "btn btn-ghost"}" title="Instalar app">${ICON_INSTALL}<span>Instalar app</span></button>`);
    btn.addEventListener("click", install);
    target.prepend(btn);
  }

  function addBanner() {
    if (!isMobile || bannerHidden() || document.querySelector(".pwa-banner")) return;
    const banner = el(`
      <div class="pwa-banner" role="region" aria-label="Instalar app">
        ${iconUrl ? `<img src="${iconUrl}" alt="" width="44" height="44">` : ""}
        <div class="pwa-banner-text"><b>Instala la app de ${appName}</b><small>Ábrela desde tu pantalla de inicio, más rápido y sin buscar el enlace.</small></div>
        <button type="button" class="pwa-btn">Instalar</button>
        <button type="button" class="pwa-close" aria-label="Ahora no">${ICON_X}</button>
      </div>`);
    banner.querySelector(".pwa-btn").addEventListener("click", install);
    banner.querySelector(".pwa-close").addEventListener("click", () => {
      localStorage.setItem(DISMISS_KEY, String(Date.now() + DISMISS_DAYS * 864e5));
      banner.remove();
    });
    document.body.appendChild(banner);
  }

  function offer() {
    addHeaderButton();
    addBanner();
    document.querySelectorAll("[data-pwa-install]").forEach((n) => { n.hidden = false; n.onclick = (e) => { e.preventDefault(); install(); }; });
  }

  addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredPrompt = e;
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", offer, { once: true });
    else offer();
  });

  addEventListener("appinstalled", () => { deferredPrompt = null; hideAll(); });

  if (isIOSSafari) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", offer, { once: true });
    else offer();
  }

  window.vfInstallApp = install;
})();
