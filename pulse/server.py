"""Standalone Pulse MCP pilot. Each offer version is published once."""
import argparse
import hmac
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from mcp.server.fastmcp import Context, FastMCP
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.requests import Request
from starlette.responses import JSONResponse

DB = os.environ.get("PULSE_DB", "pulse.sqlite")
BUDGET = int(os.environ.get("PULSE_SANDBOX_CENTS", "500"))
mcp = FastMCP("ARIA Pulse pilot", host="0.0.0.0", stateless_http=True, json_response=True)


class Offer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    offer_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    tags: list[str] = Field(min_length=1)
    preview: str = Field(min_length=1)
    price_cents: int = Field(gt=0)
    observed_at: datetime
    expires_at: datetime
    rights: str
    aip: dict = Field(min_length=1)

    @field_validator("observed_at", "expires_at")
    @classmethod
    def normalize_time(cls, value):
        if value.tzinfo is None:
            raise ValueError("timezone required")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def check_window(self):
        if self.expires_at <= self.observed_at:
            raise ValueError("expiry must follow observation")
        return self


def database():
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def initialize():
    with closing(database()) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS offers (
                seq INTEGER PRIMARY KEY, offer_id TEXT, version TEXT, body TEXT NOT NULL,
                UNIQUE(offer_id, version)
            );
            CREATE TABLE IF NOT EXISTS purchases (
                offer_seq INTEGER PRIMARY KEY REFERENCES offers(seq),
                receipt TEXT UNIQUE NOT NULL, cents INTEGER NOT NULL
            );
        """)


def publish(path):
    offer = Offer.model_validate_json(Path(path).read_text())
    body = offer.model_dump_json()
    with closing(database()) as db, db:
        db.execute("INSERT OR IGNORE INTO offers(offer_id,version,body) VALUES(?,?,?)",
                   (offer.offer_id, offer.version, body))
        existing = db.execute("SELECT body FROM offers WHERE offer_id=? AND version=?",
                              (offer.offer_id, offer.version)).fetchone()
        if existing["body"] != body:
            raise ValueError("new content requires a new version")


def active(offer):
    return offer.observed_at <= datetime.now(timezone.utc) < offer.expires_at


@mcp.tool()
def list_signals(tag: str = "", after: int = 0) -> dict:
    """Free chronological feed. Resume with next_cursor. Prices are sandbox USD cents."""
    with closing(database()) as db:
        offers = []
        cursor = after
        for row in db.execute("SELECT seq, body FROM offers WHERE seq>? ORDER BY seq", (after,)):
            cursor = row["seq"]
            offer = Offer.model_validate_json(row["body"])
            if active(offer) and (not tag or tag in offer.tags):
                offers.append(offer.model_dump(mode="json", exclude={"aip"}))
                if len(offers) == 50:
                    break
        return {"offers": offers, "next_cursor": cursor, "currency": "USD", "sandbox": True}


@mcp.tool()
def buy_aip(offer_id: str, version: str, max_price_cents: int, ctx: Context) -> dict:
    """Redeem from the single authenticated pilot buyer's sandbox credit balance."""
    token = os.environ.get("PULSE_BUYER_TOKEN", "")
    supplied = ctx.request_context.request.headers.get("authorization", "")
    if not token or not hmac.compare_digest(supplied.encode(), ("Bearer " + token).encode()):
        raise ValueError("pilot buyer authorization required")
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT seq, body FROM offers WHERE offer_id=? AND version=?",
                         (offer_id, version)).fetchone()
        if not row:
            raise ValueError("unknown offer version")
        offer = Offer.model_validate_json(row["body"])
        paid = db.execute("SELECT receipt FROM purchases WHERE offer_seq=?", (row["seq"],)).fetchone()
        charged = 0
        if paid:
            receipt = paid["receipt"]
        else:
            spent = db.execute("SELECT COALESCE(SUM(cents),0) FROM purchases").fetchone()[0]
            if not active(offer) or offer.price_cents > min(max_price_cents, BUDGET - spent):
                raise ValueError("offer expired, inactive, or over budget")
            receipt = str(uuid4())
            charged = offer.price_cents
            db.execute("INSERT INTO purchases VALUES(?,?,?)", (row["seq"], receipt, charged))
        return {"receipt": receipt, "offer_id": offer_id, "version": version, "currency": "USD",
                "price_cents": offer.price_cents, "charged_this_call_cents": charged,
                "rights": offer.rights, "sandbox": True, "aip": offer.aip}


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request):
    return JSONResponse({"status": "ok", "mode": "sandbox-credit"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", metavar="OFFER_JSON", nargs="+")
    args = parser.parse_args()
    initialize()
    if args.publish:
        for path in args.publish:
            publish(path)
    else:
        import uvicorn
        uvicorn.run(mcp.streamable_http_app(), host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
