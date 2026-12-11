#!/usr/bin/env python3
"""Interactive stdio demo client for the PulsoPay MCP server."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

DEFAULT_AWS_API_URL = "https://baffg30si5.execute-api.us-east-1.amazonaws.com"
DEFAULT_STORE_ID = "buildershopsoftwaregambitcom"
DEFAULT_WC_CALLBACK_URL = "https://buildershop.softwaregambit.com/wc-api/pey_codi_webhook"


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _print_result(title: str, result) -> dict:
    print(f"\n=== {title} ===")
    parsed = {}
    for item in result.content:
        text = getattr(item, "text", str(item))
        try:
            parsed = json.loads(text)
            print(json.dumps(parsed, indent=2, ensure_ascii=False))
        except json.JSONDecodeError:
            print(text)
    return parsed


async def run_demo() -> int:
    mcp_dir = Path(__file__).resolve().parent
    repo_root = mcp_dir.parent
    _load_env_file(repo_root / "infra" / ".env")
    _load_env_file(mcp_dir / ".env")

    env = dict(os.environ)
    env.setdefault("AWS_API_URL", DEFAULT_AWS_API_URL)
    env.setdefault("DEFAULT_STORE_ID", DEFAULT_STORE_ID)
    env.setdefault("WC_CALLBACK_URL", DEFAULT_WC_CALLBACK_URL)

    if not env.get("WC_SHARED_SECRET"):
        print("ERROR: WC_SHARED_SECRET es requerido en infra/.env o mcp-server/.env")
        return 1

    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(mcp_dir / "server.py")],
        env=env,
    )

    print("Conectando al servidor MCP de PulsoPay por stdio...")
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools_resp = await session.list_tools()
            tool_names = [t.name for t in tools_resp.tools]
            print(f"Tools MCP disponibles ({len(tool_names)}): {', '.join(tool_names)}")

            savings_res = await session.call_tool(
                "get_codi_savings_report",
                arguments={"store_id": env["DEFAULT_STORE_ID"]},
            )
            _print_result(
                f"1. get_codi_savings_report(store_id={env['DEFAULT_STORE_ID']})",
                savings_res,
            )

            if env.get("PEY_API_KEY"):
                order_id = f"mcp-demo-{int(time.time())}"
                charge_res = await session.call_tool(
                    "create_codi_charge",
                    arguments={
                        "order_id": order_id,
                        "amount_mxn": 15.0,
                        "mode": "qr",
                    },
                )
                charge_data = _print_result(
                    f"2. create_codi_charge(order_id={order_id}, amount_mxn=15.0, mode='qr')",
                    charge_res,
                )

                pey_ref = charge_data.get("pey_reference")
                if pey_ref:
                    status_res = await session.call_tool(
                        "check_codi_status",
                        arguments={"pey_reference": pey_ref},
                    )
                    _print_result(
                        f"3. check_codi_status(pey_reference={pey_ref})",
                        status_res,
                    )
            else:
                print("\n[Aviso] PEY_API_KEY no definida; se omitió la creación de cobro en vivo.")

    print("\nDemo MCP completada con éxito.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_demo()))
