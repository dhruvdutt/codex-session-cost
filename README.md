# Session Cost for Codex

See estimated costs for each turn and its subagents in the **CLI footer** or after each **Desktop** reply.

![Example cost trace. Four turns total $1.84. The $0.20 and $0.22 subagent costs are included in turns 2 and 3.](assets/session-trace.svg)

*Purple amounts are included in the blue turn totals.* [See the CLI screenshot](assets/cli.png)

## Install or update

Copy this into a local Codex chat on macOS or Linux.

```text
Install or update Session Cost for Codex from
https://github.com/dhruvdutt/codex-session-cost

Update an existing checkout safely or clone the repo. Follow INSTALL.md
for Desktop and CLI. Check Python, preserve my settings and custom
prices, and verify the installation. Tell me what to approve in Desktop
and what to select in /statusline.
```

Ask `$session-cost` for a breakdown. [Setup guide](INSTALL.md) · [Troubleshooting](TROUBLESHOOTING.md)

## Gateways

![LiteLLM, OpenRouter, Amazon Bedrock, Azure OpenAI and Vercel AI Gateway. See supported model formats and custom mappings.](assets/gateways.png)

[Supported models and custom gateways](GATEWAYS.md)

## Privacy

The tracker calculates estimates locally. It sends no logs or keys anywhere. If you ask Codex for a breakdown, the results become part of that chat. [Privacy details](SECURITY.md)
