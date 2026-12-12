"""Ready-made issue_refund tools for common agent frameworks. Each framework is imported only when you use it.

    from vetoloom import VetoLoom
    from vetoloom.integrations import openai_agents_tool, langchain_tool, anthropic_tool, openai_chat_tool
"""
from __future__ import annotations

import json
from typing import Any

from . import TOOL_DESCRIPTION, TOOL_NAME, TOOL_PARAMETERS, VetoLoom


def _args(arguments: Any) -> dict:
    if isinstance(arguments, str):
        arguments = json.loads(arguments or "{}")
    if not isinstance(arguments, dict):
        raise ValueError("tool arguments must be an object")
    return arguments


def call_tool(vl: VetoLoom, arguments: Any) -> dict:
    """Run issue_refund with the arguments a model produced (a dict or a JSON string)."""
    try:
        a = _args(arguments)
    except ValueError:
        return {"status": "not_done", "reason": "The tool arguments were not valid JSON.",
                "what_to_do": "No refund was made. Call issue_refund again with order_id, amount and reason."}
    return vl.run_tool(str(a.get("order_id", "")), a.get("amount", ""), str(a.get("reason", "")),
                       str(a.get("customer_message") or ""))


# Plain tool definitions (no framework needed) ---------------------------------------------------------------

def openai_chat_tool() -> dict:
    """For the OpenAI Chat Completions / Responses `tools` list. Run calls with call_tool(vl, arguments)."""
    return {"type": "function", "function": {"name": TOOL_NAME, "description": TOOL_DESCRIPTION,
                                             "parameters": TOOL_PARAMETERS}}


def anthropic_tool() -> dict:
    """For the Anthropic Messages API `tools` list. Run tool_use blocks with call_tool(vl, block.input)."""
    return {"name": TOOL_NAME, "description": TOOL_DESCRIPTION, "input_schema": TOOL_PARAMETERS}


# Frameworks --------------------------------------------------------------------------------------------------

def openai_agents_tool(vl: VetoLoom):
    """A FunctionTool for the OpenAI Agents SDK (`pip install openai-agents`)."""
    from agents import FunctionTool  # imported here so the SDK stays optional

    async def invoke(_ctx, arguments: str) -> str:
        return json.dumps(call_tool(vl, arguments))

    return FunctionTool(name=TOOL_NAME, description=TOOL_DESCRIPTION, params_json_schema=TOOL_PARAMETERS,
                        on_invoke_tool=invoke, strict_json_schema=False)


def langchain_tool(vl: VetoLoom):
    """A StructuredTool for LangChain / LangGraph (`pip install langchain-core`)."""
    from langchain_core.tools import StructuredTool

    def issue_refund(order_id: str, amount: str, reason: str, customer_message: str = "") -> dict:
        return vl.run_tool(order_id, amount, reason, customer_message)

    return StructuredTool.from_function(func=issue_refund, name=TOOL_NAME, description=TOOL_DESCRIPTION)
