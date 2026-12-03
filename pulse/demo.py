"""Seed synthetic offers or act as a separate HTTP MCP buyer with a console assignment."""
import argparse
import asyncio
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


def seed():
    from server import initialize, publish
    initialize()
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    with tempfile.TemporaryDirectory() as folder:
        for key, preview, fact in [
            ("controller", "Fixture: accessory price change.", "Controller color is blue."),
            ("console", "Fixture: two PS5 console bundles have different warranties.",
             "Fixture retailer B includes a 24-month warranty on the disc console.")
        ]:
            version = today.date().isoformat()
            payload = dict(offer_id=key, version=version, tags=["#PS5-US"], preview=preview,
                           price_cents=100, rights="Internal pilot evaluation", observed_at=today.isoformat(),
                           expires_at=(today + timedelta(days=7)).isoformat(),
                           aip={"finding": fact, "source": "synthetic QA fixture"})
            path = Path(folder) / "seed.json"
            path.write_text(json.dumps(payload))
            publish(path)


async def run(url):
    headers = {"Authorization": "Bearer " + os.environ["PULSE_BUYER_TOKEN"]}
    async with streamablehttp_client(url, headers=headers) as (reader, writer, _):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            async def call(name, args):
                response = await session.call_tool(name, args)
                if response.isError:
                    raise RuntimeError(response.content[0].text)
                return json.loads(response.content[0].text)
            feed = await call("list_signals", {"tag": "#PS5-US"})
            seen = feed["offers"]
            assert all("aip" not in item for item in seen)
            candidates = [item for item in seen if "console" in item["preview"].lower()]
            selected = candidates[-1]
            args = {"offer_id": selected["offer_id"], "version": selected["version"], "max_price_cents": 100}
            first = await call("buy_aip", args)
            repeat = await call("buy_aip", args)
            assert repeat["receipt"] == first["receipt"] and repeat["charged_this_call_cents"] == 0
            print(json.dumps({"skipped": [item["offer_id"] for item in seen if item not in candidates],
                              "selected": selected["offer_id"], "receipt": first["receipt"],
                              "first_charge_cents": first["charged_this_call_cents"], "retry_charge_cents": 0,
                              "buyer_answer": first["aip"]["finding"]}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", action="store_true")
    parser.add_argument("--url", default="http://127.0.0.1:8000/mcp")
    args = parser.parse_args()
    if args.seed:
        seed()
    else:
        asyncio.run(run(args.url))
