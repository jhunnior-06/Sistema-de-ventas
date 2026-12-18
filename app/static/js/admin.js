// Panel: ventanas modales y atajos de fechas.
document.addEventListener("click", event => {
  const opener = event.target.closest("[data-open]");
  if (opener) {
    document.querySelector(opener.dataset.open)?.showModal();
    return;
  }
  const closer = event.target.closest("[data-close]");
  if (closer) { closer.closest("dialog")?.close(); return; }
  if (event.target.tagName === "DIALOG") event.target.close(); // Clic fuera del contenido.

  const range = event.target.closest("[data-range]");
  if (range) {
    event.preventDefault();
    const form = range.closest("form");
    const today = new Date();
    const iso = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    let start = new Date(today);
    if (range.dataset.range === "month") start.setDate(1);
    else start.setDate(today.getDate() - Number(range.dataset.range));
    form.desde.value = iso(start);
    form.hasta.value = iso(today);
    form.submit();
  }
});

// Foto del producto: acepta cualquier imagen (elegida, arrastrada o pegada con Ctrl+V)
// y la reduce en el navegador para que suba rápido y no pase el límite del servidor.
(() => {
  const MAX_SIDE = 1600;
  const MAX_UPLOAD = 4 * 1024 * 1024; // Vercel rechaza cuerpos de más de 4.5 MB.

  const loadImage = file => new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("decode")); };
    img.src = url;
  });

  async function shrink(file) {
    const img = await loadImage(file); // HEIC solo se decodifica en Safari; si falla, se sube tal cual.
    const scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    for (const quality of [0.9, 0.8, 0.65, 0.5]) {
      const blob = await new Promise(r => canvas.toBlob(r, "image/webp", quality));
      const type = blob && blob.type === "image/webp" ? "image/webp" : "image/jpeg";
      const out = type === "image/webp" ? blob : await new Promise(r => canvas.toBlob(r, "image/jpeg", quality));
      if (out && out.size <= MAX_UPLOAD) {
        return new File([out], "foto." + (type === "image/webp" ? "webp" : "jpg"), { type });
      }
    }
    throw new Error("size");
  }

  function setup(field) {
    const input = field.querySelector("[data-photo-input]");
    const preview = field.querySelector("[data-photo-preview]");
    const status = field.querySelector("[data-photo-status]");
    const drop = field.querySelector(".photo-drop");
    const form = field.closest("form");
    let pending = null;

    const say = (text, isError = false) => { status.textContent = text; status.classList.toggle("error", isError); };

    async function use(file) {
      if (!file) return;
      if (file.type && !file.type.startsWith("image/") && !/\.(heic|heif)$/i.test(file.name)) {
        say("Ese archivo no es una imagen.", true);
        return;
      }
      say("Optimizando la foto…");
      pending = (async () => {
        let ready = file;
        try {
          ready = await shrink(file);
          preview.innerHTML = "";
          const img = document.createElement("img");
          img.src = URL.createObjectURL(ready);
          preview.append(img);
          say(`Lista: ${(ready.size / 1024).toFixed(0)} KB. Se guardará al pulsar Guardar.`);
        } catch {
          if (file.size > MAX_UPLOAD) {
            say("No se pudo reducir esta foto en este navegador y pesa más de 4 MB. Prueba con otra o una captura.", true);
            input.value = "";
            return;
          }
          preview.innerHTML = "";
          say(`Se subirá "${file.name}" y se optimizará al guardar.`);
        }
        const dt = new DataTransfer();
        dt.items.add(ready);
        input.files = dt.files;
      })();
      await pending;
      pending = null;
    }

    // Asignar input.files desde código no dispara "change", así que no hay bucle.
    input.addEventListener("change", () => use(input.files[0]));
    drop.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
    ["dragenter", "dragover"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add("dragging"); }));
    ["dragleave", "drop"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove("dragging"); }));
    drop.addEventListener("drop", e => use(e.dataTransfer.files[0]));
    form.addEventListener("paste", e => {
      const item = [...(e.clipboardData?.items || [])].find(i => i.kind === "file" && i.type.startsWith("image/"));
      if (item) { e.preventDefault(); use(item.getAsFile()); }
    });
    form.addEventListener("submit", async e => {
      if (!pending) return;
      e.preventDefault();
      await pending;
      form.requestSubmit();
    });
  }

  document.querySelectorAll("[data-photo-field]").forEach(setup);
})();
