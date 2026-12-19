// Direcciones: desplegables en cascada País → Departamento → Provincia → Distrito
// (ubigeo del Perú) y punto en el mapa.
(() => {
  const OTHER = "__otro";
  const ubigeo = fetch(`/static/data/ubigeo-peru.json?v=${document.querySelector('meta[name="vf-v"]')?.content || ""}`).then(r => r.json()).catch(() => ({}));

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
    const country = form.querySelector("[data-country]");
    const peru = form.querySelector("[data-peru]");
    const abroad = form.querySelector("[data-abroad]");
    const phoneCountry = form.querySelector("[data-phone-country]");
    // Primero el país: Perú usa el ubigeo; otros países, sus propias divisiones.
    const syncCountry = (fromUser) => {
      const option = country.selectedOptions[0];
      const isPeru = country.value === "PE";
      peru.hidden = !isPeru;
      abroad.hidden = isPeru;
      peru.querySelectorAll("select, input").forEach(el => { el.disabled = !isPeru || (el.matches("[data-province], [data-district]") && el.options.length <= 1); });
      abroad.querySelectorAll("input").forEach(el => { el.disabled = isPeru; });
      abroad.querySelector("[data-label-region]").textContent = option.dataset.region;
      abroad.querySelector("[data-label-city]").textContent = option.dataset.city;
      abroad.querySelector("[data-label-locality]").textContent = option.dataset.locality;
      abroad.querySelector("[data-locality-field]").hidden = !option.dataset.locality;
      abroad.querySelector("[data-label-postal]").textContent = option.dataset.postal || "Código postal";
      // El código del celular sigue al país elegido (se puede cambiar).
      if (fromUser && phoneCountry) phoneCountry.value = country.value;
    };
    country.addEventListener("change", () => syncCountry(true));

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
    syncCountry(false);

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
