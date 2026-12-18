"""A dim instrument panel: the window recedes, the measurement is the bright thing.

Three rules sit behind the choices here.

The first is that the data should be the brightest thing on the screen. A cytometry
window is mostly chrome - tree, list, toolbars, table - and on a light theme all of
that chrome is brighter than the plot, so the eye is pulled away from the one region
that carries the measurement. Dark chrome inverts that: the density plot is the only
luminous object in the window, which is where attention belongs for an afternoon of
gating.

Dim, though, and not black. The first attempt at this went to near-black panels under
white text, and an hour of it is its own kind of tiring: maximum contrast everywhere
means the eye has nowhere to rest, and every edge in the window competes with the data
for attention. These are soft charcoals a few steps up from black, with off-white text
rather than white. Text still clears the 4.5:1 that WCAG asks for - there are tests -
but nothing in the chrome is louder than it needs to be.

The second is that the plot canvas is not decoration, it is the measurement. Texture
belongs on the window chrome, never behind the data: a faint mottle under a density
plot competes with the lowest contour and makes sparse events ambiguous, which is
exactly where the eye is already working hardest. So the canvas is flat.

The third is that none of this may follow the data out of the door. A figure exported
for publication goes on plain white with black ink, whatever the screen shows, because
that is what journals take - so everything drawn on the canvas takes its colour from
`plot_colors(figure)` rather than from a constant.
"""
import sys

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

PAPER = "#242931"        # window background: soft charcoal, not black
PANEL = "#2C323B"        # docks, toolbars, lists: one step up, so panels read as raised
CANVAS = "#1B1F26"       # the plot itself: a shade below the panels, a well for the data
FIGURE = "#FFFFFF"       # what an exported figure uses, whatever the screen shows
INK = "#D8DBE1"          # primary text: off-white, not white - white on dark glares
MUTED = "#98A1AD"
LINE = "#3A414C"         # borders and dividers
SELECT = "#3A5A7D"       # selected row: a blue that still carries INK comfortably
HILITE = "#7FB6E8"       # links, focus, the one accent

TILE = 64
TEXTURE_STRENGTH = 2.2   # peak RGB deviation; above about 4 it starts to look dirty


RAISED = "#353C47"       # hover, and the face of a control under the pointer
SUNKEN = "#20252D"       # the inside of a field, a step below its panel
DISABLED = "#707887"


def texture_pixmap(seed=11):
    """A small tile of very faint noise, for the window background.

    Deliberately weak. The point is to stop a large flat area reading as a blank screen,
    not to be noticed. Two units of RGB is under a tenth of the contrast step the eye
    resolves on a mid tone, so it registers as paper rather than as a pattern.
    """
    rng = np.random.default_rng(seed)
    base = np.array([QtGui.QColor(PAPER).red(), QtGui.QColor(PAPER).green(),
                     QtGui.QColor(PAPER).blue()], dtype=float)
    noise = rng.normal(0.0, TEXTURE_STRENGTH, size=(TILE, TILE, 1))
    grain = rng.normal(0.0, TEXTURE_STRENGTH * 0.4, size=(TILE, TILE, 3))
    arr = np.clip(base + noise + grain, 0, 255).astype(np.uint8)
    arr = np.ascontiguousarray(arr)
    img = QtGui.QImage(arr.data, TILE, TILE, 3 * TILE, QtGui.QImage.Format_RGB888)
    return QtGui.QPixmap.fromImage(img.copy())


