// Tienda: carrito y favoritos guardados en el navegador (localStorage).
const VF = (() => {
  const CART_KEY = "vf_cart";
  const FAV_KEY = "vf_favs";
  const read = (key, fallback) => {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
  };
  const write = (key, value) => localStorage.setItem(key, JSON.stringify(value));

  const currency = value => `S/ ${Number(value).toLocaleString("es-PE", {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  const icon = (name, cls = "") => `<svg class="ic ${cls}" aria-hidden="true" focusable="false"><use href="/static/icons.svg#${escapeHtml(name)}"></use></svg>`;
  // Imagen del producto o, si no tiene, el icono de su categoría (igual que la macro product_image).
  const productImage = p => p.image_url
    ? `<img src="${escapeHtml(p.image_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : `<span class="pimg-ph">${icon(p.icon || "tag")}</span>`;

  const cart = () => read(CART_KEY, {});
  const setCart = value => { write(CART_KEY, value); updateBadges(); };
  const favs = () => read(FAV_KEY, []);
  const setFavs = value => { write(FAV_KEY, value); updateBadges(); paintFavs(); };

  function addToCart(id, qty = 1, stock = Infinity) {
    const items = cart();
    const current = items[id] || 0;
    const next = Math.min(current + qty, stock);
    if (next === current) { toast("Ya tienes el máximo disponible en tu carrito", true); return false; }
    items[id] = next;
    setCart(items);
    return true;
  }

  function toggleFav(id) {
    const list = favs();
    const index = list.indexOf(id);
    if (index >= 0) { list.splice(index, 1); toast("Quitado de favoritos"); }
    else { list.push(id); toast("Guardado en favoritos"); }
    setFavs(list);
  }

  function updateBadges() {
    const count = Object.values(cart()).reduce((a, b) => a + b, 0);
    document.querySelectorAll("[data-cart-count]").forEach(el => { el.textContent = count; el.hidden = !count; });
    const favCount = favs().length;
    document.querySelectorAll("[data-fav-count]").forEach(el => { el.textContent = favCount; el.hidden = !favCount; });
  }

  function paintFavs() {
    const list = favs();
    document.querySelectorAll("[data-fav]").forEach(btn => {
      const on = list.includes(Number(btn.dataset.fav));
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", on);
    });
  }

  let toastTimer;
  function toast(message, isError = false) {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = message;
    el.className = `toast show${isError ? " error" : ""}`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.className = "toast", 2400);
  }

  function flyToCart(source) {
    const target = document.querySelector(".cart-link");
    if (!source || !target || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const a = source.getBoundingClientRect(), b = target.getBoundingClientRect();
    const dot = document.createElement("span");
    dot.className = "fly-dot";
    dot.style.left = `${a.left + a.width / 2}px`;
    dot.style.top = `${a.top + a.height / 2}px`;
    document.body.appendChild(dot);
    requestAnimationFrame(() => {
      dot.style.transform = `translate(${b.left - a.left - a.width / 2 + 10}px, ${b.top - a.top - a.height / 2 + 10}px) scale(.3)`;
      dot.style.opacity = ".2";
    });
    setTimeout(() => { dot.remove(); target.classList.add("bump"); setTimeout(() => target.classList.remove("bump"), 400); }, 650);
  }

  document.addEventListener("click", event => {
    const add = event.target.closest("[data-add-cart]");
    if (add) {
      const qtyInput = add.dataset.qtyInput && document.querySelector(add.dataset.qtyInput);
      const qty = Math.max(1, Number(qtyInput?.value) || 1);
      if (addToCart(Number(add.dataset.addCart), qty, Number(add.dataset.stock) || Infinity)) {
        flyToCart(add);
        toast("Agregado al carrito");
      }
      return;
    }
    const buy = event.target.closest("[data-buy-now]");
    if (buy) {
      const qty = Math.max(1, Number(document.getElementById("pdp-qty")?.value) || 1);
      const items = cart();
      items[buy.dataset.buyNow] = Math.min(Math.max(items[buy.dataset.buyNow] || 0, qty), Number(buy.dataset.stock) || qty);
      setCart(items);
      location.href = "/carrito#checkout";
      return;
    }
    const fav = event.target.closest("[data-fav]");
    if (fav) { event.preventDefault(); toggleFav(Number(fav.dataset.fav)); return; }
    const step = event.target.closest("[data-qty]");
    if (step) {
      const picker = step.closest(".qty-picker");
      const input = picker.querySelector("input");
      const max = Number(picker.dataset.max) || Infinity;
      input.value = Math.min(max, Math.max(1, (Number(input.value) || 1) + Number(step.dataset.qty)));
      paintQty(picker);
    }
  });

  // Al elegir cantidad, el stock restante y el total se actualizan al costado (como en los marketplaces).
  function paintQty(picker) {
    const input = picker.querySelector("input");
    const max = Number(picker.dataset.max) || Infinity;
    const qty = Math.min(max, Math.max(1, Math.floor(Number(input.value)) || 1));
    picker.querySelector('[data-qty="-1"]').disabled = qty <= 1;
    picker.querySelector('[data-qty="1"]').disabled = qty >= max;
    const box = picker.parentElement;
    const label = box.querySelector("[data-stock-left]");
    if (label) {
      const left = Number(label.dataset.stock) - qty;
      const low = left <= Number(label.dataset.min);
      label.textContent = left <= 0
        ? (qty === 1 ? "¡Te llevas el último!" : `¡Te llevas los últimos ${qty}!`)
        : left === 1 ? "¡Solo queda 1!" : low ? `¡Solo quedan ${left}!` : `Quedan ${left} disponibles`;
      label.className = low ? "stock-warn" : "stock-ok";
    }
    const total = box.querySelector("[data-qty-total]");
    if (total) {
      total.hidden = qty < 2;
      total.textContent = `Total: ${currency(Number(total.dataset.price) * qty)}`;
    }
  }

  document.addEventListener("input", event => {
    const picker = event.target.closest(".qty-picker");
    if (picker) paintQty(picker);
  });
  document.addEventListener("change", event => {
    const picker = event.target.closest(".qty-picker");
    if (!picker || !event.target.matches("input")) return;
    const max = Number(picker.dataset.max) || Infinity;
    event.target.value = Math.min(max, Math.max(1, Math.floor(Number(event.target.value)) || 1));
    paintQty(picker);
  });

  // Menú de cuenta accesible en pantallas táctiles.
  document.querySelectorAll(".account-menu > button").forEach(btn => btn.addEventListener("click", () => btn.parentElement.classList.toggle("open")));

  updateBadges();
  paintFavs();
  return {cart, setCart, favs, setFavs, currency, escapeHtml, toast, paintFavs, icon, productImage};
})();
