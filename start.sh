#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR="${VENV_DIR:-$ROOT_DIR/.venv}"
REQUIREMENTS_FILE="${REQUIREMENTS_FILE:-$ROOT_DIR/requirements.txt}"
REQUIREMENTS_STAMP="$VENV_DIR/.requirements.sha256"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python interpreter not found: $PYTHON_BIN" >&2
  exit 1
fi

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  echo "Creating virtual environment in $VENV_DIR"
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

source "$VENV_DIR/bin/activate"

python -m pip install --upgrade pip setuptools wheel

requirements_hash() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$REQUIREMENTS_FILE" | awk '{print $1}'
    return
  fi
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$REQUIREMENTS_FILE" | awk '{print $1}'
    return
  fi
  python - <<'PY'
from hashlib import sha256
from pathlib import Path
print(sha256(Path("requirements.txt").read_bytes()).hexdigest())
PY
}

current_hash="$(requirements_hash)"
installed_hash=""
if [[ -f "$REQUIREMENTS_STAMP" ]]; then
  installed_hash="$(cat "$REQUIREMENTS_STAMP")"
fi

if [[ "$current_hash" != "$installed_hash" ]]; then
  echo "Installing Python dependencies from $REQUIREMENTS_FILE"
  python -m pip install -r "$REQUIREMENTS_FILE"
  printf '%s\n' "$current_hash" > "$REQUIREMENTS_STAMP"
elif ! python -c "import oci, openpyxl, pandas, reportlab, streamlit" >/dev/null 2>&1; then
  echo "Repairing missing Python dependencies"
  python -m pip install -r "$REQUIREMENTS_FILE"
  printf '%s\n' "$current_hash" > "$REQUIREMENTS_STAMP"
fi

python -m oci_tenancy_explorer.auth

exec streamlit run app.py "$@"
