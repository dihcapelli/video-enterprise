#!/usr/bin/env bash
# Studio 16-bit - lancador para Linux/macOS. Cria .venv na primeira execucao.
set -e
cd "$(dirname "$0")"
PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info>=(3,11) else 1)'; then PY="$c"; break; fi
done
[ -z "$PY" ] && { echo "Instale o Python 3.11+ (https://www.python.org/downloads/)"; exit 1; }
[ -x .venv/bin/python ] || "$PY" -m venv .venv
if ! cmp -s requirements.txt .venv/requirements.installed; then
  echo "Instalando dependencias (somente na primeira vez)..."
  .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
  cp requirements.txt .venv/requirements.installed
fi
exec .venv/bin/python run.py --open "$@"
