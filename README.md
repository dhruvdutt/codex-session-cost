# Codex Session Cost

See what a local Codex conversation costs as you work. Get an estimate in the **CLI footer**, a **Desktop notice** after each turn, or a **`$session-cost`** breakdown.

```text
GPT-6.2 Sol high · ~/project · 72% context left             ≈$1.84

Session ≈ $1.84 · includes $0.42 in subagents
```

*Illustrative output.* The tracker reads local usage records and a bundled price table. It handles model switches, recorded compaction calls, cache reads and writes, long prompts, and linked subagents. It needs no API key or network connection.

## Install

Use macOS or Linux, Python 3.9+ and an existing local Codex installation. No pip dependencies. Download and extract the source ZIP or clone the repository. Review the code, then run the commands from the folder containing `setup.py`.

### Desktop or both clients

```sh
python3 -IB setup.py
```

Restart Codex. Under **Settings → Hooks** or **Review hooks**, inspect and trust the **Session cost · local estimate** command. After a completed local turn, look for a hook event. Desktop may collapse it under warnings. There is no permanent Desktop footer. The user-level Stop hook also applies to the CLI.

### CLI footer

For CLI only, install the files without changing hooks. **Skip this first command if you already installed for Desktop.**

```sh
python3 -IB setup.py --cli-only
```

Register the local provider once.

```sh
codex mcp add session-cost-footer -- python3 -ISBu "${CODEX_HOME:-$HOME/.codex}/skills/session-cost/footer.py"
```

Restart the CLI. Select **`/statusline` → Choose a status line provider → Session cost**. To show the latest main request's cache hit percentage, append `--show-cache` after the file path when registering.

**Why a custom footer?** Codex's built-in [Estimated Thread Cost](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/tui/src/bottom_pane/status_line_setup.rs) needs backend data and may be absent with custom providers. In CLI 0.179.0 a [custom provider](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/skills/src/assets/samples/create-statusline/SKILL.md) replaces the native renderer. It mirrors supported items in order and places the estimate on the right. Native styling, Git and pull request fields, and task progress are unavailable. Switch back to **Default status line** at any time.

## Reading the estimate

Use `$session-cost` in a local chat for the main and worker totals. Ask for a breakdown to see fresh input, cache reads, cache writes and output. The hook and footer never start a model turn. A manual skill request can itself use tokens.

- Earlier recorded calls remain after `/compact` or resume. Deleted logs, unlinked workers and hidden retries can affect coverage.
- **Partial** means a gap was detected. **Unpriced** means no rate was found.
- **Two prices** are alternatives. [GPT-6.2 Sol on Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-6-2-sol.html) costs $2 per million fresh input tokens globally or $2.20 in-region and US geographic at short context. When the route is unclear, the tracker shows both. Never add them.

These are USD estimates. The invoice determines your charges. The tracker cannot calculate subscription credits, predict future spending or enforce budgets.

## Gateways

The [11-model rate table](prices.json) matches recorded IDs. No live gateway connection is required.

| Recorded ID | Pricing |
|---|---|
| OpenAI names preserved by LiteLLM, OpenRouter, Vercel AI Gateway, Cloudflare or Helicone | OpenAI Standard reference rates |
| Bedrock, directly or through a gateway | AWS global and regional rates |
| Azure deployments, Portkey, Databricks or private names | [Add a mapping or custom price](GATEWAYS.md#map-private-deployments) |

Use `$session-cost check catalog` to check saved IDs offline. See [gateway examples](GATEWAYS.md) for exact supported formats.

## Updating

Download the new source or pull updates in the original checkout. From that folder, run:

```sh
python3 -IB setup.py --upgrade
```

Restart Codex. The installer backs up changed installations, preserves hook preferences and aliases, and imports missing models. It appends dated rates to matching histories and keeps conflicting local prices. Review any changed hook. Add `--cli-only` to leave hook settings untouched.

Ask `$session-cost recheck prices` for a review or `$session-cost update prices` to apply verified changes. These requests can use the web. See [price maintenance](MAINTENANCE.md).

## Remove

If you registered the footer, select **Default status line** and run `codex mcp remove session-cost-footer`. Then run:

```sh
python3 -IB "${CODEX_HOME:-$HOME/.codex}/skills/session-cost/setup.py" --uninstall
```

Use `--remove` instead to remove only the hook. Restart Codex.

## Privacy

Session headers identify linked workers. The calculator reads matching logs without copying transcripts. Manual skill output can enter your chat. Keep private aliases in the installed price file, outside the repository.

[Troubleshooting](TROUBLESHOOTING.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · [Attribution](NOTICE)

An independent community project, unaffiliated with OpenAI, AWS or the gateway vendors.
