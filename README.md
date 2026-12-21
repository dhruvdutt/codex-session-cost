# Session Cost for Codex

**Track estimated spend by turn, session and subagent** in Codex CLI and Desktop.

[Install](#install) · [Gateways](#gateways) · [Export a chart](#export-a-chart) · [Update](#updating) · [Troubleshoot](TROUBLESHOOTING.md)

![Illustrative four-turn waterfall. The main chat costs $1.42 and subagents add $0.42 for a total of $1.84.](assets/waterfall.svg)

The tracker reads local usage records and a bundled price table. **No API key, network connection or pip packages required.** These are estimates. Your provider determines the actual charge.

## Where it appears

### CLI footer

![Codex CLI showing $1.20 for the session, $0.38 for the current turn and 90% cache hits.](assets/cli.png)

*Codex CLI 0.179.0 with synthetic responses. The last request reused 90% of its input. The turn cost is included in the session total.*

### Desktop notice

A Stop hook reports the total after a completed local turn. Desktop can collapse it under warnings. Example output from the Desktop backend with synthetic usage:

> **Session ≈ $0.36 · turn ≈ $0.12**

Use **`$session-cost`** for a breakdown of fresh input, cache reads, writes, output and linked workers. A manual request can itself use tokens. Neither the footer nor the hook starts another model turn.

## Install

Use Python 3.9+ on macOS or Linux with an existing local Codex installation. Download and extract the source ZIP or clone the repository. Review the code and open a terminal in the folder containing `setup.py`.

| Where you want the estimate | Run once |
|---|---|
| Desktop or both clients | `python3 -IB setup.py` |
| CLI footer only | `python3 -IB setup.py --cli-only` |

**Desktop** · Restart Codex. Under **Settings → Hooks** or **Review hooks**, inspect and trust the **Session cost · local estimate** command. User-level Stop notices also appear in the CLI. The CLI-only installer leaves existing hooks untouched.

### CLI footer setup

Register the provider once. The two optional flags display the latest turn and latest main request's cache hit percentage.

```sh
codex mcp add session-cost-footer -- python3 -ISBu "${CODEX_HOME:-$HOME/.codex}/skills/session-cost/footer.py" --show-turn --show-cache
```

Restart the CLI and open **`/statusline` → Choose a status line provider → Session cost**.

> **What about Estimated Thread Cost?** Codex's [native field](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/tui/src/bottom_pane/status_line_setup.rs) requires eligible backend data and can be blank with a gateway key. A [custom provider](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/skills/src/assets/samples/create-statusline/SKILL.md) replaces the native renderer. It mirrors supported selections and puts cost on the right. Native styling, Git, PRs and task progress cannot be preserved. Choose **Default status line** to switch back.

## Gateways

![Model names from LiteLLM, OpenRouter, Amazon Bedrock, Azure OpenAI and Vercel AI Gateway are matched locally to a route and price table.](assets/gateways.png)

The [price table](prices.json) covers 11 GPT models. Compatibility depends on the recorded model ID. The tracker never connects to your gateway.

| Recorded format | Pricing |
|---|---|
| OpenAI names preserved by LiteLLM, OpenRouter, Vercel AI Gateway, Cloudflare® or Helicone | OpenAI Standard reference rates |
| Amazon Bedrock, directly or through a gateway | AWS global and regional rates |
| Azure deployments, Portkey, Databricks or private names | [Map an alias or add a custom rate](GATEWAYS.md#map-private-deployments) |

**Two prices?** [Bedrock GPT-6.2 Sol](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-6-2-sol.html) lists $2 per million fresh input tokens globally and $2.20 in-region or US geographic at short context. If a gateway hides the route, you see both alternatives. Never add them.

[Check model coverage and configure a gateway →](GATEWAYS.md)

## Export a chart

In a local Codex conversation, ask **`$session-cost chart`** to generate an SVG like the example above. It contains amounts and turn numbers, with no prompts, paths or model IDs. Long sessions group consecutive turns. See [chart options](TROUBLESHOOTING.md#chart-export).

- Earlier recorded calls remain after `/compact` and resume. Unlinked costs stay outside individual turns.
- **Partial** flags a coverage gap. **Unpriced** means the tracker lacks a rate. Hidden retries, discounts or missing logs can change the bill.
- The tracker cannot calculate plan credits, predict the next charge or enforce spending limits.

## Updating

Download the new source or update your original checkout. Run the following from the new source folder, then restart Codex.

```sh
python3 -IB setup.py --upgrade
```

The installer backs up changed installations, preserves hook preferences and aliases, imports missing models and appends dated rates to matching histories. Conflicting local prices stay in place. Review any changed hook. Add `--cli-only` to leave hook settings untouched.

Use `$session-cost recheck prices` for a review and `$session-cost update prices` to apply verified changes. These requests can use the web. See [price maintenance](MAINTENANCE.md).

## Remove

If you registered the footer, select **Default status line** and run `codex mcp remove session-cost-footer`. Then run:

```sh
python3 -IB "${CODEX_HOME:-$HOME/.codex}/skills/session-cost/setup.py" --uninstall
```

Use `--remove` instead to remove only the hook. Restart Codex.

## Privacy

The tracker checks local session headers to find workers and reads matching logs without copying transcripts. Manual skill output can enter the chat. Keep private aliases in the installed price file, outside the repository.

[Troubleshooting](TROUBLESHOOTING.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · [Attribution](NOTICE)

Independent community project. Product names and marks identify their respective providers and do not imply endorsement.
