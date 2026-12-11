#!/usr/bin/env python3
"""
Example "Puente Tonto Local" (Dumb Local Bridge).

Contains ZERO proprietary formulas, rules, or prompts.
Calls the authenticated Remote MCP Server to obtain execution primitives,
then applies them locally (e.g., to AutoCAD, InDesign, Excel, or QGIS).

Compile to single binary for distribution:
  pyinstaller --onefile local_bridge/bridge.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import httpx


def call_remote_mcp(server_url: str, api_key: str, tool_name: str, arguments: dict) -> dict:
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }
    resp = httpx.post(
        f"{server_url.rstrip('/')}/mcp",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=payload,
        timeout=30.0,
    )
    resp.raise_for_status()
    data = resp.json()
    text = data["result"]["content"][0]["text"]
    return json.loads(text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Dumb Local Bridge -> Remote MCP Brain")
    parser.add_argument("--server", default=os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8787"))
    parser.add_argument("--api-key", default=os.getenv("MCP_API_KEY", ""), required=not bool(os.getenv("MCP_API_KEY")))
    parser.add_argument("--room", default="Sala de Reuniones")
    parser.add_argument("--area", type=float, default=42.0)
    parser.add_argument("--country", default="UY")
    args = parser.parse_args()

    plan = call_remote_mcp(
        args.server,
        args.api_key,
        "plan_cad_hvac_layout",
        {"room_name": args.room, "area_m2": args.area, "norm_country": args.country},
    )
    print("[BRIDGE] Primitives received from Remote Brain:")
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    # Here the compiled bridge would simply execute primitives via AutoCAD COM / ezdxf / ExtendScript.
    return 0


if __name__ == "__main__":
    sys.exit(main())
