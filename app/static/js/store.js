// Tienda: carrito y favoritos.
// Con sesión iniciada se guardan en la cuenta (servidor), así cada cuenta ve solo
// los suyos aunque compartan el dispositivo. Sin sesión se guardan en el navegador
// y se pasan a la cuenta al iniciar sesión.
const VF = (() => {
  const GUEST_CART = "vf_guest_cart";
  const GUEST_FAVS = "vf_guest_favs";
  // Claves antiguas, compartidas por todas las cuentas del dispositivo: se descartan.
  ["vf_cart", "vf_favs"].forEach(key => localStorage.removeItem(key));

  const read = (key, fallback) => {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
  };
  const write = (key, value) => localStorage.setItem(key, JSON.stringify(value));

  const accountFlag = document.body.dataset.account;
  let isAccount = accountFlag === "si";
  const state = {cart: {}, favs: []};
  let saving = Promise.resolve();

  function loadGuest() {
    state.cart = read(GUEST_CART, {});
    state.favs = read(GUEST_FAVS, []);
  }

  async function api(path, method = "GET", body) {
    const response = await fetch(path, {
      method, keepalive: method !== "GET", credentials: "same-origin",
      headers: body ? {"Content-Type": "application/json"} : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    if (response.status === 401) return null;
    if (!response.ok) throw new Error("No se pudo guardar");
    return response.json();
  }

  function applyServer(data) {
    state.cart = Object.fromEntries(Object.entries(data.cart).map(([id, qty]) => [id, Number(qty)]));
    state.favs = data.favorites.map(Number);
  }

  // Guarda en la cuenta en orden (una petición tras otra) para no pisar cambios.
  function persist(kind) {
    if (!isAccount) {
      write(kind === "cart" ? GUEST_CART : GUEST_FAVS, kind === "cart" ? state.cart : state.favs);
      return Promise.resolve();
    }
    const body = kind === "cart" ? {items: state.cart} : {ids: state.favs};
    saving = saving.catch(() => {}).then(() => api(`/api/mi-cuenta/${kind === "cart" ? "carrito" : "favoritos"}`, "PUT", body))
      .catch(() => toast("No pudimos guardar el cambio. Revisa tu conexión.", true));
    return saving;
  }

  async function init() {
    if (accountFlag === "no") { loadGuest(); return; }
    let data = null;
    try { data = await api("/api/mi-cuenta/tienda"); } catch { /* sin conexión: queda vacío */ }
    if (!data) { isAccount = false; loadGuest(); return; }
    isAccount = true;
    applyServer(data);
    // Lo que guardó como visitante en este navegador pasa a su cuenta.
    const guestCart = read(GUEST_CART, {}), guestFavs = read(GUEST_FAVS, []);
    const hasGuest = Object.keys(guestCart).length || guestFavs.length;
    if (hasGuest) {
      for (const [id, qty] of Object.entries(guestCart)) state.cart[id] = Math.max(state.cart[id] || 0, Number(qty) || 0);
      state.favs = [...new Set([...state.favs, ...guestFavs.map(Number)])];
      await Promise.all([persist("cart"), persist("favs")]);
      localStorage.removeItem(GUEST_CART);
      localStorage.removeItem(GUEST_FAVS);
    }
  }

  const currency = value => `S/ ${Number(value).toLocaleString("es-PE", {minimumFractionDigits: 2, maximumFractionDigits: 2})}`;
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  const VF_V = document.querySelector('meta[name="vf-v"]')?.content || "";
  const icon = (name, cls = "") => `<svg class="ic ${cls}" aria-hidden="true" focusable="false"><use href="/static/icons.svg?v=${VF_V}#${escapeHtml(name)}"></use></svg>`;
  // Imagen del producto o, si no tiene, el icono de su categoría (igual que la macro product_image).
  const productImage = p => p.image_url
    ? `<img src="${escapeHtml(p.image_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : `<span class="pimg-ph">${icon(p.icon || "tag")}</span>`;

  const cart = () => ({...state.cart});
  const setCart = value => { state.cart = {...value}; updateBadges(); return persist("cart"); };
  const favs = () => [...state.favs];
  const setFavs = value => { state.favs = [...value]; updateBadges(); paintFavs(); return persist("favs"); };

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

  document.addEventListener("click", async event => {
    const add = event.target.closest("[data-add-cart]");
    const buy = event.target.closest("[data-buy-now]");
    const fav = event.target.closest("[data-fav]");
    if (fav) event.preventDefault();
    // Espera a tener el carrito y los favoritos de la cuenta antes de cambiarlos.
    if (add || buy || fav) await ready;
    if (add) {
      const qtyInput = add.dataset.qtyInput && document.querySelector(add.dataset.qtyInput);
      const qty = Math.max(1, Number(qtyInput?.value) || 1);
      if (addToCart(Number(add.dataset.addCart), qty, Number(add.dataset.stock) || Infinity)) {
        flyToCart(add);
        toast("Agregado al carrito");
      }
      return;
    }
    if (buy) {
      const qty = Math.max(1, Number(document.getElementById("pdp-qty")?.value) || 1);
      const items = cart();
      items[buy.dataset.buyNow] = Math.min(Math.max(items[buy.dataset.buyNow] || 0, qty), Number(buy.dataset.stock) || qty);
      setCart(items).finally(() => { location.href = "/carrito#checkout"; });
      return;
    }
    if (fav) { toggleFav(Number(fav.dataset.fav)); return; }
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

  // Las páginas que leen el carrito o los favoritos esperan a VF.ready.
  const ready = init().then(() => { updateBadges(); paintFavs(); });
  return {ready, cart, setCart, favs, setFavs, currency, escapeHtml, toast, paintFavs, icon, productImage};
})();
