# Changelog

## Unreleased

- Show the latest turn separately from the session total and export an anonymous SVG waterfall. Include worker charges in turns only when ownership is recorded.

- Estimate costs for a single local Codex conversation and its linked workers from recorded token usage.
- Display a running amount in a custom CLI status line or a Desktop Stop hook. Optionally show the latest main request's cache hit percentage in the CLI.
- Break estimates down by model, input, cache reads and writes, and output. Keep earlier recorded calls when resuming or compacting.
- Include separate global and regional Bedrock rates for 11 models, local aliases and date-based overrides.
- Check saved model catalogs offline and flag incomplete or unavailable prices.
- Install, upgrade and remove the integration using the Python standard library.
