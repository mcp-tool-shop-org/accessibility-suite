# accessibility-suite: how it works

Mapped at 2026-12-08 from commit 1520aa0 by Atlas 1.28.0.

## What this is

18 parts, mostly Python (80 files), JavaScript (33), HTML (7), shell (3), CSS (2), TypeScript (2), Astro (1) and PowerShell (1). Work enters through 13 doors; the busiest is CI, which reaches 8 parts. It deploys a site to GitHub Pages. People run a11y, a11y-assist, a11y-ci, a11y-engine, a11y-lint, a11y-mcp and assist-run.

## What changed since 2026-12-05 (25d0744)

- fuzz now imports a11y-assist.
- fuzz now imports a11y-ci.
- fuzz now imports a11y-lint.
- And 3 more new imports between parts.
- CI's push trigger now also names `fuzz/**`, `requirements/**`, `scripts/**` and `tests/**`.
- CI now also runs scripts/install_local_py.sh, src/a11y-mcp-tools/test/server.test.js and tests/test_fuzz_corpus.py.
- CI now also checks fuzz/, src/a11y-assist/a11y_assist/profiles/text_utils.py and tests/.
- And 4 more changes to doors.
- fuzz/corpus/ is now read by fuzz/fuzz_common.py.
- requirements/ci.txt is now read by .github/workflows/ci.yml.
- requirements/fuzz.txt is now read by .github/workflows/fuzz.yml.
- And 5 more new writers and readers of places.
- fuzz is a new part, drawn from `fuzz/**`.
- requirements is a new part, drawn from `requirements/**`.
- tests is a new part, drawn from `tests/**`.
- 30 files added and 20 changed content, across 10 parts.

## What comes in

1. **CI.** On a pull request to main; on a push to main touching 17 paths; or by hand. Runs scripts/install_local_py.sh, scripts/verify_handbooks.py, src/a11y-ci/a11y_ci/cli.py and 42 more; checks fuzz/, src/a11y-assist/a11y_assist/profiles/text_utils.py and tests/.
2. **Deploy site to GitHub Pages.** On a push to main touching 2 paths; or by hand. Runs site/astro.config.mjs and site/src/.
3. **Fuzz.** By hand. Runs scripts/install_local_py.sh.
4. **Publish to npm.** By hand. Runs scripts/verify.sh.
5. **CodeQL.** On a pull request to main; on a push to main; on a schedule (`17 7 * * 1`), Monday at 07:17 UTC; or by hand. Runs no file this map can see.
6. **OpenSSF Scorecard.** On a `branch_protection_rule` event; on a schedule (`37 8 * * 5`), Friday at 08:37 UTC; or by hand. Runs no file this map can see.
7. **a11y** (a command people run). Runs src/a11y-mcp-tools/bin/cli.js.
8. **a11y-assist** (a command people run). Runs src/a11y-assist/a11y_assist/cli.py.
9. **a11y-ci** (a command people run). Runs src/a11y-ci/a11y_ci/cli.py.
10. **a11y-engine** (a command people run). Runs src/a11y-evidence-engine/bin/a11y-engine.js.
11. **a11y-lint** (a command people run). Runs src/a11y-lint/a11y_lint/cli.py.
12. **a11y-mcp** (a command people run). Runs src/a11y-mcp-tools/bin/server.js.
13. **assist-run** (a command people run). Runs src/a11y-assist/a11y_assist/cli.py.

## What happens through CI

1. The workflow runs src/a11y-ci/a11y_ci/cli.py and src/a11y-ci/tests/ in a11y-ci, src/a11y-lint/a11y_lint/cli.py and src/a11y-lint/tests/ in a11y-lint, scripts/install_local_py.sh and scripts/verify_handbooks.py in scripts, tests/test_fuzz_corpus.py in tests, src/a11y-assist/tests/ in a11y-assist, and 7 files in 2 more parts; it checks src/a11y-assist/a11y_assist/profiles/text_utils.py in a11y-assist, fuzz/ in fuzz and tests/ in tests.
2. When run by hand, it writes to docs/baselines/a11y.scorecard.json.
3. It writes to src/a11y-ci/report.json, which is not tracked.

## Who reads the results

Only CI itself reads what it writes.

## The other doors

