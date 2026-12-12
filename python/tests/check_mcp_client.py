"""Start the installed `vetoloom` MCP server with the official MCP client and call the tool without a key.
Usage: pip install mcp && python tests/check_mcp_client.py vetoloom"""
import asyncio, json, os, sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
async def main(exe):
    params = StdioServerParameters(command=exe, args=[], env={**os.environ, "VETOLOOM_AGENT_KEY": ""})
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            tools = await s.list_tools()
            res = await s.call_tool("issue_refund", {"order_id": "#1", "amount": "5", "reason": "test"})
            print("server:", init.server_info.name, init.server_info.version, "| protocol:", getattr(init, "protocol_version", None))
            print("tools:", [t.name for t in tools.tools], "| required:", (getattr(tools.tools[0], "input_schema", None) or tools.tools[0].inputSchema).get("required"))
            print("call isError:", getattr(res, "is_error", None), "| status:", json.loads(res.content[0].text)["status"])
asyncio.run(main(sys.argv[1]))