def palette():
    p = QtGui.QPalette()
    ink, muted = QtGui.QColor(INK), QtGui.QColor(MUTED)
    p.setBrush(QtGui.QPalette.Window, QtGui.QBrush(texture_pixmap()))
    p.setColor(QtGui.QPalette.WindowText, ink)
    p.setColor(QtGui.QPalette.Base, QtGui.QColor(SUNKEN))
    p.setColor(QtGui.QPalette.AlternateBase, QtGui.QColor(PANEL))
    p.setColor(QtGui.QPalette.Text, ink)
    p.setColor(QtGui.QPalette.Button, QtGui.QColor(PANEL))
    p.setColor(QtGui.QPalette.ButtonText, ink)
    p.setColor(QtGui.QPalette.ToolTipBase, QtGui.QColor(PANEL))
    p.setColor(QtGui.QPalette.ToolTipText, ink)
    p.setColor(QtGui.QPalette.Highlight, QtGui.QColor(SELECT))
    p.setColor(QtGui.QPalette.HighlightedText, QtGui.QColor("#FFFFFF"))
    p.setColor(QtGui.QPalette.Link, QtGui.QColor(HILITE))
    p.setColor(QtGui.QPalette.LinkVisited, QtGui.QColor(HILITE))
    p.setColor(QtGui.QPalette.PlaceholderText, muted)
    # Fusion draws its own frames and bevels from these three, and on a dark palette
    # the defaults are lighter than the panels they outline, which puts a pale box
    # round every widget.
    p.setColor(QtGui.QPalette.Light, QtGui.QColor(RAISED))
    p.setColor(QtGui.QPalette.Mid, QtGui.QColor(MUTED))
    p.setColor(QtGui.QPalette.Dark, QtGui.QColor(LINE))
    p.setColor(QtGui.QPalette.Shadow, QtGui.QColor("#000000"))
    for role in (QtGui.QPalette.WindowText, QtGui.QPalette.Text, QtGui.QPalette.ButtonText):
        p.setColor(QtGui.QPalette.Disabled, role, QtGui.QColor(DISABLED))
    p.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.Highlight, QtGui.QColor(LINE))
    return p


# --------------------------------------------------------------- the plot surface
# Everything drawn inside a plot - gate outlines, drag handles, labels, axes, dots -
# has to work on two backgrounds: the dark canvas on screen, and plain white in an
# exported figure. Keeping both sets here, rather than as constants in plot.py, is
# what stops an export shipping white gate outlines on white paper.
SCREEN_PLOT = {
    "axis": "#929BA7",          # axis line and tick labels
    "ink": "#D8DBE1",           # anything written on the canvas
    "gate": "#E6EAF0",          # gate outlines: the brightest line in the window
    "gate_hover": "#FF8080",
    "readonly": "#808A97",
    "draw": "#FF8080",          # the rubber band while a gate is being drawn
    "contour": "#CED6E0",
    "handle_pen": "#FF8080",
    "handle_fill": (238, 242, 248, 235),
    "label_fg": "#E8EBF0",
    "label_bg": (27, 31, 38, 210),
    "dots": (150, 198, 240, 150),
    "curve": "#7FB6E8",         # histogram outline
    "curve_fill": (127, 182, 232, 70),
    "empty": CANVAS,            # a density bin with nothing in it
}

FIGURE_PLOT = {
    "axis": "#000000",
    "ink": "#111111",
    "gate": "#000000",
    "gate_hover": "#D01E1E",
    "readonly": "#5A5A5A",
    "draw": "#D01E1E",
    "contour": "#191919",
    "handle_pen": "#C02323",
    "handle_fill": (255, 255, 255, 235),
    "label_fg": "#000000",
    "label_bg": (255, 255, 255, 200),
    "dots": (30, 30, 30, 140),
    "curve": "#28287A",
    "curve_fill": (120, 140, 220, 120),
    "empty": FIGURE,
}


def plot_colors(figure=False):
    """Colours for things drawn on the plot canvas. `figure=True` is the export set."""
    return dict(FIGURE_PLOT if figure else SCREEN_PLOT)


