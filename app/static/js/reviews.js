// Opiniones del producto: fotos del cliente (como en los marketplaces),
// filtro "Con fotos" y visor de fotos a pantalla completa.
(() => {
  const MAX_SIDE = 1600;
  const MAX_TOTAL = 4 * 1024 * 1024; // Vercel rechaza cuerpos de más de 4.5 MB.

  const loadImage = file => new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("decode")); };
    img.src = url;
  });

  // Reduce la foto en el navegador para que suba rápido; HEIC solo se decodifica en Safari
  // (si falla, se sube tal cual y el servidor la convierte).
  async function shrink(file, budget) {
    const img = await loadImage(file);
    const scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    let out = null;
    for (const quality of [0.85, 0.7, 0.55, 0.4]) {
      out = await new Promise(r => canvas.toBlob(r, "image/jpeg", quality));
      if (out && out.size <= budget) break;
    }
    return new File([out], "foto.jpg", {type: "image/jpeg"});
  }

  const form = document.querySelector("[data-review-form]");
  if (form) {
    const field = form.querySelector(".review-photos-field");
    const input = form.querySelector("[data-review-photos]");
    const thumbs = form.querySelector("[data-review-thumbs]");
    const status = form.querySelector("[data-review-photo-status]");
    const addTile = form.querySelector(".review-add-photo");
    const max = Number(field.dataset.max) || 5;
    let files = [];
    let busy = null;

    const say = (text, isError = false) => { status.textContent = text; status.classList.toggle("error", isError); };

    function sync() {
      const dt = new DataTransfer();
      files.forEach(f => dt.items.add(f));
      input.files = dt.files; // Asignarlo por código no dispara "change".
      thumbs.innerHTML = "";
      files.forEach((file, index) => {
        const item = document.createElement("div");
        item.className = "review-thumb";
        const img = document.createElement("img");
        img.src = URL.createObjectURL(file);
        img.alt = `Foto ${index + 1}`;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "review-thumb-remove";
        remove.setAttribute("aria-label", "Quitar foto");
        remove.textContent = "×";
        remove.addEventListener("click", () => { files.splice(index, 1); sync(); say(""); });
        item.append(img, remove);
        thumbs.append(item);
      });
      addTile.hidden = files.length >= max;
    }

    async function add(list) {
      const picked = [...list].filter(f => !f.type || f.type.startsWith("image/") || /\.(heic|heif)$/i.test(f.name));
      if (!picked.length) { say("Elige fotos (JPG, PNG, HEIC…).", true); sync(); return; }
      const room = max - files.length;
      if (picked.length > room) say(`Solo puedes subir hasta ${max} fotos.`, true);
      else say("Preparando fotos…");
      busy = (async () => {
        const budget = Math.floor(MAX_TOTAL / max);
        for (const file of picked.slice(0, room)) {
          try { files.push(await shrink(file, budget)); }
          catch {
            if (file.size > budget) { say(`"${file.name}" no se pudo reducir en este navegador y pesa mucho.`, true); continue; }
            files.push(file);
          }
        }
        sync();
        if (picked.length <= room) say(files.length ? `${files.length} de ${max} fotos listas.` : "");
      })();
      await busy;
      busy = null;
    }

    input.addEventListener("change", () => add(input.files));
    form.addEventListener("paste", e => {
      const items = [...(e.clipboardData?.items || [])].filter(i => i.kind === "file" && i.type.startsWith("image/"));
      if (items.length) { e.preventDefault(); add(items.map(i => i.getAsFile())); }
    });
    ["dragenter", "dragover"].forEach(t => field.addEventListener(t, e => { e.preventDefault(); field.classList.add("dragging"); }));
    ["dragleave", "drop"].forEach(t => field.addEventListener(t, e => { e.preventDefault(); field.classList.remove("dragging"); }));
    field.addEventListener("drop", e => add(e.dataTransfer.files));
    form.addEventListener("submit", async e => {
      if (!busy) return;
      e.preventDefault();
      await busy;
      form.requestSubmit();
    });
  }

  // Filtro "Todas" / "Con fotos".
  document.querySelectorAll("[data-review-filter]").forEach(chip => chip.addEventListener("click", () => {
    document.querySelectorAll("[data-review-filter]").forEach(c => c.classList.toggle("active", c === chip));
    const onlyPhotos = chip.dataset.reviewFilter === "photos";
    document.querySelectorAll(".reviews-list .review").forEach(r => { r.hidden = onlyPhotos && !r.hasAttribute("data-has-photos"); });
  }));

  // Visor de fotos.
  const viewer = document.querySelector("[data-photo-viewer]");
  if (viewer) {
    document.addEventListener("click", event => {
      const photo = event.target.closest("[data-review-photo]");
      if (photo) {
        viewer.querySelector("img").src = photo.dataset.reviewPhoto;
        viewer.querySelector("p").textContent = photo.dataset.caption || "";
        viewer.showModal();
        return;
      }
      if (event.target.closest("[data-close]") || event.target === viewer) viewer.close();
    });
  }
})();
