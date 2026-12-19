// Direcciones: sugerencias de provincia/distrito (Lima y Callao) y punto en el mapa.
(() => {
  const data = JSON.parse(document.getElementById("address-data")?.textContent || "{}");

  function fill(list, values) {
    list.replaceChildren(...(values || []).map(value => Object.assign(document.createElement("option"), {value})));
  }

  document.querySelectorAll("[data-address-form]").forEach(form => {
    const department = form.querySelector("[data-department]");
    const province = form.querySelector("[data-province]");
    const provinceList = form.querySelector("[data-province-list]");
    const districtList = form.querySelector("[data-district-list]");
    const sync = () => {
      fill(provinceList, data.provinces?.[department.value]);
      // Lima Metropolitana (provincia Lima) y Callao tienen la lista de distritos.
      const key = department.value === "Callao" ? "Callao" : (province.value === "Lima" ? "Lima" : "");
      fill(districtList, data.districts?.[key]);
    };
    department.addEventListener("change", () => {
      if (department.value === "Callao") province.value = "Callao";
      sync();
    });
    province.addEventListener("input", sync);
    sync();

    const pick = form.querySelector("[data-map-pick]");
    const message = pick.querySelector("[data-map-msg]");
    const frame = pick.querySelector("iframe");
    pick.querySelector("[data-locate]").addEventListener("click", () => {
      if (!("geolocation" in navigator)) { message.textContent = "Tu navegador no permite obtener la ubicación."; return; }
      message.textContent = "Buscando tu ubicación…";
      navigator.geolocation.getCurrentPosition(position => {
        const lat = position.coords.latitude.toFixed(6);
        const lng = position.coords.longitude.toFixed(6);
        form.lat.value = lat;
        form.lng.value = lng;
        frame.src = `https://maps.google.com/maps?q=${lat},${lng}&z=17&output=embed`;
        frame.hidden = false;
        message.textContent = "Ubicación marcada. Revisa en el mapa que sea tu puerta.";
      }, error => {
        message.textContent = error.code === 1 ? "Permite el acceso a tu ubicación para marcarla." : "No pudimos obtener tu ubicación.";
      }, {enableHighAccuracy: true, timeout: 20000});
    });
  });
})();
