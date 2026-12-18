"""The dark instrument panel. A gating app is something you stare at for an afternoon,
and the thing that makes the afternoon feel long is a window where the chrome is
brighter than the data.

These tests hold four promises: the chrome is dark and consistent, the plot canvas is
the darkest surface in the window so the density plot is the brightest thing in it, text
holds its contrast against every surface it is drawn on, and none of it follows the data
out of the door - a figure you export is still ink on white paper, because a journal
does not want your interface colour in its figure.
"""
import pytest

pytest.importorskip("PySide6")

from PySide6 import QtGui

from cytolux import theme


@pytest.fixture(scope="module")
def app():
    from PySide6 import QtWidgets
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def rel_lum(hexcode):
    """Relative luminance, as WCAG defines it."""
    c = QtGui.QColor(hexcode)
    chans = []
    for v in (c.redF(), c.greenF(), c.blueF()):
        chans.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    r, g, b = chans
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    lo, hi = sorted((rel_lum(a), rel_lum(b)))
    return (hi + 0.05) / (lo + 0.05)


CHROME = ("PAPER", "PANEL", "CANVAS")


@pytest.mark.parametrize("name", CHROME)
def test_the_chrome_is_dark(name):
    v = getattr(theme, name)
    c = QtGui.QColor(v)
    assert c.isValid(), "%s = %r is not a colour" % (name, v)
    assert c.lightness() < 60, "%s (%s) is too light for a dark theme" % (name, v)


def test_the_canvas_is_the_darkest_surface_in_the_window():
    """The plot is the measurement. It gets the deepest well in the window, so the
    density image is the brightest object on screen rather than competing with the
    panels around it."""
    assert rel_lum(theme.CANVAS) < rel_lum(theme.PANEL) < rel_lum(theme.RAISED)
    assert rel_lum(theme.CANVAS) <= rel_lum(theme.PAPER)


def test_the_surfaces_are_one_family():
    """A panel a long way off its neighbour looks like a bug, not a design."""
    for name in CHROME + ("RAISED", "SUNKEN"):
        assert contrast(getattr(theme, name), theme.PAPER) < 2.0, \
            "%s does not belong with the rest of the chrome" % name


def test_exported_figures_stay_on_white_paper():
    assert QtGui.QColor(theme.FIGURE) == QtGui.QColor("#FFFFFF")


def test_ink_is_readable_on_every_surface():
    """WCAG asks 4.5:1 for body text. A dark theme is no excuse to lose contrast."""
    for bg in CHROME + ("RAISED", "SUNKEN", "SELECT"):
        assert contrast(theme.INK, getattr(theme, bg)) >= 4.5, \
            "ink on %s is too faint" % bg


def test_the_muted_tone_is_still_legible():
    """MUTED carries headers, the status bar and every hint in the window; it is quiet,
    not decorative. WCAG's 3:1 for large and secondary text is the floor."""
    for bg in ("PAPER", "PANEL"):
        assert contrast(theme.MUTED, getattr(theme, bg)) >= 3.0


def test_the_accent_reads_against_the_panels():
    assert contrast(theme.HILITE, theme.PANEL) >= 4.5


def test_disabled_text_is_dimmer_than_live_text_but_still_visible():
    assert rel_lum(theme.DISABLED) < rel_lum(theme.INK)
    assert contrast(theme.DISABLED, theme.PANEL) >= 2.0


# --- what is drawn on the canvas ----------------------------------------------------

def test_the_plot_has_a_colour_set_for_each_background():
    screen, figure = theme.plot_colors(False), theme.plot_colors(True)
    assert set(screen) == set(figure), "the two sets have drifted apart"
    assert screen != figure


def test_gate_outlines_are_visible_on_the_paper_they_are_drawn_on():
    """The bug this guards against ships silently: the screen palette draws gates in
    near-white, and an export that kept it would put white gates on white paper."""
    assert contrast(theme.plot_colors(False)["gate"], theme.CANVAS) >= 4.5
    assert contrast(theme.plot_colors(True)["gate"], theme.FIGURE) >= 4.5


def test_gate_labels_are_readable_on_their_own_backing():
    for figure in (False, True):
        c = theme.plot_colors(figure)
        bg = QtGui.QColor(*c["label_bg"][:3]).name()
        assert contrast(c["label_fg"], bg) >= 4.5, "label text on its fill, figure=%s" % figure


def test_the_axes_hold_up_against_the_canvas():
    assert contrast(theme.plot_colors(False)["axis"], theme.CANVAS) >= 3.0
    assert contrast(theme.plot_colors(True)["axis"], theme.FIGURE) >= 3.0


def test_the_colour_sets_are_copies():
    """Handing out the module's own dict would let one caller's tweak reach every plot."""
    c = theme.plot_colors()
    c["gate"] = "#123456"
    assert theme.plot_colors()["gate"] != "#123456"


def test_the_texture_tile_is_faint_and_repeatable(app):
    """Texture is meant to be felt, not seen. A loud tile shows its seams."""
    pm = theme.texture_pixmap()
    assert pm.width() == theme.TILE and pm.height() == theme.TILE
    img = pm.toImage()
    vals = [QtGui.QColor(img.pixel(x, y)).lightness()
            for x in range(0, theme.TILE, 4) for y in range(0, theme.TILE, 4)]
    assert max(vals) - min(vals) <= 14, "the noise is strong enough to see as speckle"
    again = theme.texture_pixmap().toImage()
    assert img == again, "the tile is random each call, so the window would shimmer"


def test_the_texture_is_built_from_the_window_colour(app):
    """It used to carry the cream value as three literals, so changing PAPER left the
    window painted in the old colour."""
    img = theme.texture_pixmap().toImage()
    mid = QtGui.QColor(img.pixel(theme.TILE // 2, theme.TILE // 2))
    want = QtGui.QColor(theme.PAPER)
    assert abs(mid.lightness() - want.lightness()) <= 6


def test_the_palette_paints_the_window_with_the_texture(app):
    pal = theme.palette()
    brush = pal.brush(QtGui.QPalette.Window)
    assert not brush.texture().isNull(), "the window is a flat fill, with no texture"
    assert pal.color(QtGui.QPalette.WindowText) == QtGui.QColor(theme.INK)


def test_the_palette_does_not_outline_every_widget_in_a_pale_box(app):
    """Fusion draws its bevels from Light/Mid/Dark, and the defaults are built for a
    light palette: left alone they put a near-white frame round every control."""
    pal = theme.palette()
    for role in (QtGui.QPalette.Light, QtGui.QPalette.Mid, QtGui.QPalette.Dark):
        assert pal.color(role).lightness() < QtGui.QColor(theme.INK).lightness()


def test_applying_the_theme_leaves_the_app_styled(app):
    before = app.styleSheet()
    try:
        theme.apply(app)
        assert "QToolBar" in app.styleSheet(), "the stylesheet never reached the app"
        assert app.palette().color(QtGui.QPalette.Base).isValid()
    finally:
        app.setStyleSheet(before)


def test_the_stylesheet_has_every_placeholder_filled():
    """One unformatted name and Qt silently drops the whole rule it appears in."""
    css = theme.stylesheet()
    for name in ("paper", "panel", "ink", "muted", "line", "select", "hilite",
                 "raised", "sunken", "disabled"):
        assert "{%s}" % name not in css, "%s was never substituted" % name
    assert "#" in css and "QToolBar" in css
