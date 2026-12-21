# Maintaining model prices and compatibility

## Review prices

Run `$session-cost recheck prices` for a read-only comparison. Ask for `$session-cost update prices` to apply verified changes. For manual changes, edit the installed `prices.json` for private rates or the source copy for a public contribution. The default installation directory is `~/.codex/skills/session-cost`.

1. Start with the exact recorded ID. Check the [gateway mapping](GATEWAYS.md) before changing a rate. A catalog can contain aliases that differ from the ID actually recorded.
2. Verify [OpenAI Standard pricing](https://developers.openai.com/api/docs/pricing), the model page and [cache rules](https://developers.openai.com/api/docs/guides/prompt-caching). Check the AWS model card for each Bedrock model separately. Use the public source URLs in the price table as starting points. Never send private model IDs, gateway URLs or rate cards to a search provider.
3. Compare short and long context, input, cache reads, supported write durations and output. Verify the threshold, region, service tier and effective date. A model name alone does not establish a contract or the price of an undisclosed fallback provider.
4. For a change with a confirmed effective date, append an entry to the existing history. Preserve earlier entries. If a change cannot be verified, leave it unpriced or flag the existing baseline as uncertain. Never derive another provider's rates from a presumed multiplier.
5. Set `checked` to the current UTC day only after verifying the full book. A partial review should leave it unchanged. `review_after_days` controls the reminder, initially 60 days. Restart the CLI provider after editing prices. The hook rereads prices on each run.

## Price format

Both price tables use USD per million tokens. A history is an array ordered by its inclusive `from` date in UTC. Only its first entry can use `null`, meaning that the baseline applies even to older records. If that would be misleading, supply a dated initial row. A call before the first known price stays unpriced. Intraday changes require a code change.

| Section | Fields in each short and long array |
|---|---|
| `models` | Fresh input, cache read, 30-minute write, 12-hour write, output |
| `bedrock` | Fresh input, cache read, 30-minute write, output |

The AWS website sometimes places cache writes before cache reads. Match the column labels. In `bedrock`, put each pair of arrays under `global` and `regional`. Confirm that the US geographic and in-region Standard rates agree before grouping them. Check the AWS model card for all three expected ID patterns, including Mantle. The route-specific arrays apply only to the supported commercial routes. If any assumption fails, add a route-specific rule and test before registering the ID.

The calculator uses long rates for the **whole request** only when input, including cached input, exceeds `above`. Price each request separately. Fresh input equals total input minus cache reads and writes. Sum the products of the four category counts and their prices, then divide by one million. [Reasoning tokens](https://developers.openai.com/api/docs/guides/reasoning) are already included in output. Higher effort can increase usage without changing the unit rate.

For example, 10,000 input tokens including 8,000 cache reads and 1,000 writes leave 1,000 fresh input tokens. With 1,000 output tokens at GPT-6.2 Sol Standard rates the calculation is `(1000 × 2 + 8000 × 0.10 + 1000 × 2.50 + 1000 × 10) / 1000000 = $0.0153`. A longer public cache-write lifetime changes only the write component. The optional 12-hour scenario does not change Bedrock calls.

## Add a model

Add its exact ID under `models`. Include the source, effective date, threshold and both rate arrays. Add a separate matching `bedrock` key only if its AWS identifiers and prices have been checked. `aws_ids` registers the documented prefixes from that table. For other routing patterns, extend `resolve` narrowly. Do not treat a matching suffix on an unknown provider as a known price.

Add independent expected values to the tests. Cover exact threshold, threshold plus one, cache reads and writes, dated prices and unknown aliases. Test the full calculator with a synthetic record from each new format. Preserve historical fixtures when a new rate becomes effective. Use a separate change when a new pricing dimension or billing unit needs code support.

## Keep examples reproducible

Regenerate the checked-in chart from the bundled synthetic example with `python3 -IB scripts/chart.py --example > .github/docs/assets/waterfall.svg`. Do not replace it with a personal session. The CLI capture uses synthetic requests in a disposable Codex home. The Desktop example is the actual Stop hook text from a test run with two replies and one compaction. It is not an app screenshot. If updating provider branding, review each linked asset license and update .github/docs/NOTICE.

## Verify a release

```sh
python3 -IB scripts/cost.py --check-prices scripts/prices.json
python3 -IB -m unittest discover -v
```

Run tests against unmodified release source. Custom local prices can differ from the public fixtures. Test a fresh installation and an upgrade from the previous release in a temporary Codex home. Check that private settings, custom prices and unrelated hooks survive. If a local rate history diverges from the distributed one, the upgrade keeps it. Compare the dates after upgrading and reconcile any conflicts explicitly.

After a Codex upgrade, confirm the [hook contract](https://learn.chatgpt.com/docs/hooks), [rollout fields](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/protocol.rs) and [CLI status line schema](https://github.com/openai/codex/blob/main/codex-rs/skills/src/assets/samples/create-statusline/references/statusline.d.ts). These interfaces can change. Prefer per-response usage. Exclude inherited records, avoid counting duplicate cumulative snapshots, and keep earlier spend when context is compacted. No raw transcripts belong in fixtures.
