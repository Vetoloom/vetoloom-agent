"""Check the framework adapters against the real OpenAI Agents SDK and LangChain, with the fake VetoLoom from the
tests (no network, no model calls). Needs: pip install openai-agents langchain-core."""
import asyncio
import json
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from test_vetoloom import Fake, KEY  # noqa: E402
from vetoloom import VetoLoom  # noqa: E402
from vetoloom.integrations import langchain_tool, openai_agents_tool  # noqa: E402

server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()
vl = VetoLoom(agent_key=KEY, base_url=f"http://127.0.0.1:{server.server_address[1]}")

# OpenAI Agents SDK: build the tool, attach it to an Agent, invoke it the way the runner does.
from agents import Agent, FunctionTool  # noqa: E402

tool = openai_agents_tool(vl)
assert isinstance(tool, FunctionTool) and tool.name == "issue_refund"
Agent(name="Support", instructions="Help customers.", tools=[tool])
out = asyncio.run(tool.on_invoke_tool(None, json.dumps({"order_id": "#1047", "amount": "90", "reason": "Asked"})))
assert json.loads(out)["status"] == "blocked", out
print("openai-agents ok:", json.loads(out)["status"])

# LangChain: schema from the signature, invoke with a dict like an agent would.
lc = langchain_tool(vl)
assert lc.name == "issue_refund"
schema = lc.args_schema.model_json_schema() if hasattr(lc.args_schema, "model_json_schema") else lc.args
assert {"order_id", "amount", "reason"} <= set(schema.get("properties", schema)), schema
res = lc.invoke({"order_id": "#1047", "amount": "10", "reason": "Missing item", "customer_message": "One is missing"})
assert res["status"] == "completed", res
print("langchain ok:", res["status"])
server.shutdown()
