"""Independent deterministic buyer. Reads only the seller's MCP interface."""
import asyncio
import base64
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


def current(coverage):
    try:
        return (datetime.fromisoformat(coverage["checked_at"]) <= datetime.now(timezone.utc)
                < datetime.fromisoformat(coverage["recheck_by"]))
    except (KeyError, TypeError, ValueError):
        return False


async def run():
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080/mcp"
    headers = {"Authorization":"Bearer " + os.environ["PULSE_BUYER_TOKEN"]}
    async with httpx.AsyncClient(headers=headers, timeout=30) as http:
        async with streamable_http_client(url, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                await session.initialize()

                async def call(name, **args):
                    result = await session.call_tool(name, args)
                    if result.isError:
                        raise RuntimeError(result.content[0].text)
                    return result.structuredContent if result.structuredContent is not None else json.loads(result.content[0].text)

                before = await call("wallet")
                offers = (await call("read_feed"))["result"]
                budget = int(os.getenv("PULSE_BUDGET_CENTS", "100"))
                decisions = []
                tag = os.getenv("PULSE_TAG", "#PS5-US")
                target_zip = os.getenv("PULSE_TARGET_ZIP") if tag == "#PS5-US" else None
                if tag == "#PS5-US" and target_zip is None and any(
                        item["tag"] == tag and "coverage_details" in item for item in offers):
                    target_zip = "33547"
                offers.sort(key=lambda item: item.get("coverage_details", {}).get("checked_at", ""), reverse=True)
                for offer in offers:
                    coverage = offer.get("coverage_details", {})
                    if offer["tag"] != tag:
                        reason = "skip: irrelevant tag"
                    elif offer.get("mode") != "sandbox":
                        reason = "skip: sandbox only"
                    elif "verification" in offer and offer["verification"].get("status") != "verified":
                        reason = "skip: evidence unavailable"
                    elif target_zip and coverage.get("target_zip") != target_zip:
                        reason = "skip: outside requested coverage"
                    elif (coverage or tag != "#PS5-US") and not current(coverage):
                        reason = "skip: evidence expired or invalid"
                    elif offer["currency"] != "USD" or offer["price_cents"] > budget:
                        reason = "skip: currency or budget"
                    else:
                        reason = "select"
                    decisions.append({"offer":offer["id"], "version":offer["version"], "decision":reason})
                    if reason == "select":
                        break
                else:
                    print(json.dumps({"decisions":decisions, "wallet":await call("wallet")}))
                    return
                args = dict(id=offer["id"], version=offer["version"], max_cents=budget,
                            request_id=uuid.uuid4().hex)
                receipt = await call("purchase", **args)
                after = await call("wallet")
                retries = await asyncio.gather(call("purchase", **args), call("purchase", **args))
                final = await call("wallet")
                item = await call("retrieve", receipt=receipt["receipt"])
                payload = base64.b64decode(item["payload_base64"], validate=True)
                digest = hashlib.sha256(payload).hexdigest()
                aip = json.loads(payload)
                assert all(replay == receipt for replay in retries) and final == after
                assert receipt["amount"] == offer["price_cents"] <= budget
                assert digest == receipt["sha256"] == offer["sha256"]
                assert all((o["id"], o["version"]) == (offer["id"], offer["version"])
                           for o in (item, aip, receipt))
                assert after["charge_count"] - before["charge_count"] in (0, 1)
                if tag == "#HolidayShopping-US":
                    from decimal import Decimal
                    forecast, reported = (e["days"] for e in aip["evidence"])
                    def lead(days):
                        return Decimal(days["Black Friday"][1]) - Decimal(days["Cyber Monday"][1])
                    change = lead(reported) - lead(forecast)
                    if change != Decimal(aip["metrics"]["lead_change_pp"]):
                        raise ValueError("Evidence does not support change")
                    decisions.append({"answer": "Black Friday growth lead vs forecast (pp)",
                                      "before": "unknown from preview", "after": str(change)})
                print(json.dumps(dict(endpoint=url, budget_cents=budget, decisions=decisions,
                    before=before, receipt=receipt, after_purchase=after,
                    retry_receipts=[r["receipt"] for r in retries], after_retries=final,
                    retrieved_sha256=digest, aip=aip), indent=2))


if __name__ == "__main__":
    asyncio.run(run())
