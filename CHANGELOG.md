# Changelog

Versions follow `cytolux/__init__.py`. v0.3.1 onwards have GitHub releases; the
earlier versions are tagged `flowgate-0.1` and `flowgate-0.2` at the commits that
introduced them, and were never packaged.

## Unreleased

- Each curve on the overlay is marked at its median, which is what makes a stack of
  curves answer the question it was drawn to answer: the marks line up into a staircase
  when a population is drifting and into a column when it is not. Comparing peak
  positions by eye across eight curves is guesswork - the eye goes to the tallest
  curve, not to the one that moved.
- The overlay's colours are picked for a dark canvas and stay distinct to the
  twenty-fourth curve. Scaling a colour towards a luminance and then clamping had made
  the grey base and its own dark variant come out identical.
- A linear axis is no longer crowded with labels. Flooring the logarithm can land a
  decade low, and with only 1, 2 and 5 to try, the spacing loop would fall out having
  changed nothing: a histogram counting to 330 was labelled every 10, thirty-four
  numbers stacked up the side of the plot.
- A dim theme throughout, so the plot is the brightest thing in the window rather than
  the dimmest. Soft charcoals and off-white text rather than black and white: maximum
  contrast everywhere is its own kind of tiring, and every hard edge in the chrome
  competes with the data for attention. Text still clears 4.5:1, with tests. Exported
  figures are unaffected: they are still ink on white, and the whole plot is repainted
  in the figure palette before the exporter sees it.
- Cytolux says which library is missing when Qt will not. Qt 6.5 made libxcb-cursor a
  hard dependency of its X11 plugin and most Linux desktops do not ship it; without it
  Qt aborts with "Could not load the Qt platform plugin xcb ... Reinstalling the
  application may fix this problem", which names neither the library nor the package,
  and reinstalling does not fix it. A clean checkout with a clean virtual environment
  and a green test suite still would not open a window. The library is now checked at
  startup and at install time, with the package name for each distribution, and the
  AppImage carries it: the build step that installs the Qt libraries used to run after
  PyInstaller, so what shipped was missing the very library the bundle needed. The
  Linux binary is now started against a real X display in CI, because the offscreen
  smoke test never loads the plugin and stayed green through a release whose AppImage
  could not open a window at all.
- A gate imported from FlowJo lands where FlowJo puts it on an axis that starts below
  zero. FlowJo writes `minRange` on a linear axis and sets it negative whenever the
  sample has events below zero, which on compensated scatter is most of the time, and a
  gate's coordinates are written against that axis. Reading only `maxRange` shifted every
  gate on the axis by the offset: one workspace had FSC-A on [-15799.7, 1048576], 1.5% of
  the axis, and 1.5% of a scatter gate is a few hundred cells.
- A population FlowJo has not calculated is left out of the comparison rather than
  counted as -1. The sentinel was being read as a number, which manufactured differences
  of tens of thousands of events out of nowhere - enough to bury the real ones.
- A narrow gate can be clicked. Reported from the bench: with a gate drawn around the
  singlet diagonal on FSC-H against FSC-A, nothing inside it responded. pyqtgraph makes
  each edge of a polygon a child item that claims the mouse within four pixels of the
  line and answers a click by inserting a vertex, and a singlet gate is two long edges a
  few pixels apart, so the edges were the whole interior. Double-clicking into the
  population did nothing, right-clicking raised no menu, dragging did not move the gate,
  and every click added two vertices that were saved into the workspace - four clicks
  took a four-vertex gate to twelve. An edge is now part of the gate; Alt+click its edge
  to add a vertex on purpose.
- A gate too thin to pass `width > 0.005` of the x axis used to vanish with no message,
  while a flat swipe produced a gate of zero area that was saved and matched no events.
  The threshold is now four device pixels on each axis the gate has, and a refusal says
  why in the status bar.
- A drawing tool suspends the gates already on the plot, so a gate can be drawn over one
  that is already there instead of dragging it about.
- Drag handles shrink with the gate, so four of them no longer bury a gate twenty pixels
  across along with the events it was drawn around.
- A two-vertex polygon and an ellipse with a collapsed axis enclose nothing. The polygon
  had been given 66 events out of 1000 by ray casting across the line segment, and the
  ellipse divided by zero.
- `cytolux.sh` and `install.sh` find an interpreter that has the dependencies rather
  than naming one conda environment that had stopped existing, which left the
  application unable to start with only "No such file or directory" to go on.
  `CYTOLUX_PYTHON` overrides.
- First tests that send mouse events. Everything in the suite had called the handlers
  directly, which proves the handlers work and says nothing about which item a click
  reaches - which is what was broken.

## 0.3.2, 2026-11-26

- MIT licence, CITATION.cff, and a screenshot of the Confidence panel at the top of
  the README.
- The combined confidence interval is clamped to 0 to 100%. A 99.64% singlet gate
  had shown "98.11 to 101.16".
- CI uploads installers only for `v*` tags and installs against `constraints.txt`.
  Every untagged build from 2026-11-18 on had failed at the upload step after the
  account's artifact quota filled.
- Branch and pull-request workflow, `CONTRIBUTING.md`, a pre-push hook that refuses
  direct pushes to `master`, and this file.
- The three builds behave the same on Windows, macOS and Linux: macOS Delete and
  Backspace, settings isolated from test runs, a window that fits a small laptop.
  The Ask panel toggle no longer depends on the display granting focus.
- Three public-domain FCS files in `testdata/`, from the axi-cel cohort of Good et al.,
  Nature Medicine 2022, so a fresh clone has data to open.

## 0.3.1, 2026-11-14

- The binaries report their own version. The 0.3.0 build introduced itself as
  0.2.0 because the number was kept in two files; `cytolux/__init__.py` is now the
  only one.

## 0.3.0, 2026-11-14 (untagged)

- Renamed from FlowGate to Cytolux.
- Installers for Windows (Inno Setup), macOS (DMG, Apple silicon) and Linux
  (AppImage, built on Ubuntu 22.04 for older glibc), each smoke-tested in CI.
- Confidence intervals on every gated frequency (Ctrl+U), a confidence panel, and a
  sweep that ranks the weakest gates in a workspace.
- Overlays of several samples on one plot; draggable quadrants; contours that skip
  sparse noise; MFI from a gate in two clicks; publication export of plots.
- Undo and redo, a sample filter, a tooltip on every control, offline help search.
- Packaged with `pyproject.toml`, a pytest suite, and CI on all three platforms.

## 0.2, 2026-10-09 (FlowGate)

- Statistics builder, sample annotations, Excel export, gating templates, the
  step-by-step guide.
- FlowJo gates imported on FlowJo's own display axes; panel chart tool.
- Gate edits apply to the current sample only, as in FlowJo (2026-10-17).

## 0.1, 2026-10-09 (FlowGate)

- Desktop viewer and gating app for FCS 2.0, 3.0 and 3.1.
