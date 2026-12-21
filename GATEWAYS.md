# Estimating Codex costs through a gateway

The tracker reads model IDs and usage from local Codex sessions. It works offline and needs no gateway credentials. A match means the tracker found a reference price. Only your gateway or provider can confirm the deployment, service tier, discounts, and amount billed.

## Check coverage before a long session

Run this from the installed skill directory. Substitute the path to your saved catalog if it differs.

```sh
python3 -IB cost.py --check-catalog < ~/.codex/models.json
```

The check accepts a Codex catalog with `models[].slug` or a saved model list with `data[].id`. You can also try a small sample without connecting to a provider.

```sh
python3 -IB cost.py --check-catalog <<'JSON'
{"data":[{"id":"openai/gpt-6.2-sol"},{"id":"openai.gpt-6.2-sol"},{"id":"team-sol"}]}
JSON
```

With the bundled rates and default route, the first ID has a price, the second has two possible Bedrock prices, and the third needs a mapping. For a specific mismatch ask `$session-cost diagnose model IDs` after a real turn. This explicit check uses `--show-ids` and can put deployment names into the chat. The usual summary omits them. A gateway can return a different ID from the one in the catalog.

## Recognized model names

These examples show how the tracker matches IDs for the 11 models in [prices.json](prices.json). The provider links describe their Codex or Responses integrations. The local catalog check does not exercise those services.

| Provider or format | Example recorded ID | Estimate |
|---|---|---|
| [OpenAI](https://developers.openai.com/api/docs/pricing) | `gpt-6.2-sol` | Standard API price |
| [OpenRouter](https://openrouter.ai/docs/cookbook/coding-agents/codex-desktop) | `openai/gpt-6.2-sol`, `openrouter/openai/gpt-6.2-sol` | OpenAI reference price |
| [Vercel AI Gateway](https://vercel.com/docs/ai-gateway/coding-agents/openai-codex) | `openai/gpt-6.3-astra`, `vercel/openai/gpt-6.3-astra` | OpenAI reference price |
| [Cloudflare AI Gateway](https://developers.cloudflare.com/ai-gateway/integrations/coding-agents/openai-codex/) | `gpt-6.2-sol` | The OpenAI route can retain the bare ID |
| [LiteLLM](https://docs.litellm.ai/docs/proxy/client_setup/codex_cli) | `openai/responses/gpt-6.2-sol`, `litellm/openai/gpt-6.2-sol` | OpenAI reference price |
| [Bedrock Runtime](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-6-2-sol.html) | `global.openai.gpt-6.2-sol`, `bedrock/us.openai.gpt-6.2-sol` | AWS Global and US geographic prices respectively |
| [Bedrock Mantle](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-6-2-astra.html) | `bedrock_mantle/openai.gpt-6.2-astra` | AWS in-region price |
| Gateway with an unknown Bedrock route | `openai.gpt-6.2-astra` | Two alternatives when `bedrock_route` is `auto` |

For an ambiguous Bedrock ID, compare the two estimates. **Do not add them.** Set `bedrock_route` to `regional` or `global` only if the same choice applies to every ambiguous ID. For mixed deployments, map individual IDs to their confirmed routes.

## Map private deployments

Confirm the upstream ID and price with the gateway owner. In the installed `prices.json`, add entries to the existing `aliases` object. Keep your existing entries. The names below are examples.

```json
{
  "aliases": {
    "team-sol": "gpt-6.2-sol",
    "@prod/gpt-6.3-astra": "gpt-6.3-astra",
    "catalog.schema.sol": "global.openai.gpt-6.2-sol",
    "team-astra-us": "us.openai.gpt-6.2-astra"
  }
}
```

Use a direct model key or an explicit AWS route as the target. Exact custom prices in `models` take precedence. Give a deployment its own dated prices when it has a special rate or changes upstream models. See [price maintenance](MAINTENANCE.md). Rerun the catalog check and keep private names out of public issues.

| Deployment | What to check |
|---|---|
| [Azure OpenAI](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/codex) | Codex uses the deployment name, which the administrator chooses. |
| [Portkey](https://portkey.ai/docs/integrations/libraries/codex) | Map the full `@provider/model` ID. [ChatGPT sign-in passthrough](https://portkey.ai/docs/aigw/integrations/libraries/chatgpt-desktop) can use a subscription instead of API billing. |
| [Databricks](https://docs.databricks.com/aws/en/ai-gateway/coding-agent-codex) | Map the complete Unity Catalog name, including catalog and schema. |
| [Helicone](https://docs.helicone.ai/gateway/concepts/responses-api) | A bare supported ID has a reference price. Check [Responses support](https://docs.helicone.ai/gateway/integrations/codex) for your chosen provider and model. |

## When the estimate differs

- **Moving aliases and fallback routes.** OpenRouter aliases such as `~openai/gpt-sol-latest` and Vercel virtual models can resolve differently over time. Avoid static mappings for changing targets. Use the actual resolved ID or compare with gateway usage records.
- **Unknown namespaces.** The tracker recognizes specific prefixes only. A familiar model at the end of an unrelated path is insufficient evidence for a price. Check the exact identifier before adding an alias.
- **Billing differences.** Speed tiers, tool charges, hidden retries and negotiated rates may change the total. For example, [OpenRouter usage accounting](https://openrouter.ai/docs/cookbook/administration/usage-accounting) reports gateway costs separately.
- **Connection failures.** A model list alone cannot establish [Codex Responses compatibility](https://learn.chatgpt.com/docs/enterprise/gateway-compatibility). The gateway must support streaming and the tool calls your task uses. Changes to the local price book have no effect on routing or permissions.

## Add a custom gateway from scratch

There is no gateway adapter to install. Start with the name Codex records, then choose one of the following approaches.

1. **Same pricing as an existing model.** Map the exact deployment name under `aliases` as above. Use a public slug for public rates. Use `us.openai.gpt-6.2-sol` or `global.openai.gpt-6.2-sol` to lock one deployment to its confirmed Bedrock route.
2. **Different pricing.** Add a rate entry directly under `models` using the full deployment name. Remove any alias with that same name. Use the provider's actual unit prices, including cache and long-context rules. Avoid editing the repository copy for private deployments.
3. **Unknown or changing upstream.** Keep the ID unpriced until you can establish its routing. A single alias cannot reconstruct a gateway's per-call fallbacks.

Here is a synthetic flat-rate deployment. Insert the inner entry into the existing `models` object, keeping all other models. These are sample numbers, not a provider quote.

```json
{
  "models": {
    "team/my-deployment": [
      {
        "from": "2026-01-01",
        "short": [2, 0.1, 2.5, 5, 10],
        "above": 272000,
        "long": [2, 0.1, 2.5, 5, 10],
        "source": "Example internal rate card"
      }
    ]
  }
}
```

The five prices are USD per million tokens for fresh input, cache reads, 30-minute writes, 12-hour writes and output, respectively. A flat rate uses identical arrays. Do not enter zero for a price you do not know.

From your installed skill directory, validate the file and check the exact ID.

```sh
python3 -IB cost.py --check-prices prices.json
printf '%s\n' '{"data":[{"id":"team/my-deployment"}]}' | python3 -IB cost.py --check-catalog
```

The name should appear under `available`. Restart the CLI so the footer reloads its price file, then check a known thread. The Stop hook rereads the file on the next completed turn. If you change which upstream a deployment uses, add a dated schedule instead of silently repricing earlier calls.
