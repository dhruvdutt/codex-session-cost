# Session Cost for Codex

Codex estimated costs for session, each turn, subagents in the **Codex CLI** and **Codex App**.

![Example cost trace. Four turns total $1.84. The $0.20 and $0.22 subagent costs are included in turns 2 and 3.](.github/docs/assets/session-trace.svg)

**Codex CLI**

![Codex CLI showing estimated costs in the footer](.github/docs/assets/codex-cli.png)

**Codex App**

![Codex App showing a session cost estimate](.github/docs/assets/codex-app.png)

## Install or update

Copy this into a local Codex chat on macOS or Linux.

```text
Install or update Session Cost for Codex from
https://github.com/dhruvdutt/codex-session-cost

Update an existing checkout safely or clone the repo. Follow .github/docs/INSTALL.md
for Desktop and CLI. Check Python, preserve my settings and custom
prices, and verify the installation. Tell me what to approve in Desktop
and what to select in /statusline.
```

Ask `$session-cost` for a breakdown. [Setup guide](.github/docs/INSTALL.md) · [Troubleshooting](.github/docs/TROUBLESHOOTING.md)

## Supported Gateways

![LiteLLM, OpenRouter, Amazon Bedrock, Azure OpenAI and Vercel AI Gateway. See supported model formats and custom mappings.](.github/docs/assets/gateways.png)

[All models, custom gateways](.github/docs/GATEWAYS.md)

## Privacy

The tracker calculates estimates locally. It sends no logs or keys anywhere. If you ask Codex for a breakdown, the results become part of that chat. [Privacy details](.github/SECURITY.md)