STYLESHEET = """
QToolBar {{ background: {panel}; border: 0; border-bottom: 1px solid {line};
            padding: 3px; spacing: 2px; }}
QToolBar::separator {{ background: {line}; width: 1px; margin: 4px 6px; }}
QToolButton {{ border: 1px solid transparent; border-radius: 4px; padding: 4px 7px; }}
QToolButton:hover {{ background: {raised}; border-color: {line}; }}
QToolButton:pressed, QToolButton:checked {{ background: {select}; border-color: {hilite}; }}
QStatusBar {{ background: {panel}; border-top: 1px solid {line}; color: {muted}; }}
QStatusBar::item {{ border: 0; }}
QMenuBar {{ background: {panel}; border: 0; border-bottom: 1px solid {line}; }}
QMenuBar::item {{ padding: 5px 10px; background: transparent; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: {select}; color: #FFFFFF; }}
QMenu {{ background: {panel}; border: 1px solid {line}; padding: 4px; }}
QMenu::item {{ padding: 5px 22px 5px 20px; border-radius: 3px; }}
QMenu::separator {{ height: 1px; background: {line}; margin: 4px 8px; }}
QToolTip {{ background: {raised}; color: {ink}; border: 1px solid {line}; padding: 5px; }}
QDockWidget {{ color: {muted}; titlebar-close-icon: none; }}
QDockWidget::title {{ background: {panel}; padding: 6px 8px; border-bottom: 1px solid {line};
                      text-align: left; }}
QGroupBox {{ border: 1px solid {line}; border-radius: 4px; margin-top: 9px; padding-top: 7px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 9px; padding: 0 4px; color: {muted}; }}
QTreeWidget, QTreeView, QListWidget, QListView, QTableWidget, QTableView,
QLineEdit, QTextBrowser, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {sunken}; color: {ink}; border: 1px solid {line}; border-radius: 4px;
    selection-background-color: {select}; selection-color: #FFFFFF;
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ padding: 3px 6px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {hilite};
}}
QComboBox::drop-down {{ border: 0; width: 18px; }}
QComboBox QAbstractItemView {{ background: {panel}; border: 1px solid {line};
                               selection-background-color: {select}; }}
QTreeView::item, QListView::item {{ padding: 3px 2px; border-radius: 3px; }}
QTreeView::item:hover, QListView::item:hover {{ background: {raised}; }}
QHeaderView::section {{
    background: {panel}; color: {muted}; border: 0;
    border-right: 1px solid {line}; border-bottom: 1px solid {line}; padding: 5px 7px;
}}
QTableView {{ gridline-color: {line}; }}
QTableCornerButton::section {{ background: {panel}; border: 0; }}
QTabWidget::pane {{ border: 1px solid {line}; border-radius: 4px; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {muted}; padding: 7px 16px;
                border: 1px solid transparent; border-bottom: 0;
                border-top-left-radius: 4px; border-top-right-radius: 4px; }}
QTabBar::tab:hover {{ color: {ink}; }}
QTabBar::tab:selected {{ background: {panel}; color: {ink}; border-color: {line}; }}
QPushButton {{ background: {panel}; color: {ink}; border: 1px solid {line};
               border-radius: 4px; padding: 5px 13px; }}
QPushButton:hover {{ background: {raised}; border-color: {muted}; }}
QPushButton:pressed {{ background: {select}; }}
QPushButton:default {{ border-color: {hilite}; }}
QPushButton:disabled {{ color: {disabled}; border-color: {line}; }}
QCheckBox, QRadioButton, QLabel {{ color: {ink}; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 13px; height: 13px; border: 1px solid {muted}; border-radius: 3px;
    background: {sunken};
}}
QRadioButton::indicator {{ border-radius: 7px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: {hilite}; border-color: {hilite};
}}
QScrollBar:vertical {{ background: transparent; border: 0; width: 11px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; border: 0; height: 11px; margin: 0; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: {line}; border: 0; border-radius: 5px;
    min-height: 28px; min-width: 28px; margin: 1px;
}}
QScrollBar::handle:hover {{ background: {muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {paper}; }}
QSplitter::handle:hover {{ background: {hilite}; }}
QProgressBar {{ background: {sunken}; border: 1px solid {line}; border-radius: 4px;
                text-align: center; color: {ink}; }}
QProgressBar::chunk {{ background: {hilite}; border-radius: 3px; }}
"""


def stylesheet():
    return STYLESHEET.format(paper=PAPER, panel=PANEL, ink=INK, muted=MUTED,
                             line=LINE, select=SELECT, hilite=HILITE,
                             raised=RAISED, sunken=SUNKEN, disabled=DISABLED)


def apply(app):
    """Dress the whole application. Call once, before the main window is built.

    Fusion, explicitly, on every platform. Windows' own style draws most of its widgets
    from the operating system theme rather than from the palette, so a dark palette
    under it comes out as dark text on dark controls in places and light-on-light in
    others. Fusion draws everything from the palette, which is the only way this theme
    reaches all three platforms from one set of colours.
    """
    app.setStyle(QtWidgets.QStyleFactory.create("Fusion"))
    app.setPalette(palette())
    app.setStyleSheet(stylesheet())
    _watch_windows(app)


# DWMWA_USE_IMMERSIVE_DARK_MODE. 20 from Windows 10 1903 on; the same thing was 19 in
# 1809, and Microsoft renumbered it without saying so.
_DWM_DARK_MODE = (20, 19)


