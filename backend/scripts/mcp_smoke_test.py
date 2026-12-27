from __future__ import annotations
import argparse
import asyncio
import json
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client


async def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Twiggy MCP authentication and required tools.")
    parser.add_argument("--token", required=True, help="Bearer token returned by POST /api/eval/token")
    parser.add_argument("--url", default="http://localhost:8001/mcp")
    args = parser.parse_args()

    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {args.token}"},
        timeout=httpx2.Timeout(30, read=300),
    ) as http_client:
        transport = streamable_http_client(args.url, http_client=http_client)
        async with Client(transport) as client:
            listed = await client.list_tools()
            names = [tool.name for tool in listed.tools]
            expected = {
                "search_restaurants", "get_menu", "add_to_cart", "view_cart",
                "preview_order", "place_order", "track_order", "cancel_order",
            }
            print("Discovered tools:", names)
            missing = sorted(expected - set(names))
            if missing:
                raise SystemExit(f"Missing required tools: {missing}")
            result = await client.call_tool("search_restaurants", {"city": "Bengaluru", "limit": 5})
            print("search_restaurants is_error:", result.is_error)
            print("structured result:", json.dumps(result.structured_content, indent=2, default=str))
            if result.is_error:
                print("text result:", [getattr(x, "text", "") for x in result.content])
                raise SystemExit("Tool smoke test failed")
            print("MCP smoke test passed.")


if __name__ == "__main__":
    asyncio.run(main())
