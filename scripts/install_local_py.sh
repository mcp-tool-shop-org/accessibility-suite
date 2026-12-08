#!/usr/bin/env bash
set -euo pipefail

# Install workspace-local Python packages without resolving or fetching external
# dependencies (dependencies + uv must already be installed via `pip install --require-hashes`).
if [ -n "${VIRTUAL_ENV:-}" ]; then
  uv pip install --no-deps --no-build-isolation "$@"
else
  uv pip install --system --no-deps --no-build-isolation "$@"
fi
