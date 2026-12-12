# vetoloom

**A refund tool your AI agent can't abuse.**

Give your support agent one tool, `issue_refund`, instead of your Stripe or Shopify key. Before any money moves,
VetoLoom checks the refund against the real order (what was paid, what was already refunded), your limits, your
own refund policy and the customer's message. Fair refunds go through. Too much, twice, or talked-into refunds are
stopped. Large or doubtful ones wait for a person.

- No dependencies. Node 20+.
- Works with the Vercel AI SDK, the OpenAI and Anthropic APIs, and any framework that takes a JSON-schema tool.
- Your agent never holds payment keys. VetoLoom makes the refund in Shopify, WooCommerce, Stripe, Mollie, PayPal or
  Adyen once it passes.
- Repeats are safe: the same refund asked twice gives the first answer back, not a second refund.

## Start

```
npm install vetoloom
```

Create a free workspace at [app.vetoloom.com](https://app.vetoloom.com) (test mode, no card), connect your shop, and
copy the **agent key**. Set it as `VETOLOOM_AGENT_KEY`.

```js
import { VetoLoom } from "vetoloom";

const vl = new VetoLoom(); // reads VETOLOOM_AGENT_KEY
const decision = await vl.refund({
  orderId: "#1047", amount: "40.00", instruction: "Mug arrived broken, customer sent photos",
  customerMessage: "My mug arrived in pieces, can I get my money back?",
});
decision.status;       // "completed", "waiting_for_approval" or "blocked"
decision.agentMessage; // what the agent should do and tell the customer
```

## Your framework

**Vercel AI SDK**

```js
import { generateText, jsonSchema } from "ai";
const result = await generateText({ model, prompt, tools: { issue_refund: vl.vercelTool(jsonSchema) } });
```

**OpenAI or Anthropic API directly**

```js
const tools = [vl.openaiChatTool()];   // or [vl.anthropicTool()]
// when the model calls issue_refund:
const result = await vl.runTool(toolCall.function.arguments);   // Anthropic: vl.runTool(block.input)
```

**Anything else**: `vl.tool()` gives `{ name, description, parameters, execute }`.

For MCP clients, use the Python package: `python -m vetoloom.mcp`.

## Free and paid

The sandbox is free: 200 checks a month in test mode, with the refund desk, approvals and team accounts. Paid
plans add more checks and, from the commercial launch, live refunds. See [vetoloom.com/pricing](https://vetoloom.com/pricing/).

## Tests

`npm test` (a local fake, no network).

License: MIT (see LICENSE).
