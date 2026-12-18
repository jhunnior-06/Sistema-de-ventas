// Efecto 3D del catálogo: las tarjetas se inclinan siguiendo el cursor o el dedo,
// y en la página de producto la foto se puede girar arrastrándola.
// Solo usa transformaciones CSS (sin librerías) y se desactiva con "reducir movimiento".
(() => {
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  if (reduceMotion.matches) return;

  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

  // Pinta la inclinación de un elemento en el siguiente cuadro (como mucho una vez por cuadro).
  function painter(el) {
    let frame = 0, state = null;
    return next => {
      state = next;
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        if (!state) {
          el.classList.remove("is-tilting");
          ["--rx", "--ry", "--gx", "--gy"].forEach(name => el.style.removeProperty(name));
          return;
        }
        el.classList.add("is-tilting");
        el.style.setProperty("--rx", `${state.rx.toFixed(2)}deg`);
        el.style.setProperty("--ry", `${state.ry.toFixed(2)}deg`);
        el.style.setProperty("--gx", `${(state.px * 100).toFixed(1)}%`);
        el.style.setProperty("--gy", `${(state.py * 100).toFixed(1)}%`);
      });
    };
  }

  // Posición del puntero dentro del elemento, de 0 a 1 en cada eje.
  function pointerPosition(el, event) {
    const box = el.getBoundingClientRect();
    return {
      px: clamp((event.clientX - box.left) / box.width, 0, 1),
      py: clamp((event.clientY - box.top) / box.height, 0, 1),
    };
  }

  // --- Tarjetas del catálogo (delegado: sirve también para las que se crean con JS) ---
  const MAX_CARD_TILT = 10;
  const cardPainters = new WeakMap();
  const paintCard = card => {
    if (!cardPainters.has(card)) cardPainters.set(card, painter(card));
    return cardPainters.get(card);
  };

  document.addEventListener("pointermove", event => {
    const card = event.target.closest?.(".pcard");
    if (!card) return;
    const {px, py} = pointerPosition(card, event);
    paintCard(card)({rx: (0.5 - py) * MAX_CARD_TILT * 2, ry: (px - 0.5) * MAX_CARD_TILT * 2, px, py});
  }, {passive: true});

  const releaseCard = event => {
    const card = event.target.closest?.(".pcard");
    if (card && !card.contains(event.relatedTarget)) paintCard(card)(null);
  };
  document.addEventListener("pointerout", releaseCard, {passive: true});
  document.addEventListener("pointercancel", releaseCard, {passive: true});
  // En pantallas táctiles la tarjeta vuelve a su sitio al soltar el dedo.
  document.addEventListener("pointerup", event => {
    if (event.pointerType !== "mouse") releaseCard({target: event.target, relatedTarget: null});
  }, {passive: true});

  // Entrada en 3D: las tarjetas giran suavemente hacia su sitio al aparecer en pantalla.
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("in-view");
        observer.unobserve(entry.target);
      });
    }, {rootMargin: "0px 0px -8% 0px"});
    const watch = root => root.querySelectorAll?.(".pcard:not(.in-view)").forEach(card => {
      card.classList.add("enter-3d");
      observer.observe(card);
    });
    watch(document);
    new MutationObserver(records => records.forEach(record => record.addedNodes.forEach(node => {
      if (node.nodeType !== 1) return;
      if (node.matches(".pcard")) { node.classList.add("enter-3d"); observer.observe(node); }
      watch(node);
    }))).observe(document.body, {childList: true, subtree: true});
  }

  // --- Visor 3D de la página de producto: arrastrar para girar la foto ---
  document.querySelectorAll("[data-viewer-3d]").forEach(stage => {
    const MAX_X = 18, MAX_Y = 28;
    const paint = painter(stage);
    let drag = null, idle = true;

    const show = (rx, ry, px = 0.5 - ry / (MAX_Y * 2), py = 0.5 + rx / (MAX_X * 2)) => paint({rx, ry, px, py});

    stage.addEventListener("pointerdown", event => {
      if (event.button > 0) return;
      idle = false;
      stage.classList.add("is-dragging");
      stage.setPointerCapture(event.pointerId);
      const rx = parseFloat(stage.style.getPropertyValue("--rx")) || 0;
      const ry = parseFloat(stage.style.getPropertyValue("--ry")) || 0;
      drag = {x: event.clientX, y: event.clientY, rx, ry};
    });

    stage.addEventListener("pointermove", event => {
      if (drag) {
        const box = stage.getBoundingClientRect();
        const ry = clamp(drag.ry + ((event.clientX - drag.x) / box.width) * MAX_Y * 2.4, -MAX_Y, MAX_Y);
        const rx = clamp(drag.rx - ((event.clientY - drag.y) / box.height) * MAX_X * 2.4, -MAX_X, MAX_X);
        show(rx, ry);
      } else if (event.pointerType === "mouse") {
        idle = false;
        const {px, py} = pointerPosition(stage, event);
        paint({rx: (0.5 - py) * MAX_X, ry: (px - 0.5) * MAX_Y * 0.7, px, py});
      }
    });

    const release = () => {
      drag = null;
      stage.classList.remove("is-dragging");
      paint(null);
      idle = true;
    };
    stage.addEventListener("pointerup", release);
    stage.addEventListener("pointercancel", release);
    stage.addEventListener("pointerleave", event => { if (!drag && event.pointerType === "mouse") release(); });

    // Con el teclado: flechas para girar, Escape para volver al frente.
    stage.addEventListener("keydown", event => {
      const step = {ArrowLeft: [0, -8], ArrowRight: [0, 8], ArrowUp: [6, 0], ArrowDown: [-6, 0]}[event.key];
      if (event.key === "Escape") { release(); return; }
      if (!step) return;
      event.preventDefault();
      idle = false;
      const rx = clamp((parseFloat(stage.style.getPropertyValue("--rx")) || 0) + step[0], -MAX_X, MAX_X);
      const ry = clamp((parseFloat(stage.style.getPropertyValue("--ry")) || 0) + step[1], -MAX_Y, MAX_Y);
      show(rx, ry);
    });
    stage.addEventListener("blur", () => { if (!drag) release(); });

    // Mientras nadie la toca, la foto se balancea despacio para que se note que es 3D.
    stage.classList.toggle("is-idle", idle);
    const observeIdle = () => stage.classList.toggle("is-idle", idle && !stage.classList.contains("is-tilting"));
    stage.addEventListener("transitionend", observeIdle);
    ["pointerdown", "pointermove", "keydown"].forEach(type => stage.addEventListener(type, () => stage.classList.remove("is-idle")));
    ["pointerup", "pointercancel", "pointerleave", "blur"].forEach(type => stage.addEventListener(type, () => setTimeout(observeIdle, 450)));
  });
})();
