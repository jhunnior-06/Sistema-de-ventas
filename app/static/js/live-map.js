// Seguimiento del motorizado: consulta su última ubicación cada 15 s y mueve el mapa.
(() => {
  const box = document.querySelector("[data-live-map]");
  if (!box) return;
  const frame = box.querySelector("iframe");
  const link = box.querySelector("[data-live-link]");
  const status = box.querySelector("[data-live-status]");
  const POLL_MS = 15000;
  let last = "";

  async function refresh() {
    try {
      const response = await fetch(box.dataset.liveMap, {headers: {Accept: "application/json"}});
      if (!response.ok) return;
      const data = await response.json();
      if (!data.live) { status.textContent = "El pedido ya no está en camino."; return; }
      if (data.lat === null) { setTimeout(refresh, POLL_MS); return; }
      const point = `${data.lat},${data.lng}`;
      if (point !== last) {
        last = point;
        frame.src = `https://maps.google.com/maps?q=${point}&z=16&output=embed`;
        link.href = `https://www.google.com/maps/search/?api=1&query=${point}`;
        link.hidden = false;
      }
      const time = new Date(data.updated_at).toLocaleTimeString("es-PE", {hour: "2-digit", minute: "2-digit"});
      status.textContent = `Última ubicación: ${time}`;
    } catch { /* Sin conexión: se reintenta en la próxima vuelta. */ }
    setTimeout(refresh, POLL_MS);
  }
  refresh();
})();
