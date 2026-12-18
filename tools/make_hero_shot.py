"""Remake docs/shots/hero_confidence.png, the screenshot on the front page.

    QT_QPA_PLATFORM=offscreen python -m tools.make_hero_shot

The front page carries one picture of the application, and a picture of the application
goes out of date whenever the application changes how it looks - the first version of
this image was cream and the theme is now dim, which is what this script exists for.
It uses the three public files in `testdata/` and the panel template beside the
screenshots, so it needs no data that is not in the repository.

The numbers in the README caption come from this script's own output: it prints the
weakest gate and its interval, so the caption can be corrected rather than guessed at
when the picture is remade.
"""
import glob
import os
import sys

from PySide6 import QtCore, QtWidgets

from cytolux import theme
from cytolux.app import MainWindow

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA = os.path.join(REPO, "testdata")
SHOTS = os.path.join(REPO, "docs", "shots")
TEMPLATE = os.path.join(SHOTS, "CAR_T_panel_template.fgt")
OUT = os.path.join(SHOTS, "hero_confidence.png")

# Deliberately not the default 200. The point of the picture is the panel, and the
# interval it shows is stable to the second decimal long before 200 re-gatings.
REPS = 60


def main():
    app = QtWidgets.QApplication(sys.argv)
    # Applying a template ends in a modal "Applied N gates" box, which with no one at
    # the keyboard is a script that never returns.
    QtWidgets.QMessageBox.information = staticmethod(lambda *a, **k: None)
    QtWidgets.QMessageBox.question = staticmethod(
        lambda *a, **k: QtWidgets.QMessageBox.Yes)
    theme.apply(app)
    w = MainWindow()
    w.resize(1740, 940)
    w.show()

    files = sorted(glob.glob(os.path.join(DATA, "*.fcs")))
    if not files:
        raise SystemExit("no FCS files in %s" % DATA)
    w._load_files(files)
    w.apply_template_file(TEMPLATE)
    w.sample_list.setCurrentRow(0)
    w.flush_sample_change()
    w._select_pop("/Cells/Single cells/Live")
    w.refresh()

    w.show_confidence()
    panel = w._conf_panel
    panel.reps.setValue(REPS)
    panel.run()
    # Wide enough for the last two columns. The panel's own answer - which gate is the
    # weakest and what limits it - is in the two columns a default width cuts off.
    w.resizeDocks([w._conf_dock], [540], QtCore.Qt.Horizontal)
    for _ in range(6):
        app.processEvents()

    w.grab().save(OUT)
    print("wrote", OUT)
    print(w.cur_sample.name)
    print(panel.note.text().replace("<b>", "").replace("</b>", ""))


if __name__ == "__main__":
    main()
