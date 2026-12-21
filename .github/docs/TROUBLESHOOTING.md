# Troubleshooting

Start with the symptom below. Run commands from the installed skill directory unless a step names the source checkout.

```sh
cd "${CODEX_HOME:-$HOME/.codex}/skills/session-cost"
python3 -IB cost.py --check-prices prices.json
```

A successful price check exits silently. It checks structure and types. It cannot verify your contract or whether a rate is current.

## Desktop

### Nothing appears after a reply

1. Start a **local Codex** chat and let a turn finish. A stopped turn, a cloud task or an ordinary ChatGPT conversation may never emit a local Stop event.
2. Restart Desktop. Open **Settings → Hooks** or **Review hooks**. Verify the command points to the installed `cost.py --hook`, then approve it if you trust that copy. Managed policies can restrict hooks.
3. Expand the completed hook event. Desktop may collapse the notice or display it as a warning. The hook cannot draw a permanent footer or change the assistant's message.
4. Try `$session-cost`. If the manual breakdown works, check the hook configuration. If you previously installed with `--cli-only`, run `python3 -IB setup.py` from the installed directory to enable it.
5. On macOS, run `python3 -IB setup.py --banner` for a notification as well. Restart and review any changed command. Check Notification Center and Focus. The estimate may appear on the lock screen.

### An automatic notice appears twice

Check for two copies of the handler in user, plugin or project hooks. The global Stop hook applies to the CLI too. For a footer without any Stop notices, run `python3 -IB setup.py --remove`. This also disables Desktop notices for that Codex home. Keep the CLI provider registered.

## CLI

### I see “Estimated Thread Cost” but no “Session cost”

The first is a [built-in field](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/tui/src/bottom_pane/status_line_setup.rs) that needs backend cost data. Open `/statusline` and scroll to the top. Select **Choose a status line provider → Session cost**. It is a separate provider.

If the entry is missing, check `codex --version` and `codex mcp get session-cost-footer` locally. The executable and path must exist on the machine running the CLI. Verify the [registration command](INSTALL.md#cli-footer-setup), restart the CLI, and check `/mcp` for startup errors. If the provider menu itself is missing, check whether `tui_extensions_statusline` is available and enabled in `codex features list`. Older clients and managed policies may hide it. Never post raw configuration or environment output.

### The footer lost my Git or PR information

A [custom provider](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/skills/src/assets/samples/create-statusline/SKILL.md) replaces the native renderer. It can mirror only some of your selections. Reconfigure built-in items under **Default status line**, save, then reselect **Session cost**. If you need all native items, choose **Default status line** and keep the Stop hook or use the manual skill. The native warning count is independent of the price.

### The footer shows “Cost pending” or a stale value

Complete a local turn and wait a few seconds. The provider reads the usage Codex has written. During idle periods a background worker's final calls can lag until the next refresh. Restart the CLI after changing code, prices or the Python interpreter. If you use a remote CLI, the skill and session files must be available on that host. A read error may require reselecting the provider.

## Prices and missing calls

| Symptom | Next step |
|---|---|
| No local thread ID | Invoke `$session-cost` from the relevant Codex chat. A separate terminal normally lacks `CODEX_THREAD_ID`. |
| No recorded usage | Check that local history is available and the app and CLI use the same `CODEX_HOME`. Private or ephemeral chats, unsupported schemas and missing token counters can prevent estimates. |
| Some or all calls are unpriced | Check exact logged names and aliases using the [gateway guide](GATEWAYS.md). An unknown price is never a free request. |
| Two dollar amounts | These are alternative totals for the same session. Confirm global or regional routing before pinning it. Never add them. |
| A model appears in the catalog but inference fails | The local checker tests rate coverage only. Ask the gateway owner about the upstream deployment, permissions and Responses API support. |
| Totals changed after resuming | The tracker rereads the retained log. Late worker writes and pricing edits can change an estimate. A new or forked thread has its own accounting boundary. |
| Totals disagree with billing | Compare one request at a time. Check route, model ID, cache reads and writes, long context, discounts, retries, service tier and missing worker logs. |
| A warning mentions counters or thread ownership | Codex logs can change format. The report flags uncertainty and excludes ambiguous inherited worker history. Check [maintenance](MAINTENANCE.md) before changing accounting rules. |
| A 60-day reminder keeps appearing | Request `$session-cost recheck prices`. A read-only review does not change the date. Request an update only after rates can be verified. |

## Update or restore a previous version

Run the [upgrade](INSTALL.md#updating) from the new source directory, never from a partial download. If Python moved, reinstall with the desired interpreter and review the command. A differing price history is kept as a local override. Do not delete the installed price file to fix a malformed edit. Save a copy outside the repository, correct the invalid row or restore a known-good backup and rerun the check.

To roll back, close Codex, preserve the current install outside the skills folder, and copy the **session-cost** folder from the backup printed by setup into the original skill path. Use the restored installer to register its hook if needed. Review the exact command before trusting it. Keep a compatible footer file if you restore a version that predates the CLI provider. Never restore an entire hooks file over unrelated changes.

## Reporting a bug

Include the app or CLI version, OS, Python version, an anonymized model ID shape and a tiny synthetic example. Describe what you expected. Do not attach real session files, messages, endpoints, account IDs, access tokens or unredacted screenshots. See the repository's security policy for private reports.

## Chart export

Ask `$session-cost chart` from the chat you want to measure. The skill combines `cost.py --by-turn` with `chart.py`. A normal shell outside Codex may lack the thread ID. To test the chart without a live session, run `python3 -IB chart.py --example > example.svg` from the installed directory, choosing a fresh filename.

- The chart groups consecutive turns into at most six steps. A separate grey step covers calls with no confirmed turn. Only explicit worker links affect individual turn bars. The session total already includes those workers.
- An older log without turn IDs can support a session estimate but no waterfall. Missing records or unpriced calls can make the chart a partial subtotal. A zero or unreconciled subtotal produces no chart.
- A gateway may hide its Bedrock route. Global is the default for ambiguous calls in the chart. Use `chart.py --regional` for the regional alternative. The two scenarios do not change explicit routes.
- The CLI shows the latest recorded turn, which can still be running. The Stop hook selects the turn being completed. A manually requested chart can include the beginning of its own turn.
- The SVG contains no prompts or IDs. Review dollar amounts and turn patterns before sharing. To use a different output filename, specify it in the request.
