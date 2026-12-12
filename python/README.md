# vetoloom

<!-- mcp-name: io.github.Vetoloom/vetoloom -->

**A refund tool your AI agent can't abuse.**

Give your support agent one tool, `issue_refund`, instead of your Stripe or Shopify key. Before any money moves,
VetoLoom checks the refund against the real order (what was paid, what was already refunded), your limits, your
own refund policy and the customer's message. Fair refunds go through. Too much, twice, or talked-into refunds are
stopped. Large or doubtful ones wait for a person. Your agent gets a plain answer it can pass on to the customer.

- No dependencies. Python 3.10+.
- Works with OpenAI Agents SDK, LangChain / LangGraph, the OpenAI and Anthropic APIs, and any MCP client.
- Your agent never holds payment keys. VetoLoom makes the refund in Shopify, WooCommerce, Stripe, Mollie, PayPal or
  Adyen once it passes.
- Repeats are safe: the same refund asked twice gives the first answer back, not a second refund.

## Start

```
pip install vetoloom
```

Create a free workspace at [app.vetoloom.com](https://app.vetoloom.com) (test mode, no card), connect your shop, and
copy the **agent key**. Set it as `VETOLOOM_AGENT_KEY`.

```python
from vetoloom import VetoLoom

vl = VetoLoom()  # reads VETOLOOM_AGENT_KEY
decision = vl.refund("#1047", amount="40.00", instruction="Mug arrived broken, customer sent photos",
                     customer_message="My mug arrived in pieces, can I get my money back?")

decision.status         # "completed", "waiting_for_approval" or "blocked"
decision.reason         # e.g. "More than the €40.00 that is still refundable on this payment"
decision.agent_message  # what the agent should do and tell the customer
```

## Your framework

**OpenAI Agents SDK**

```python
from agents import Agent
from vetoloom import VetoLoom
from vetoloom.integrations import openai_agents_tool

agent = Agent(name="Support", instructions="Help customers of our shop.", tools=[openai_agents_tool(VetoLoom())])
```

**LangChain / LangGraph**

```python
from vetoloom.integrations import langchain_tool
tools = [langchain_tool(VetoLoom())]
```

**OpenAI or Anthropic API directly**

```python
from vetoloom.integrations import openai_chat_tool, anthropic_tool, call_tool
tools = [openai_chat_tool()]            # or [anthropic_tool()]
# when the model calls issue_refund:
result = call_tool(vl, tool_call.function.arguments)   # Anthropic: call_tool(vl, block.input)
```

**MCP (Claude Desktop, Cursor and others)**

```json
{"mcpServers": {"vetoloom": {"command": "uvx", "args": ["vetoloom"],
                             "env": {"VETOLOOM_AGENT_KEY": "your agent key"}}}}
```

No uv? After `pip install vetoloom` use `"command": "vetoloom-mcp"` (or `python -m vetoloom.mcp`).

## What the agent gets back

```json
{"refund_id": "…", "status": "blocked",
 "reason": "The refund of €90.00 is more than the €59.90 that is still refundable on this payment.",
 "what_to_do": "The refund was not made: … At most 59.90 can still be refunded. Only refund that lower amount if the customer is really owed it; otherwise tell the customer a person will look at it. Never use another order ID."}
```

The tool never throws at your agent. If VetoLoom can't be reached, the result says `not_done` and that no refund
was made, so the agent never tells a customer money is coming when it isn't.

## Free and paid

The sandbox is free: 200 checks a month in test mode, with the refund desk, approvals and team accounts. Paid
plans add more checks and, from the commercial launch, live refunds. See [vetoloom.com/pricing](https://vetoloom.com/pricing/).

## Tests

`python -m unittest discover -s tests` (a local fake, no network). `tests/check_frameworks.py` checks the adapters
against the real OpenAI Agents SDK and LangChain (`pip install openai-agents langchain-core`).

License: MIT (see LICENSE).
