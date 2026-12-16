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
