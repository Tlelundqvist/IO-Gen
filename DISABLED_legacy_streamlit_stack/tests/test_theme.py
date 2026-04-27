from __future__ import annotations

from theme import theme_css


def test_dark_theme_css_sets_dark_surfaces_and_light_text():
    css = theme_css("Mörkt")

    assert "#111827" in css
    assert "#f9fafb" in css
    assert "data-testid=\"stAppViewContainer\"" in css


def test_light_theme_css_is_empty():
    assert theme_css("Ljust") == ""
