// Caja (punto de venta).
(() => {
  const cart = new Map();
  const $ = id => document.getElementById(id);
  const currency = v => `S/ ${Number(v).toFixed(2)}`;
  const escapeHtml = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const productList = $("product-list"), cartItems = $("cart-items"), search = $("pos-search");
  const discountEl = $("discount"), receivedEl = $("received"), paymentEl = $("payment-method");
  const items = [...document.querySelectorAll(".pos-item")];
  const customerOptions = [...document.querySelectorAll("#customer-options option")];
  let activeCategory = "Todos";

  const subtotal = () => [...cart.values()].reduce((s, i) => s + i.price * i.quantity, 0);
  const total = () => Math.max(0, subtotal() - (Number(discountEl.value) || 0));

  function renderCart() {
    cartItems.innerHTML = cart.size ? [...cart.values()].map(i => `
      <div class="ticket-row">
        <div><b>${escapeHtml(i.name)}</b><small>${currency(i.price)} c/u</small></div>
        <div class="qty-picker small"><button data-action="minus" data-id="${i.id}" aria-label="Menos">−</button><span>${i.quantity}</span><button data-action="plus" data-id="${i.id}" aria-label="Más" ${i.quantity >= i.stock ? "disabled" : ""}>+</button></div>
        <b>${currency(i.price * i.quantity)}</b>
      </div>`).join("") : `<div class="ticket-empty"><svg class="ic" aria-hidden="true"><use href="/static/icons.svg?v=${document.querySelector('meta[name="vf-v"]')?.content || ""}#cart"></use></svg><p>Toca un producto para agregarlo</p></div>`;
    $("subtotal").textContent = currency(subtotal());
    $("total").textContent = currency(total());
    const received = Number(receivedEl.value) || 0;
    $("change").textContent = currency(Math.max(0, received - total()));
    $("cash-box").hidden = paymentEl.value !== "Efectivo";
    const units = [...cart.values()].reduce((s, i) => s + i.quantity, 0);
    $("pos-mobile-bar").hidden = !units;
    $("pos-bar-count").textContent = `${units} ${units === 1 ? "producto" : "productos"}`;
    $("pos-bar-total").textContent = currency(total());
  }

  function add(card) {
    const id = Number(card.dataset.id), current = cart.get(id);
    if (current && current.quantity >= current.stock) return message("No hay más stock de este producto.", true);
    cart.set(id, current ? {...current, quantity: current.quantity + 1} : {
      id, name: card.dataset.name, price: Number(card.dataset.price), stock: Number(card.dataset.stock), quantity: 1,
    });
    card.classList.add("pulse"); setTimeout(() => card.classList.remove("pulse"), 300);
    message("");
    renderCart();
  }

  function filter() {
    const term = search.value.trim().toLowerCase();
    items.forEach(card => {
      const text = `${card.dataset.name} ${card.dataset.code} ${card.dataset.category}`.toLowerCase();
      card.hidden = !(activeCategory === "Todos" || card.dataset.category === activeCategory) || (term && !text.includes(term));
    });
  }

  const categories = ["Todos", ...new Set(items.map(i => i.dataset.category))];
  $("pos-cats").innerHTML = categories.length > 2 ? categories.map(c => `<button type="button" class="chip${c === activeCategory ? " active" : ""}" data-cat="${escapeHtml(c)}">${escapeHtml(c)}</button>`).join("") : "";
  $("pos-cats").addEventListener("click", e => {
    const chip = e.target.closest("[data-cat]"); if (!chip) return;
    activeCategory = chip.dataset.cat;
    $("pos-cats").querySelectorAll(".chip").forEach(c => c.classList.toggle("active", c === chip));
    filter();
  });

  productList.addEventListener("click", e => { const card = e.target.closest(".pos-item"); if (card) add(card); });
  search.addEventListener("input", filter);
  search.addEventListener("keydown", e => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const term = search.value.trim().toLowerCase();
    const exact = items.find(c => c.dataset.code && c.dataset.code.toLowerCase() === term) || items.filter(c => !c.hidden).at(0);
    if (exact) { add(exact); search.value = ""; filter(); }
  });
  cartItems.addEventListener("click", e => {
    const b = e.target.closest("button[data-id]"); if (!b) return;
    const id = Number(b.dataset.id), item = cart.get(id);
    if (b.dataset.action === "minus") item.quantity === 1 ? cart.delete(id) : cart.set(id, {...item, quantity: item.quantity - 1});
    else if (item.quantity < item.stock) cart.set(id, {...item, quantity: item.quantity + 1});
    renderCart();
  });
  [discountEl, receivedEl].forEach(el => el.addEventListener("input", renderCart));
  paymentEl.addEventListener("change", renderCart);
  $("clear-cart").addEventListener("click", () => { cart.clear(); renderCart(); });

  $("confirm-sale").addEventListener("click", async () => {
    const button = $("confirm-sale");
    const discount = Number(discountEl.value) || 0;
    if (!cart.size) return message("Agrega al menos un producto.", true);
    if (discount > subtotal()) return message("El descuento no puede superar el subtotal.", true);
    const name = $("customer-name").value.trim();
    const match = customerOptions.find(o => o.value === name);
    button.disabled = true; button.textContent = "Registrando…";
    try {
      const response = await fetch("/api/ventas", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          customer_name: name || null, customer_id: match ? Number(match.dataset.id) : null,
          payment_method: paymentEl.value, discount,
          items: [...cart.values()].map(({id, quantity}) => ({product_id: id, quantity})),
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "No se pudo registrar la venta.");
      // Actualiza el stock mostrado sin recargar.
      for (const item of cart.values()) {
        const card = items.find(c => Number(c.dataset.id) === item.id);
        const stock = Number(card.dataset.stock) - item.quantity;
        card.dataset.stock = stock;
        card.querySelector("small").textContent = `${stock} en stock`;
        if (stock <= 0) card.remove();
      }
      cart.clear(); discountEl.value = "0"; receivedEl.value = ""; $("customer-name").value = "";
      renderCart();
      $("done-text").textContent = `${data.invoice_number} · ${currency(data.total)}`;
      $("done-receipt").href = `/comprobante/${data.id}`;
      $("sale-done").showModal();
    } catch (error) { message(error.message, true); }
    finally { button.disabled = false; button.textContent = "Cobrar"; }
  });

  function message(text, error = false) { const el = $("sale-message"); el.textContent = text; el.className = `form-msg ${error ? "error" : "success"}`; }
  renderCart();
})();