**Deploy site to GitHub Pages** runs site/astro.config.mjs and site/src/, and deploys the site.

**Fuzz** runs scripts/install_local_py.sh.

**Publish to npm** runs scripts/verify.sh.

**CodeQL** runs no file this map can see and scans code with CodeQL.

**OpenSSF Scorecard** runs no file this map can see and uploads a SARIF report to code scanning.

**a11y** (a command people run) runs src/a11y-mcp-tools/bin/cli.js.

**a11y-assist** (a command people run) runs src/a11y-assist/a11y_assist/cli.py.

**a11y-ci** (a command people run) runs src/a11y-ci/a11y_ci/cli.py.

**a11y-engine** (a command people run) runs src/a11y-evidence-engine/bin/a11y-engine.js.

**a11y-lint** (a command people run) runs src/a11y-lint/a11y_lint/cli.py.

**a11y-mcp** (a command people run) runs src/a11y-mcp-tools/bin/server.js.

**assist-run** (a command people run) runs src/a11y-assist/a11y_assist/cli.py.

## What breaks what

- **a11y-assist** is imported by 1 part (fuzz), and by 1 more only from tests; it sits on the path of 3 doors.
- **a11y-ci** is imported by 1 part (fuzz), and by 1 more only from tests; it sits on the path of 2 doors.
- **a11y-lint** is imported by 1 part (fuzz), and by 1 more only from tests; it sits on the path of 2 doors.
- **a11y-mcp-tools** is imported by no other part and sits on the path of 3 doors.
- **scripts** is imported by no other part and sits on the path of 3 doors.
- **a11y-evidence-engine** is imported by no other part and sits on the path of 2 doors.

tools holds only PowerShell files, which this map does not read, so what uses it cannot be seen.

## What tends to change together

No two source files changed together often enough to name.

Window: 180 days; a pair counts from 3 shared commits, since the window holds fewer than 30 qualifying commits.

## What no test touches

- **scripts** is imported by no test.

tools holds only PowerShell files, which this map does not read, so whether a test touches it cannot be seen.

## Written but never read

- **docs/baselines/a11y.scorecard.json** is written by .github/workflows/ci.yml and read by nothing else in this repository.

## Helpers that look duplicated

These are candidates from names and call order, not a judgement.

- **main** is exported by 3 parts (a11y-assist, a11y-ci and a11y-lint); with the same name in this many parts it is most likely a shared contract, not a copy.
- **render** is exported by src/a11y-ci/a11y_ci/render.py (a11y-ci) and src/a11y-lint/a11y_lint/render.py (a11y-lint); the two look alike.

## Generated, never hand-edited

- **docs/baselines/a11y.scorecard.json** is written by .github/workflows/ci.yml.

## Hand-authored

People write .github/, requirements/, the repository root and site/. Nothing in this repository writes to them. The data in .a11y_artifacts_test/, assets/, examples/ and pipelines/ is written by no code this map names.

## Where to start

.github/workflows/ci.yml → src/a11y-ci/a11y_ci/cli.py → src/a11y-ci/a11y_ci/gate.py → src/a11y-ci/a11y_ci/scorecard.py → src/a11y-ci/a11y_ci/severity.py

Read those in order to follow one pull request end to end.

## What this map cannot see

- 4 imports could not be resolved: `tests/test_fuzz_corpus.py` imports `fuzz_a11y_assist`, which is no module on its import path and no declared dependency; `tests/test_fuzz_corpus.py` imports `fuzz_a11y_ci`, which is no module on its import path and no declared dependency; `tests/test_fuzz_corpus.py` imports `fuzz_a11y_lint`, which is no module on its import path and no declared dependency; and 1 more.
- 4 reads use paths built at run time and are not named here.
- 1 write goes to places this repository does not track, so it is not listed as generated.
- 19 writes and 28 reads go to a path their caller passes, not to this repository.
- 1 write and 1 read go to the home directory (.a11y-assist/), not to this repository.
- 1 read goes to the directory the command is run in (spec/) or a path its caller passes, not to this repository.
- 1 read goes to the directory the command is run in (spec/), not to this repository.
- Statistics confidence is low: fewer than 30 qualifying commits in the window, and fewer than 25 source files reach 10 revisions.

Regenerate with `npx --yes @dogfood-lab/atlas map`.
