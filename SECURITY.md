# Security Policy

## Supported versions

| Version | Supported |
|---------|-----------|
| 0.3.x (PyPI `prismmanifest`) | Yes |
| &lt; 0.3.0 | No |

## Reporting a vulnerability

**Do not open a public GitHub issue for security vulnerabilities.**

Please report privately via one of:

1. **GitHub Security Advisories** — [Report a vulnerability](https://github.com/insightitsGit/PrismManifest/security/advisories/new) on this repository
2. Email the maintainers through the GitHub org contact on [insightitsGit](https://github.com/insightitsGit) if advisory filing is unavailable

Include:

- Affected package version / commit
- Reproduction steps (PoC welcome; no exploit against third-party systems)
- Impact (e.g. false ACCEPT, signature bypass, replay, key leakage)

We aim to acknowledge within **72 hours** and ship a fix or mitigation for confirmed issues in a timely patch release.

## Scope notes

- The **security boundary** is `enforce_group3_boundary` / gRPC / C++ FlatBuffer enforce / `prismmanifest_c` — not `@parameter_gated` alone.
- Local key dirs (`.keys`, `.hsm`, `.kms`), `.env`, and review tokens must never be committed.
- PrismManifest is an **execution trust gate**, not a general prompt-injection firewall.
