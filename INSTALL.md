# Install or update Session Cost for Codex

Use a local Codex client on macOS or Linux and Python 3.9 or newer. Only the Python standard library is required. Never install with pip, sudo or an API key.

## Instructions for Codex

1. Use the source checkout supplied by the user. If it's missing, ask for the repository URL or a local source ZIP. Clone the specified repository into its own folder or extract the ZIP. Never guess the repository from its name or clone into the installation directory.
2. For updates, use a fresh download or a clean checkout fast-forwarded from the confirmed upstream. Preserve uncommitted changes. If Git has diverged, stop before changing that checkout and use a separate fresh copy. Do not run the update from the stale installed copy.
3. Inspect the code, Python version and existing installation. Work from the source folder containing `setup.py`. The destination is `skills/session-cost` inside `CODEX_HOME`, normally `~/.codex`. Run the regular installer once for both clients, or follow [Updating](#updating) if an installation exists.
4. Check the Desktop hook and [CLI registration](#cli-footer-setup) independently. Preserve existing flags and unrelated configuration. If a client is absent, finish the available parts and say what remains.
5. Verify the files and settings. Tell the user exactly what to review in Desktop and select in the CLI. Leave trust decisions to them. Never print credentials or private configuration.

## Install

Choose one installer command from the source folder.

| Where you want the estimate | Run once |
|---|---|
| Desktop or both clients | `python3 -IB setup.py` |
| CLI footer only | `python3 -IB setup.py --cli-only` |

**Desktop** · Restart Codex. Under **Settings → Hooks** or **Review hooks**, inspect and trust the **Session cost · local estimate** command. User-level Stop notices also appear in the CLI. The CLI-only installer leaves existing hooks untouched.

### CLI footer setup

Check `codex mcp get session-cost-footer` locally first. Keep an existing matching registration. Never overwrite an unrelated server. Register the provider only if it is missing. The two optional flags display the latest turn and latest main request's cache hit percentage.

```sh
codex mcp add session-cost-footer -- python3 -ISBu "${CODEX_HOME:-$HOME/.codex}/skills/session-cost/footer.py" --show-turn --show-cache
```

Restart the CLI and open **`/statusline` → Choose a status line provider → Session cost**.

> **What about Estimated Thread Cost?** Codex's [native field](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/tui/src/bottom_pane/status_line_setup.rs) requires eligible backend data and can be blank with a gateway key. A [custom provider](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/skills/src/assets/samples/create-statusline/SKILL.md) replaces the native renderer. It mirrors supported selections and puts cost on the right. Native styling, Git, PRs and task progress cannot be preserved. Choose **Default status line** to switch back.

## Verify the installation

Run the local check. A successful check exits silently.

```sh
skill="${CODEX_HOME:-$HOME/.codex}/skills/session-cost"
python3 -IB "$skill/cost.py" --check-prices "$skill/prices.json"
```

- **Desktop** — Verify one Stop handler points to the installed `cost.py --hook`. A CLI-only install might have none. To add it, run `python3 -IB setup.py` from the installed folder. Keep any disabled handler disabled for the user to review. Restart Desktop and review **Settings → Hooks**. A notice can be collapsed under warnings.
- **CLI** — Verify the named MCP command and its file path on the machine running the CLI. Restart it, open `/statusline` and select **Choose a status line provider → Session cost**. The first estimate appears once a request is recorded.
- **Both** — Try `$session-cost` in a local chat to request a breakdown. This manual request can itself consume tokens. The hook and footer do not request another model turn.

Report only checks actually performed. Avoid making a live inference request just to test installation.

![CLI example with session and turn cost and the cache hit percentage](assets/cli.png)

*CLI 0.179.0 with synthetic responses. The estimated $1.20 includes the latest turn's $0.38.*

## Reading the estimate

The [README diagram](assets/session-trace.svg) measures cumulative spend, not elapsed time. Purple subagent charges are included in their parent turns. The tracker can attribute worker costs to a specific turn only with an explicit link. Earlier retained calls still count after compaction or resume. Local estimates cannot account for every retry, hidden routing decision or negotiated discount. They do not represent subscription credits or enforce a budget.

## Export a chart

In a local Codex conversation, ask **`$session-cost chart`** to generate a [waterfall SVG](assets/waterfall.svg). It contains amounts and turn numbers, with no prompts, paths or model IDs. Long sessions group consecutive turns. See [chart options](TROUBLESHOOTING.md#chart-export).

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

## More help

[Gateways](GATEWAYS.md) · [Troubleshooting and rollback](TROUBLESHOOTING.md) · [Privacy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE) · [Attribution](NOTICE)
