"""
测试 rigctl-mcp MCP server 与 rigctld 的链路
- 用 mcp SDK 以 stdio transport 启动 rigctl-mcp（指向 localhost:4532）
- 枚举 tools，调用 get_status / get_frequency 验证链路

用法: py -3.15 tools/test_mcp_link.py
"""
import asyncio
import sys
import json

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    # rigctl-mcp 以 stdio 方式启动，--auto-connect 让它启动即连 rigctld
    # rigctl-mcp 以 stdio 方式启动，--auto-connect 让它启动即连 rigctld
    # 入口模块是 server（server.py），通过 rigctl-mcp.exe 直接调用
    server_params = StdioServerParameters(
        command=r"C:\Users\Hayon\AppData\Local\Python\pythoncore-3.15-64\Scripts\rigctl-mcp.exe",
        args=["--host", "127.0.0.1", "--port", "4532", "--auto-connect"],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # 1) 枚举所有工具，确认 rigctl-mcp 暴露了哪些
            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            print("[MCP] tools:", names)

            # 2) 查询连接状态
            status = await session.call_tool("get_status", {})
            print("[MCP] get_status:", json.dumps(status.model_dump() if hasattr(status, "model_dump") else str(status)))

            # 3) 读取频率（关键验证点）
            freq = await session.call_tool("get_frequency", {})
            print("[MCP] get_frequency:", json.dumps(freq.model_dump() if hasattr(freq, "model_dump") else str(freq)))


if __name__ == "__main__":
    asyncio.run(main())
