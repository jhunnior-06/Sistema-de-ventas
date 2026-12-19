// Página del carrito y checkout.
(() => {
  const list = document.getElementById("cart-list");
  const empty = document.getElementById("cart-empty");
  const form = document.getElementById("checkout-form");
  const message = document.getElementById("checkout-msg");
  const button = document.getElementById("checkout-btn");
  let products = {};

  const pimg = VF.productImage;

  async function load() {
    await VF.ready;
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

  // Productos que el cliente desmarcó (siguen en el carrito, pero no se compran ahora).
  const OFF_KEY = "vf_cart_off";
  // Resumen corto bajo el nombre: primer punto clave o inicio de la descripción.
  const summary = p => {
    const d = p.details || {};
    const h = (d.highlights || [])[0];
    return h ? (h.title ? `${h.title}: ${h.text}` : h.text) : (d.intro || p.description || "");
  };

  // Ficha del producto en un panel lateral, como en Amazon/AliExpress.
  const drawer = document.createElement("dialog");
  drawer.className = "pdrawer";
  drawer.setAttribute("aria-label", "Detalles del producto");
  document.body.append(drawer);
  drawer.addEventListener("click", event => {
    if (event.target === drawer || event.target.closest("[data-drawer-close]")) drawer.close();
  });

  function detailHtml(p) {
    const esc = VF.escapeHtml, d = p.details || {};
    const specs = [...(d.specs || [])];
    if (p.category) specs.push(["Categoría", p.category]);
    if (p.code) specs.push(["Código (SKU)", p.code]);
    specs.push(["Garantía", d.warranty || "Consultar con la tienda"]);
    if (p.store_name) specs.push(["Vendido por", p.store_name]);
    specs.push(["Disponibles", `${p.stock} uds.`]);
    return `<div class="pdrawer-head">
        <h2>Detalles del producto</h2>
        <button type="button" class="btn btn-icon btn-ghost" data-drawer-close aria-label="Cerrar">${VF.icon("x")}</button>
      </div>
      <div class="pdrawer-body">
        <div class="pdrawer-top">
          <span class="pimg pimg-${p.id % 6} pdrawer-img">${pimg(p)}</span>
          <div>
            <h3>${esc(p.name)}</h3>
            ${p.store_name ? `<small class="muted">${VF.icon("store")}Vendido por <b>${esc(p.store_name)}</b></small>` : ""}
            <div class="pdrawer-price"><b>${VF.currency(p.price)}</b>${p.has_offer ? ` <s>${VF.currency(p.sale_price)}</s> <span class="tag tag-hot inline">-${p.discount_percent}%</span>` : ""}</div>
          </div>
        </div>
        ${(d.highlights || []).length ? `<section><h4>Acerca de este artículo</h4><ul class="pdp-bullets">${d.highlights.map(h => `<li>${h.title ? `<b>${esc(h.title)}:</b> ` : ""}${esc(h.text)}</li>`).join("")}</ul></section>` : ""}
        ${d.intro ? `<section><h4>Descripción</h4><p class="pdrawer-desc">${esc(d.intro)}</p></section>` : ""}
        <section><h4>Especificaciones</h4><table class="spec-table"><tbody>${specs.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join("")}</tbody></table></section>
        ${(d.in_box || []).length ? `<section><h4>${VF.icon("package")}Qué incluye</h4><ul class="pdp-inbox">${d.in_box.map(i => `<li>${VF.icon("check")}${esc(i)}</li>`).join("")}</ul></section>` : ""}
      </div>
      <div class="pdrawer-foot"><a class="btn btn-outline" href="/producto/${p.id}">Ver página completa</a><button type="button" class="btn btn-primary" data-drawer-close>Listo</button></div>`;
  }
  const offIds = () => new Set(JSON.parse(localStorage.getItem(OFF_KEY) || "[]").map(String));
  const saveOff = set => localStorage.setItem(OFF_KEY, JSON.stringify([...set]));
  const selectedItems = () => {
    const off = offIds();
    return Object.fromEntries(Object.entries(VF.cart()).filter(([id]) => !off.has(String(id)) && products[id]));
  };

  function itemHtml(p, qty, checked) {
    const esc = VF.escapeHtml;
    const saving = (p.sale_price - p.price) * qty;
    return `<article class="cart-item${checked ? "" : " is-off"}">
        <input class="cart-check" type="checkbox" data-select="${p.id}" ${checked ? "checked" : ""} aria-label="Comprar ${esc(p.name)}">
        <a href="/producto/${p.id}" class="pimg pimg-${p.id % 6} cart-thumb" title="Ver producto">${pimg(p)}</a>
        <div class="cart-item-info">
          <a href="/producto/${p.id}" class="cart-item-name">${esc(p.name)}</a>
          <small class="muted">${[p.category, p.code ? `Cód. ${p.code}` : ""].filter(Boolean).map(esc).join(" · ")}</small>
          ${summary(p) ? `<small class="cart-item-desc">${esc(summary(p))}</small>` : ""}
          <button type="button" class="cart-detail-btn" data-detail="${p.id}">${VF.icon("eye")}Ver detalles del producto</button>
          <div class="cart-item-price"><b>${VF.currency(p.price)}</b>${p.has_offer ? ` <s>${VF.currency(p.sale_price)}</s> <span class="tag tag-hot inline">-${p.discount_percent}%</span>` : ""}</div>
          ${saving > 0.001 ? `<small class="save-note">Ahorras ${VF.currency(saving)}</small>` : ""}
          ${p.stock <= 5 ? `<small class="stock-warn">Quedan ${p.stock}</small>` : `<small class="muted">Disponible: ${p.stock} uds.</small>`}
        </div>
        <div class="qty-picker small" data-id="${p.id}">
          <button type="button" data-step="-1" aria-label="Menos">−</button><span>${qty}</span><button type="button" data-step="1" aria-label="Más" ${qty >= p.stock ? "disabled" : ""}>+</button>
        </div>
        <b class="cart-line">${VF.currency(p.price * qty)}</b>
        <button class="link danger" type="button" data-remove="${p.id}" aria-label="Quitar" title="Quitar">${VF.icon("trash")}</button>
      </article>`;
  }

  function render() {
    const items = VF.cart();
    const ids = Object.keys(items).filter(id => products[id]);
    const off = offIds();
    empty.hidden = Object.keys(items).length > 0;
    list.hidden = !Object.keys(items).length;
    if (form) form.hidden = !Object.keys(items).length;
    let count = 0, subtotal = 0, regular = 0;
    // Como en los marketplaces: agrupado por tienda, cada una envía su parte.
    const groups = new Map();
    for (const id of ids) {
      const key = String(products[id].store_id ?? "0");
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(id);
    }
    const allChecked = ids.length && ids.every(id => !off.has(id));
    let html = ids.length ? `<label class="cart-select-all"><input class="cart-check" type="checkbox" data-select-all ${allChecked ? "checked" : ""}> Seleccionar todo (${ids.length})</label>` : "";
    for (const [storeId, storeIds] of groups) {
      const first = products[storeIds[0]];
      let storeTotal = 0;
      const rows = storeIds.map(id => {
        const p = products[id], qty = items[id], checked = !off.has(id);
        if (checked) { count += qty; subtotal += p.price * qty; regular += p.sale_price * qty; storeTotal += p.price * qty; }
        return itemHtml(p, qty, checked);
      }).join("");
      const storeChecked = storeIds.every(id => !off.has(id));
      html += `<section class="cart-store">
        <header class="cart-store-head">
          <input class="cart-check" type="checkbox" data-select-store="${storeId}" ${storeChecked ? "checked" : ""} aria-label="Seleccionar productos de la tienda">
          <a href="/tienda?tienda=${storeId}">${VF.icon("store")}<b>${VF.escapeHtml(first.store_name || "Tienda")}</b></a>
          <small class="muted">${VF.icon("truck")}Envío: lo coordina esta tienda</small>
        </header>
        ${rows}
        <footer class="cart-store-foot"><span class="muted">Subtotal de la tienda</span><b>${VF.currency(storeTotal)}</b></footer>
      </section>`;
    }
    list.innerHTML = html;
    if (groups.size > 1) {
      list.insertAdjacentHTML("beforeend", `<p class="muted cart-split-note">${VF.icon("package")}Tu compra se dividirá en ${groups.size} pedidos, uno por tienda.</p>`);
    }
    document.getElementById("sum-count").textContent = count;
    document.getElementById("sum-subtotal").textContent = VF.currency(regular);
    document.getElementById("sum-total").textContent = VF.currency(subtotal);
    const saving = regular - subtotal;
    document.getElementById("sum-save-row").hidden = saving <= 0.001;
    document.getElementById("sum-save").textContent = `− ${VF.currency(saving)}`;
  }

  list.addEventListener("click", event => {
    const button = event.target.closest("[data-detail]");
    if (!button || !products[button.dataset.detail]) return;
    drawer.innerHTML = detailHtml(products[button.dataset.detail]);
    drawer.showModal();
  });

  list.addEventListener("change", event => {
    const off = offIds();
    const one = event.target.closest("[data-select]");
    const store = event.target.closest("[data-select-store]");
    const all = event.target.closest("[data-select-all]");
    let ids = [];
    if (one) ids = [one.dataset.select];
    else if (store) ids = Object.keys(products).filter(id => String(products[id].store_id ?? "0") === store.dataset.selectStore);
    else if (all) ids = Object.keys(products);
    else return;
    ids.forEach(id => event.target.checked ? off.delete(String(id)) : off.add(String(id)));
    saveOff(off);
    render();
  });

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
      address.hidden = form.delivery_method.value !== "delivery";
    };
    form.addEventListener("change", syncDelivery);
    syncDelivery();

    form.addEventListener("submit", async event => {
      event.preventDefault();
      const items = selectedItems();
      if (!Object.keys(items).length) return showMessage("Selecciona al menos un producto para comprar.");
      if (!form.reportValidity()) return;
      const chosen = form.querySelector("[name=address_id]:checked");
      if (form.delivery_method.value === "delivery" && !chosen) {
        return showMessage("Agrega una dirección de entrega detallada para recibir tu pedido.");
      }
      button.disabled = true;
      button.textContent = "Procesando…";
      try {
        const response = await fetch("/api/compras", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({
            delivery_method: form.delivery_method.value,
            address_id: chosen ? Number(chosen.value) : null,
            contact_phone: form.contact_phone.value.trim() || null,
            contact_phone_country: form.contact_phone_country.value,
            contact_email: form.contact_email.value.trim() || null,
            notes: form.notes.value.trim() || null,
            items: Object.entries(items).map(([id, quantity]) => ({product_id: Number(id), quantity})),
          }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "No se pudo registrar el pedido.");
        // Solo salen del carrito los productos comprados; los desmarcados se quedan.
        const remaining = VF.cart();
        Object.keys(items).forEach(id => delete remaining[id]);
        await VF.setCart(remaining);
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
