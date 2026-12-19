// Direcciones: desplegables en cascada País → Departamento → Provincia → Distrito
// (ubigeo del Perú) y punto en el mapa.
(() => {
  const OTHER = "__otro";
  const ubigeo = fetch("/static/data/ubigeo-peru.json").then(r => r.json()).catch(() => ({}));

  function options(select, placeholder, values, current) {
    const list = [new Option(placeholder, "")];
    for (const value of values) list.push(new Option(value, value, false, value === current));
    select.replaceChildren(...list);
    select.disabled = !values.length;
  }

  document.querySelectorAll("[data-address-form]").forEach(async form => {
    const department = form.querySelector("[data-department]");
    const province = form.querySelector("[data-province]");
    const district = form.querySelector("[data-district]");
    const other = form.querySelector("[data-district-other]");
    const data = await ubigeo;

    const fillDistricts = current => {
      const values = data[department.value]?.[province.value] || [];
      options(district, province.value ? "Elige el distrito" : "Primero elige la provincia", values, current);
      if (province.value) district.add(new Option("Mi distrito no aparece…", OTHER));
      // Un distrito guardado que no está en la lista se muestra como "otro".
      if (current && !values.includes(current)) {
        district.value = OTHER;
        other.querySelector("input").value = current;
      }
      syncOther();
    };
    const fillProvinces = (current, currentDistrict) => {
      const values = Object.keys(data[department.value] || {});
      options(province, department.value ? "Elige la provincia" : "Primero elige el departamento", values, current);
      if (values.length === 1 && !current) province.value = values[0];
      fillDistricts(currentDistrict);
    };
    const syncOther = () => {
      const isOther = district.value === OTHER;
      other.hidden = !isOther;
      other.querySelector("input").required = isOther;
    };

    department.addEventListener("change", () => fillProvinces("", ""));
    province.addEventListener("change", () => fillDistricts(""));
    district.addEventListener("change", syncOther);
    fillProvinces(province.dataset.value, district.dataset.value);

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
