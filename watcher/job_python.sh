#!/bin/bash
# A venv for this job. macOS system Python is 3.9, and the Polymarket
# client needs 3.11 or newer, so the Mac uses Homebrew Python 3.12.
# Pass "client" to install the pinned Polymarket package too.

set -euo pipefail

want_client="${1:-}"
venv="${RUNNER_TEMP:-/tmp}/ice-venv"

if [ "$(uname -s)" = "Darwin" ]; then
  export HOMEBREW_NO_AUTO_UPDATE=1
  export HOMEBREW_NO_ENV_HINTS=1
  export NONINTERACTIVE=1
  export PATH="/opt/homebrew/bin:${PATH}"
  if [ -n "${GITHUB_PATH:-}" ]; then
    echo "/opt/homebrew/bin" >> "$GITHUB_PATH"
  fi
  py="/opt/homebrew/opt/python@3.12/bin/python3.12"
  if [ ! -x "$py" ]; then
    brew install python@3.12
  fi
  if ! command -v gh >/dev/null 2>&1; then
    brew install gh
  fi
else
  py="$(command -v python3)"
fi

rm -rf "$venv"
"$py" -m venv "$venv"
"$venv/bin/python" -m pip install --upgrade pip
"$venv/bin/python" -m pip install -r watcher/requirements.txt
if [ "$want_client" = "client" ]; then
  "$venv/bin/python" -m pip install -r bot/requirements.txt
fi
if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$venv/bin" >> "$GITHUB_PATH"
fi
