#!/usr/bin/env bash
# Test the Portal integration for Home Assistant against a real Portal server.
# Needs uv. Arguments go to pytest.
set -euo pipefail
cd "$(dirname "$0")"

venv="${XDG_CACHE_HOME:-$HOME/.cache}/portal-ha-integration"
python="$venv/bin/python"
[ -x "$python" ] || uv venv --quiet --python 3.14 "$venv"
uv pip install --quiet --python "$python" -r requirements-test.txt
# The harness pins Home Assistant, but not the libraries that go with it.
ha="$("$python" -c 'import homeassistant, os; print(os.path.dirname(homeassistant.__file__))')"
uv pip install --quiet --python "$python" -r requirements-test.txt habluetooth \
  -c "$ha/package_constraints.txt"

export PYTHONDONTWRITEBYTECODE=1
exec "$python" -m pytest -p no:cacheprovider "$@"
