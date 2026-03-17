#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Missing .venv. Create it first with: python3 -m venv .venv" >&2
  exit 1
fi

source ".venv/bin/activate"

if ! python -c "import oci, pandas, streamlit" >/dev/null 2>&1; then
  echo "Missing Python dependencies in .venv." >&2
  echo "Install them with: .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

python -m oci_tenancy_explorer.auth

exec streamlit run app.py "$@"
