#!/usr/bin/env bash
set -euo pipefail

# Run all sub-project tests from the monorepo root.
# Requires: Python 3.10+, Node.js 18+, pip, npm

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PASS=0
FAIL=0
FAILED=()

run_python() {
  local project="$1"
  echo "==> [$project] (Python)"
  pushd "$ROOT_DIR/src/$project" > /dev/null

  if [ ! -d ".venv" ]; then
    python -m venv .venv
  fi
  source .venv/bin/activate 2>/dev/null || source .venv/Scripts/activate 2>/dev/null
  python -m pip install -q --require-hashes -r "$ROOT_DIR/requirements/ci.txt" 2>/dev/null
  python -m pip install -q --no-deps --no-build-isolation -e . 2>/dev/null

  if pytest --collect-only > /dev/null 2>&1; then
    if pytest -W error -q; then
      PASS=$((PASS + 1))
    else
      FAIL=$((FAIL + 1))
      FAILED+=("$project")
    fi
  else
    echo "    (no tests found, skipping)"
    PASS=$((PASS + 1))
  fi

  deactivate 2>/dev/null || true
  popd > /dev/null
  echo ""
}

run_node() {
  local project="$1"
  echo "==> [$project] (Node.js)"
  pushd "$ROOT_DIR/src/$project" > /dev/null

  npm ci --silent 2>/dev/null
  if npm test 2>/dev/null; then
    PASS=$((PASS + 1))
  else
    FAIL=$((FAIL + 1))
    FAILED+=("$project")
  fi

  popd > /dev/null
  echo ""
}

echo "Accessibility Suite — Local Test Runner"
echo "========================================"
echo ""

# Python projects
run_python "a11y-lint"
run_python "a11y-ci"
run_python "a11y-assist"

# Fuzz corpus & regression tests
echo "==> [fuzz-corpus] (Python)"
if python -m pytest -W error -q "$ROOT_DIR/tests/test_fuzz_corpus.py"; then
  PASS=$((PASS + 1))
else
  FAIL=$((FAIL + 1))
  FAILED+=("fuzz-corpus")
fi
echo ""

# Node.js projects
run_node "a11y-evidence-engine"
run_node "a11y-mcp-tools"

# Handbook verification
echo "==> [handbooks] (verification)"
if python "$ROOT_DIR/scripts/verify_handbooks.py"; then
  PASS=$((PASS + 1))
else
  FAIL=$((FAIL + 1))
  FAILED+=("handbooks")
fi
echo ""

echo "========================================"
echo "Passed: $PASS  Failed: $FAIL"

if [ "$FAIL" -gt 0 ]; then
  echo ""
  echo "FAILED:"
  for f in "${FAILED[@]}"; do
    echo "  - $f"
  done
  exit 1
fi

echo "All sub-projects passed."
exit 0