def dark_titlebar(widget):
    """Make a window's title bar match the theme. Windows only; a no-op elsewhere.

    The application palette stops at the client area. On Windows the frame and the
    caption bar are drawn by the desktop window manager from the system setting, so a
    machine set to light mode gave Cytolux a white title bar above a charcoal window -
    the one part of the window the theme could not reach, and the part at the top of it.
    Qt exposes no API for this, so it is DWM's own attribute set on the native handle.

    macOS needs nothing: it takes the caption from the window's background. Linux is
    the desktop's business and there is no portable way to ask.

    Returns True when the title bar was set, and False anywhere it was not - another
    platform, or a Windows build older than 10 1809, which simply has no dark caption.
    """
    if sys.platform != "win32":
        return False
    import ctypes
    if not widget.isWindow():
        return False
    hwnd = int(widget.winId())
    if not hwnd:
        return False
    for attr in _DWM_DARK_MODE:
        on = ctypes.c_int(1)
        try:
            failed = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd), ctypes.c_int(attr),
                ctypes.byref(on), ctypes.sizeof(on))
        except (AttributeError, OSError):
            return False
        if failed == 0:
            return True
    return False


class _WindowWatcher(QtCore.QObject):
    """Catch every window as it is first shown, and darken its title bar.

    Doing it in MainWindow would leave every dialog - the spillover matrix, the
    statistics builder, the help window - with a white caption bar in a dark
    application, and there are a dozen of them.
    """

    def eventFilter(self, obj, ev):
        if (ev.type() == QtCore.QEvent.Show and isinstance(obj, QtWidgets.QWidget)
                and obj.isWindow()):
            dark_titlebar(obj)
        return False


_watcher = None


def _watch_windows(app):
    global _watcher
    if sys.platform != "win32" or _watcher is not None:
        return
    _watcher = _WindowWatcher(app)
    app.installEventFilter(_watcher)


class FlowLayout(QtWidgets.QLayout):
    """Lay widgets out left to right and wrap to the next line when they run out.

    Qt ships no such layout. A plain QHBoxLayout of eight buttons reports a minimum
    width equal to all eight, and QMainWindow honours it: the Statistics tab alone
    held the central widget at 1362 px, so the window could not be made small enough
    for a 1366x768 laptop and a newly opened dock was squeezed to 99 px. Wrapping
    costs a little height instead, and every control stays visible and clickable,
    which a horizontal scrollbar under a button row does not manage.
    """

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self.setSpacing(spacing)

    # -- the five methods QLayout requires
    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def sizeHint(self):
        return self.minimumSize()

    # -- wrapping
    def expandingDirections(self):
        return QtCore.Qt.Orientations(QtCore.Qt.Orientation(0))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._lay(QtCore.QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._lay(rect, apply=True)

    def minimumSize(self):
        """One control wide. This is the whole point: the row stops dictating the
        window's minimum width, and wraps instead."""
        size = QtCore.QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QtCore.QSize(m.left() + m.right(), m.top() + m.bottom())

    def _lay(self, rect, apply):
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line = area.x(), area.y(), 0
        for it in self._items:
            w = it.sizeHint().width()
            h = it.sizeHint().height()
            if line and x + w > area.right() + 1:
                x = area.x()
                y += line + self.spacing()
                line = 0
            if apply:
                it.setGeometry(QtCore.QRect(QtCore.QPoint(x, y), it.sizeHint()))
            x += w + self.spacing()
            line = max(line, h)
        return y + line - rect.y() + m.bottom()


def control_row(layout):
    """Re-pack a row of controls so it cannot dictate the window's minimum width.

    A horizontal row is re-laid in a FlowLayout, which wraps. Anything else, such as
    the two-row grid above the gating plot, keeps its arrangement inside a scroll
    area, because wrapping would scramble the Y and X rows into one another.
    """
    if not isinstance(layout, QtWidgets.QHBoxLayout):
        inner = QtWidgets.QWidget()
        inner.setLayout(layout)
        area = QtWidgets.QScrollArea()
        area.setWidget(inner)
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        area.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        h = inner.sizeHint().height()
        area.setFixedHeight(h + area.horizontalScrollBar().sizeHint().height())
        area.setMinimumWidth(120)
        return area

    holder = QtWidgets.QWidget()
    flow = FlowLayout(holder)
    flow.setContentsMargins(0, 0, 0, 0)
    # Move the widgets across and drop the spacers: a stretch that pushed two buttons
    # to the right edge would otherwise push them off the first wrapped line.
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            flow.addWidget(w)
    holder.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Minimum)
    return holder
