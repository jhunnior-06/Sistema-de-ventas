from app.web import category_options
from tests.conftest import create_product


def test_category_options_merge_existing_and_suggested():
    options = category_options(["Ropa", "tecnología"])
    assert "Ropa" in options and "Mascotas" in options
    # Sin duplicar por mayúsculas: se respeta la forma ya usada en el catálogo.
    assert "tecnología" in options and "Tecnología" not in options
    assert options == sorted(options, key=str.casefold)


def test_product_form_lists_category_choices(admin):
    create_product(admin, category="Perfumes")
    html = admin.get("/productos").text
    assert 'data-combo="category-list"' in html
    for name in ("Perfumes", "Tecnología", "Hogar"):
        assert f'<option value="{name}">' in html
