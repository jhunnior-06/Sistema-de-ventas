"""Ficha del producto al estilo Amazon/AliExpress.

El vendedor llena campos ordenados (marca, modelo, puntos clave, especificaciones,
qué incluye, garantía) y la tienda los muestra en bloques: "Acerca de este
artículo", tabla de especificaciones y "Qué incluye". Los productos antiguos que
solo tienen una descripción larga se ordenan solos: las viñetas pasan a puntos
clave y la línea "Incluye: ..." a "Qué incluye".
"""
import json
import re
from dataclasses import dataclass, field

MAX_SPECS = 30
MAX_LINES = 15
SPEC_KEY_LEN = 60
SPEC_VALUE_LEN = 200
LINE_LEN = 300

BULLET_RE = re.compile(r"^\s*(?:[•●▪◦·\-*–—✓✔✅►▶➤→]|\d+[.)])\s*")
INCLUDES_RE = re.compile(
    r"^\W*(?:incluye|qu[ée] incluye|contenido(?: de la caja| del paquete)?|en la caja)\s*:\s*(.*)$",
    re.IGNORECASE,
)
# Símbolos/emojis al inicio de una línea ("✨ Características principales:").
LEADING_SYMBOLS_RE = re.compile(r"^[^\w¿¡(\"'«]+", re.UNICODE)


@dataclass
class Highlight:
    """Punto clave; ``title`` es lo que va antes de ":" (se muestra en negrita)."""

    text: str
    title: str = ""

    def as_dict(self) -> dict:
        return {"title": self.title, "text": self.text}


@dataclass
class ProductDetails:
    intro: str = ""
    highlights: list[Highlight] = field(default_factory=list)
    specs: list[tuple[str, str]] = field(default_factory=list)
    in_box: list[str] = field(default_factory=list)
    warranty: str = ""

    def as_dict(self) -> dict:
        return {
            "intro": self.intro,
            "highlights": [h.as_dict() for h in self.highlights],
            "specs": [list(s) for s in self.specs],
            "in_box": self.in_box,
            "warranty": self.warranty,
        }


def clean_lines(value: str | None, limit: int = MAX_LINES) -> list[str]:
    """Una entrada por línea, sin viñetas ni líneas vacías."""
    lines = []
    for raw in (value or "").splitlines():
        line = BULLET_RE.sub("", raw).strip()[:LINE_LEN]
        if line:
            lines.append(line)
    return lines[:limit]


def lines_text(value: str | None) -> str | None:
    lines = clean_lines(value)
    return "\n".join(lines) or None


def specs_json(keys: list[str], values: list[str]) -> str | None:
    """Especificaciones clave-valor del formulario como JSON (se ignoran filas vacías)."""
    rows = []
    for key, value in zip(keys, values, strict=False):
        key, value = (key or "").strip()[:SPEC_KEY_LEN], (value or "").strip()[:SPEC_VALUE_LEN]
        if key and value:
            rows.append([key, value])
    return json.dumps(rows[:MAX_SPECS], ensure_ascii=False) if rows else None


def load_specs(value: str | None) -> list[tuple[str, str]]:
    try:
        rows = json.loads(value or "[]")
    except ValueError:
        return []
    return [(str(k), str(v)) for k, v in rows if k and v] if isinstance(rows, list) else []


def split_items(text: str) -> list[str]:
    """"Audífonos, cable de carga y manual" -> ["Audífonos", "Cable de carga", "Manual"]."""
    parts = re.split(r",|;|\s+y\s+|\s+e\s+", text.strip().rstrip("."))
    return [p.strip()[:1].upper() + p.strip()[1:] for p in parts if p.strip()]


def highlight(line: str) -> Highlight:
    title, sep, text = line.partition(":")
    if sep and text.strip() and 0 < len(title) <= 40:
        return Highlight(text=text.strip(), title=title.strip())
    return Highlight(text=line)


def parse_description(description: str | None) -> tuple[str, list[str], list[str]]:
    """Separa una descripción libre en (introducción, viñetas, qué incluye)."""
    intro, bullets, in_box = [], [], []
    for raw in (description or "").splitlines():
        line = raw.strip()
        if not line:
            if intro and intro[-1]:
                intro.append("")
            continue
        included = INCLUDES_RE.match(LEADING_SYMBOLS_RE.sub("", line))
        if included:
            in_box.extend(split_items(included.group(1)))
        elif BULLET_RE.match(line):
            bullets.append(BULLET_RE.sub("", line).strip())
        elif line.endswith(":"):
            continue  # Encabezado como "Características principales:".
        else:
            intro.append(line)
    return "\n".join(intro).strip(), bullets, in_box


def product_details(product) -> ProductDetails:
    intro, bullets, box = parse_description(product.description)
    lines = clean_lines(product.highlights) or bullets
    specs = []
    for label, value in (("Marca", product.brand), ("Modelo", product.model)):
        if value:
            specs.append((label, value))
    specs += load_specs(product.specs)
    return ProductDetails(
        intro=intro,
        highlights=[highlight(line) for line in lines[:MAX_LINES]],
        specs=specs,
        in_box=clean_lines(product.in_box) or box,
        warranty=(product.warranty or "").strip(),
    )
