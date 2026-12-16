// Página de favoritos.
(async () => {
  const grid = document.getElementById("fav-grid");
  const empty = document.getElementById("fav-empty");
  const ids = VF.favs();
  if (!ids.length) { empty.hidden = false; return; }
  const response = await fetch(`/api/tienda/productos?ids=${ids.join(",")}`);
  const products = await response.json();
  if (!products.length) { empty.hidden = false; return; }
  grid.innerHTML = products.map(p => `
    <article class="pcard${p.stock <= 0 ? " is-soldout" : ""}">
      <a class="pcard-media" href="/producto/${p.id}">
        <div class="pimg pimg-${p.id % 6}">${p.image_url ? `<img src="${VF.escapeHtml(p.image_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span>${VF.escapeHtml(p.name.charAt(0).toUpperCase())}</span>`}</div>
        ${p.has_offer ? `<span class="tag tag-hot">-${p.discount_percent}%</span>` : ""}
      </a>
      <button class="fav-btn on" type="button" data-fav="${p.id}" aria-label="Quitar de favoritos">♥</button>
      <div class="pcard-body">
        <a class="pcard-title" href="/producto/${p.id}">${VF.escapeHtml(p.name)}</a>
        <div class="pcard-price"><strong>${VF.currency(p.price)}</strong>${p.has_offer ? `<s>${VF.currency(p.sale_price)}</s>` : ""}</div>
        ${p.stock > 0 ? `<button class="btn btn-cart" type="button" data-add-cart="${p.id}" data-stock="${p.stock}">Agregar al carrito</button>` : `<button class="btn btn-cart" disabled>Sin stock</button>`}
      </div>
    </article>`).join("");
  grid.addEventListener("click", event => {
    const fav = event.target.closest("[data-fav]");
    if (fav) setTimeout(() => { fav.closest(".pcard").remove(); if (!grid.children.length) empty.hidden = false; }, 0);
  });
})();
