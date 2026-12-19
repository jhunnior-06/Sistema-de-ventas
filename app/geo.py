"""Países de envío y teléfonos internacionales.

Perú usa el ubigeo (departamento → provincia → distrito en desplegables). Los demás
países usan los nombres de división que les corresponden (estado, ciudad, comuna...).
Los teléfonos se guardan con su código de país: "+51 987654321".
"""
import re
from dataclasses import dataclass

DEFAULT_COUNTRY = "PE"


@dataclass(frozen=True)
class Country:
    code: str          # ISO 3166-1 alfa-2
    name: str
    dial: str          # Código telefónico sin "+"
    min_digits: int    # Dígitos del número nacional (sin código de país)
    max_digits: int
    region: str        # Nombre de la 1.ª división (departamento, estado...)
    city: str          # 2.ª división (provincia, ciudad, municipio...)
    locality: str      # 3.ª división (distrito, comuna, colonia...); "" si no se usa
    postal: str = ""   # Etiqueta del código postal; "" si no se pide


COUNTRIES: dict[str, Country] = {c.code: c for c in (
    Country("PE", "Perú", "51", 9, 9, "Departamento", "Provincia", "Distrito"),
    Country("AR", "Argentina", "54", 10, 11, "Provincia", "Ciudad", "Barrio", "Código postal"),
    Country("BO", "Bolivia", "591", 8, 8, "Departamento", "Ciudad", "Zona"),
    Country("BR", "Brasil", "55", 10, 11, "Estado", "Ciudad", "Barrio", "CEP"),
    Country("CL", "Chile", "56", 9, 9, "Región", "Ciudad", "Comuna"),
    Country("CO", "Colombia", "57", 10, 10, "Departamento", "Municipio", "Barrio"),
    Country("CR", "Costa Rica", "506", 8, 8, "Provincia", "Cantón", "Distrito"),
    Country("EC", "Ecuador", "593", 9, 9, "Provincia", "Cantón", "Parroquia"),
    Country("ES", "España", "34", 9, 9, "Provincia", "Ciudad", "", "Código postal"),
    Country("US", "Estados Unidos", "1", 10, 10, "Estado", "Ciudad", "", "ZIP code"),
    Country("MX", "México", "52", 10, 10, "Estado", "Municipio", "Colonia", "Código postal"),
    Country("PA", "Panamá", "507", 7, 8, "Provincia", "Distrito", "Corregimiento"),
    Country("PY", "Paraguay", "595", 9, 9, "Departamento", "Ciudad", "Barrio"),
    Country("UY", "Uruguay", "598", 8, 9, "Departamento", "Ciudad", "Barrio", "Código postal"),
    Country("VE", "Venezuela", "58", 10, 10, "Estado", "Municipio", "Parroquia"),
)}
COUNTRY_BY_NAME = {c.name: c for c in COUNTRIES.values()}


def country_for(value: str | None) -> Country | None:
    """Acepta el código ISO o el nombre del país."""
    value = (value or "").strip()
    return COUNTRIES.get(value.upper()) or COUNTRY_BY_NAME.get(value)


def parse_phone(country_code: str | None, number: str | None, *, mobile: bool = True) -> str:
    """Valida un celular según su país y lo devuelve como "+51 987654321".

    Si el número ya trae "+código", se usa ese código. Lanza ValueError si no es válido.
    """
    raw = (number or "").strip()
    country = country_for(country_code or DEFAULT_COUNTRY) or COUNTRIES[DEFAULT_COUNTRY]
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        match = next((c for c in sorted(COUNTRIES.values(), key=lambda c: -len(c.dial))
                      if digits.startswith(c.dial)), None)
        if not match:
            raise ValueError("El código de país del celular no es válido.")
        country, digits = match, digits[len(match.dial):]
    if not digits:
        raise ValueError("Ingresa el número de celular.")
    if not country.min_digits <= len(digits) <= country.max_digits:
        size = (f"{country.min_digits}" if country.min_digits == country.max_digits
                else f"{country.min_digits} a {country.max_digits}")
        raise ValueError(f"El celular de {country.name} debe tener {size} dígitos (sin el +{country.dial}).")
    if mobile and country.code == "PE" and not digits.startswith("9"):
        raise ValueError("Los celulares del Perú empiezan con 9.")
    return f"+{country.dial} {digits}"


def split_phone(value: str | None) -> tuple[str, str]:
    """Separa "+51 987654321" en ("PE", "987654321") para mostrarlo en el formulario."""
    raw = (value or "").strip()
    if raw.startswith("+"):
        digits = re.sub(r"\D", "", raw)
        for country in sorted(COUNTRIES.values(), key=lambda c: -len(c.dial)):
            if digits.startswith(country.dial):
                return country.code, digits[len(country.dial):]
    return DEFAULT_COUNTRY, raw


def whatsapp_digits(value: str | None) -> str:
    """Número listo para wa.me (solo dígitos con código de país)."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 9 and digits.startswith("9"):  # Celular peruano guardado sin código.
        digits = "51" + digits
    return digits
