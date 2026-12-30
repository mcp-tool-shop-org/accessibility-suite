# Contributing to Accessibility Suite

Thank you for contributing to `accessibility-suite`!

## Repository Layout

- `src/a11y-lint` — Python CLI output accessibility linter
- `src/a11y-ci` — Python CI policy gate for accessibility scorecards
- `src/a11y-assist` — Python low-vision-first CLI failure assistant
- `src/a11y-evidence-engine` — Node.js HTML scanner with prov-spec provenance
- `src/a11y-mcp-tools` — Node.js MCP server for evidence capture and diagnosis
- `fuzz/` & `tests/` — PythonAtheris fuzz harnesses and deterministic corpus/regression tests
- `site/` — Astro/Starlight documentation site

## Development Setup

### Python Packages & Fuzz Corpus

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
python -m pip install --require-hashes -r requirements/ci.txt
bash scripts/install_local_py.sh -e ./src/a11y-lint -e ./src/a11y-ci -e ./src/a11y-assist
```

Run Python tests and lint checks:

```bash
pytest -W error src/a11y-lint/tests
pytest -W error src/a11y-ci/tests
pytest -W error src/a11y-assist/tests
pytest -W error tests/test_fuzz_corpus.py
```

### Node.js Packages

```bash
npm --prefix src/a11y-evidence-engine ci && npm --prefix src/a11y-evidence-engine test
npm --prefix src/a11y-mcp-tools ci && npm --prefix src/a11y-mcp-tools test
```

### Full Suite & Atlas Verification

```bash
./scripts/verify.sh
npx --yes @dogfood-lab/atlas@1.28.0 check
```

## Pull Request Guidelines

1. Branch from `main` and keep PRs focused and well-tested.
2. Ensure all Python (`pytest -W error`), Node.js (`npm test`), handbook (`python scripts/verify_handbooks.py`), and `atlas check` gates pass.
3. Add deterministic regression tests (and corpus seeds in `fuzz/corpus/` when fixing parser/profile bugs).
4. Do not commit secrets, credentials, or untracked build artifacts.
5. For security vulnerabilities, follow [SECURITY.md](SECURITY.md) instead of opening a public issue or PR.

## Updating the shared HTML parser

Run `npm run update:parsers` from the repository root on Node.js 20.19 or later. Review both lockfiles together. For a major upgrade, update both package ranges first and check the minimum Node.js version. Run both Node test suites and submit one PR containing both updates. CI audits both packages on every change.
