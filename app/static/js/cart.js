// Página del carrito y checkout.
(() => {
  const list = document.getElementById("cart-list");
  const empty = document.getElementById("cart-empty");
  const form = document.getElementById("checkout-form");
  const message = document.getElementById("checkout-msg");
  const button = document.getElementById("checkout-btn");
  let products = {};

  const pimg = p => p.image_url
    ? `<img src="${VF.escapeHtml(p.image_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
    : `<span>${VF.escapeHtml(p.name.charAt(0).toUpperCase())}</span>`;

  async function load() {
    const ids = Object.keys(VF.cart());
    if (!ids.length) return render();
    const response = await fetch(`/api/tienda/productos?ids=${ids.join(",")}`);
    const data = await response.json();
    products = Object.fromEntries(data.map(p => [p.id, p]));
    // Limpia productos que ya no existen y ajusta cantidades al stock disponible.
    const items = VF.cart();
    let changed = false;
    for (const id of Object.keys(items)) {
      const p = products[id];
      if (!p || p.stock <= 0) { delete items[id]; changed = true; }
      else if (items[id] > p.stock) { items[id] = p.stock; changed = true; }
    }
    if (changed) { VF.setCart(items); VF.toast("Actualizamos tu carrito según el stock disponible", true); }
    render();
  }

  function render() {
    const items = VF.cart();
    const ids = Object.keys(items);
    empty.hidden = ids.length > 0;
    list.hidden = !ids.length;
    if (form) form.hidden = !ids.length;
    let count = 0, subtotal = 0, regular = 0;
    list.innerHTML = ids.map(id => {
      const p = products[id];
      if (!p) return "";
      const qty = items[id];
      count += qty; subtotal += p.price * qty; regular += p.sale_price * qty;
      return `<article class="cart-item">
        <a href="/producto/${p.id}" class="pimg pimg-${p.id % 6} cart-thumb">${pimg(p)}</a>
        <div class="cart-item-info">
          <a href="/producto/${p.id}" class="cart-item-name">${VF.escapeHtml(p.name)}</a>
          ${p.category ? `<small class="muted">${VF.escapeHtml(p.category)}</small>` : ""}
          <div class="cart-item-price"><b>${VF.currency(p.price)}</b>${p.has_offer ? ` <s>${VF.currency(p.sale_price)}</s> <span class="tag tag-hot inline">-${p.discount_percent}%</span>` : ""}</div>
          ${p.stock <= 5 ? `<small class="stock-warn">Quedan ${p.stock}</small>` : ""}
        </div>
        <div class="qty-picker small" data-id="${p.id}">
          <button type="button" data-step="-1" aria-label="Menos">−</button><span>${qty}</span><button type="button" data-step="1" aria-label="Más" ${qty >= p.stock ? "disabled" : ""}>+</button>
        </div>
        <b class="cart-line">${VF.currency(p.price * qty)}</b>
        <button class="link danger" type="button" data-remove="${p.id}" aria-label="Quitar">✕</button>
      </article>`;
    }).join("");
    document.getElementById("sum-count").textContent = count;
    document.getElementById("sum-subtotal").textContent = VF.currency(regular);
    document.getElementById("sum-total").textContent = VF.currency(subtotal);
    const saving = regular - subtotal;
    document.getElementById("sum-save-row").hidden = saving <= 0.001;
    document.getElementById("sum-save").textContent = `− ${VF.currency(saving)}`;
  }

  list.addEventListener("click", event => {
    const items = VF.cart();
    const step = event.target.closest("[data-step]");
    if (step) {
      const id = step.closest("[data-id]").dataset.id;
      const next = (items[id] || 0) + Number(step.dataset.step);
      if (next <= 0) delete items[id]; else items[id] = Math.min(next, products[id]?.stock ?? next);
      VF.setCart(items); render();
    }
    const remove = event.target.closest("[data-remove]");
    if (remove) { delete items[remove.dataset.remove]; VF.setCart(items); render(); VF.toast("Producto quitado"); }
  });

  if (form) {
    const address = form.querySelector("[data-address]");
    const syncDelivery = () => {
      const delivery = form.delivery_method.value === "delivery";
      address.hidden = !delivery;
      address.querySelector("input").required = delivery;
    };
    form.addEventListener("change", syncDelivery);
    syncDelivery();

    form.addEventListener("submit", async event => {
      event.preventDefault();
      const items = VF.cart();
      if (!Object.keys(items).length) return showMessage("Tu carrito está vacío.");
      if (!form.reportValidity()) return;
      button.disabled = true;
      button.textContent = "Procesando…";
      try {
        const response = await fetch("/api/compras", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            delivery_method: form.delivery_method.value,
            shipping_address: form.shipping_address.value.trim() || null,
            contact_phone: form.contact_phone.value.trim() || null,
            notes: form.notes.value.trim() || null,
            items: Object.entries(items).map(([id, quantity]) => ({product_id: Number(id), quantity})),
          }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "No se pudo registrar el pedido.");
        VF.setCart({});
        location.href = data.redirect_url;
      } catch (error) {
        showMessage(error.message);
        button.disabled = false;
        button.textContent = "Confirmar pedido";
      }
    });
  }

  function showMessage(text) { message.textContent = text; message.className = "form-msg error"; }
  load();
})();
