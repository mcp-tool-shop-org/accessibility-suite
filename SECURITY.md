# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| 1.0.x   | Yes       |
| < 1.0   | No        |

## Reporting a Vulnerability

**Preferred:** Open a [private Security Advisory](https://github.com/mcp-tool-shop-org/accessibility-suite/security/advisories/new) on GitHub.

**Alternative:** Email `64996768+mcp-tool-shop@users.noreply.github.com`

Please do **not** open a public GitHub issue for security vulnerabilities.

Please include:
- Description of the vulnerability
- Steps to reproduce
- Affected component(s) and version(s)
- Potential impact

**Response and Disclosure SLAs:**
- **Acknowledgment:** within 48 hours of initial report
- **Assessment:** within 7 days
- **Fix / Remediation & Coordinated Disclosure:** within 90 days of initial private report (faster timelines negotiable for actively exploited issues)

## Scope

`accessibility-suite` is a monorepo containing six accessibility tools (`a11y-lint`, `a11y-ci`, `a11y-assist`, `a11y-evidence-engine`, `a11y-mcp-tools`, and `a11y-demo-site`):
- **Data accessed:** Reads HTML files, CLI output, and scorecard JSON for accessibility analysis. Captures DOM snapshots and generates evidence bundles.
- **Data NOT accessed:** No network requests. No telemetry. No user data storage. No credentials or tokens.
- **Permissions required:** Read access to target files. Write access for evidence/artifact output directories.
