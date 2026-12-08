#!/usr/bin/env bash
set -euo pipefail

# Install workspace-local Python packages without resolving or fetching external
# dependencies (dependencies must already be installed via `pip install --require-hashes`).
python -m pip install --no-deps --no-build-isolation "$@"
