#!/bin/bash
# Start Cytolux. Arguments: a .fgw workspace or a folder of FCS files (optional).
#
# The interpreter is looked up rather than hardcoded. This script used to name one
# conda environment, which stopped existing, and the app then refused to start with
# nothing but "No such file or directory" to go on. Set CYTOLUX_PYTHON to override.
set -euo pipefail
export PYTHONNOUSERSITE=1

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for PY in \
    "${CYTOLUX_PYTHON:-}" \
    "$HOME/miniconda3/envs/flowgate/bin/python" \
    "$HOME/venvs/cytolux/bin/python" \
    "$HOME/.venvs/cytolux/bin/python" \
    "$HERE/.venv/bin/python" \
    "$(command -v python3 || true)"
do
    [[ -n "$PY" && -x "$PY" ]] || continue
    if "$PY" -c "import PySide6, pyqtgraph, flowkit" >/dev/null 2>&1; then
        cd "$HERE" && exec "$PY" -m cytolux "$@"
    fi
done

cat >&2 <<EOF
Cytolux: no Python found with its dependencies installed.

  python3 -m venv "\$HOME/venvs/cytolux"
  "\$HOME/venvs/cytolux/bin/pip" install -e "$HERE"

Then run this script again, or set CYTOLUX_PYTHON to an interpreter that has them.
EOF
exit 1
