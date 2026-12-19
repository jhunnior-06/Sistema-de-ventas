// Página del motorizado: envía su ubicación cada vez que cambia (como mucho cada 10 s).
(() => {
  const button = document.getElementById("share-btn");
  const message = document.getElementById("share-msg");
  if (!button) return;
  const MIN_INTERVAL_MS = 10000;
  let lastSent = 0;
  let watchId = null;
  let wakeLock = null;

  const say = (text) => { message.textContent = text; };

  async function send(position) {
    const now = Date.now();
    if (now - lastSent < MIN_INTERVAL_MS) return;
    lastSent = now;
    try {
      const response = await fetch(button.dataset.url, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({lat: position.coords.latitude, lng: position.coords.longitude}),
      });
      if (response.status === 409) {
        navigator.geolocation.clearWatch(watchId);
        say("El pedido ya fue entregado. Ya no se comparte tu ubicación.");
        button.disabled = true;
        return;
      }
      if (!response.ok) throw new Error();
      say(`Ubicación enviada a las ${new Date().toLocaleTimeString("es-PE", {hour: "2-digit", minute: "2-digit"})}. Deja esta página abierta.`);
    } catch {
      say("Sin conexión: reintentaremos en unos segundos.");
      lastSent = 0;
    }
  }

  button.addEventListener("click", async () => {
    if (!("geolocation" in navigator)) { say("Este celular no permite compartir la ubicación."); return; }
    button.disabled = true;
    button.textContent = "Compartiendo ubicación…";
    try { wakeLock = await navigator.wakeLock?.request("screen"); } catch { wakeLock = null; }
    watchId = navigator.geolocation.watchPosition(send, (error) => {
      button.disabled = false;
      button.textContent = "Compartir mi ubicación";
      say(error.code === 1 ? "Permite el acceso a tu ubicación para compartirla con el cliente." : "No pudimos obtener tu ubicación. Intenta de nuevo.");
    }, {enableHighAccuracy: true, maximumAge: 5000, timeout: 20000});
  });
})();
