# Contributing to Codex Session Cost

This is an independent project. Open issues and proposed changes here for the tracker. The upstream Codex repository has its own contribution policy.

## Reproduce the problem

Use the latest source and check [troubleshooting](docs/TROUBLESHOOTING.md) first. Search existing issues. For a pricing report, include a synthetic model ID, tokens, route, expected arithmetic and a public source. Do not include real session logs or credentials. Follow [SECURITY.md](SECURITY.md) for sensitive reports.

## Develop locally

Use Python 3.9 or newer on macOS or Linux. The runtime and tests use the standard library. From the repository root, run:

```sh
python3 -IB scripts/cost.py --check-prices scripts/prices.json
python3 -IB -m unittest discover -v
```

The tests use temporary profiles. Avoid running setup against your own profile during development. An isolated smoke test looks like this:

```sh
(
  export CODEX_HOME="$(mktemp -d)"
  python3 -IB scripts/setup.py --cli-only
  python3 -IB scripts/setup.py --upgrade --cli-only
  python3 -IB scripts/setup.py --uninstall
)
```

The temporary directory retains the backup. Inspect it before cleaning up. To check style with the optional Ruff developer tool, run `ruff check --config .github/ruff.toml .` and `ruff format --config .github/ruff.toml --check .`. Before sharing a commit, run `git diff --cached --check` and a local secret scan such as `gitleaks git --redact .`.

## What to include in a change

- Keep changes focused, with a concise commit message describing the behavior. Explain any visible trade-off in the pull request.
- For a new provider, add one representative synthetic ID, at least one similar ID that must stay unpriced, and a pricing test. Document the new format in [GATEWAYS.md](docs/GATEWAYS.md).
- For a rate change, follow [MAINTENANCE.md](docs/MAINTENANCE.md). Preserve old dates and cite independent sources. Do not change test expectations just to match a calculator result.
- For a UI change, test switching threads and unavailable data. If you include screenshots, use a synthetic project, strip embedded metadata, crop personal identifiers and add alt text. A screenshot is optional.
- Keep the collector offline, the hook nonblocking, and the CLI provider read-only. Avoid new runtime dependencies.

By contributing, you agree that your contributions are licensed under the project's [Apache License 2.0](../LICENSE). Keep applicable attribution in [NOTICE](docs/NOTICE).
