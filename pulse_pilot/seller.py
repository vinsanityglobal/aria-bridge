"""Isolated Pulse MCP seller. The SQLite entries are the sandbox payment ledger."""
import base64
import hashlib
import hmac
import json
import os
import sqlite3
import uuid
import threading
import monitor
import storefront
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from mcp.server.fastmcp import Context, FastMCP
from starlette.responses import JSONResponse

DB = os.environ.get("PULSE_DB", "pulse.sqlite3")
TOKEN = os.environ["PULSE_BUYER_TOKEN"]
if len(TOKEN) < 32:
    raise ValueError("Configure a random sandbox buyer token of at least 32 characters")
CREDIT = 200
mcp = FastMCP("ARIA Pulse sandbox", host=os.getenv("HOST", "127.0.0.1"),
              port=int(os.getenv("PORT", "8080")), stateless_http=True, json_response=True)


@contextmanager
def transaction():
    with closing(sqlite3.connect(DB, timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        yield db


def publish():
    with transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS offers(
            id TEXT, version TEXT, tag TEXT, preview TEXT, price_cents INTEGER,
            sha256 TEXT, payload BLOB, PRIMARY KEY(id,version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS charges(
            buyer TEXT, request_id TEXT, receipt TEXT UNIQUE, id TEXT, version TEXT,
            amount INTEGER, issued_at TEXT, PRIMARY KEY(buyer,request_id),
            UNIQUE(buyer,id,version), FOREIGN KEY(id,version) REFERENCES offers(id,version))""")
        db.execute("CREATE TABLE IF NOT EXISTS holiday_checks(checked TEXT, result TEXT)")
        items = json.loads(Path(__file__).with_name("catalog.json").read_text())
        if edition := os.getenv("PULSE_STAGING_EDITION"):
            items.append(json.loads(edition))
        if trend := os.getenv("PULSE_TREND_EDITION"):
            items.append(json.loads(trend))
        for item in items:
            if type(item["price_cents"]) is not int or item["price_cents"] <= 0:
                raise ValueError("A positive integer price is required")
            if any(item[k] != item["aip"][k] for k in ("id", "version")):
                raise ValueError("Edition identity mismatch")
            payload = json.dumps(item["aip"], sort_keys=True, separators=(",", ":")).encode()
            fields = (item["id"], item["version"], item["tag"], item["preview"],
                      item["price_cents"], hashlib.sha256(payload).hexdigest(), payload)
            db.execute("INSERT OR IGNORE INTO offers VALUES(?,?,?,?,?,?,?)", fields)
            row = db.execute("SELECT * FROM offers WHERE id=? AND version=?", fields[:2]).fetchone()
            if tuple(row) != fields:
                raise ValueError("Published offer changed. Assign a new version.")

    publish_private_test()

def buyer(ctx):
    header = ctx.request_context.request.headers.get("authorization", "")
    if hmac.compare_digest(header.encode(), ("Bearer " + TOKEN).encode()):
        return "pilot-buyer"
    trial = os.getenv("PULSE_TRIAL_TOKEN", "")
    if len(trial) >= 32 and hmac.compare_digest(header.encode(), ("Bearer " + trial).encode()):
        return "edition-trial"
    demo = os.getenv("PULSE_TREND_TOKEN", "")
    if len(demo) >= 32 and hmac.compare_digest(header.encode(), ("Bearer " + demo).encode()):
        return "trend-trial"
    raise ValueError("Sandbox buyer credential required")


def previews():
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM offers ORDER BY rowid")
        result = []
        for row in rows:
            public = dict(row)
            payload = json.loads(public.pop("payload"))
            if "public_preview" in payload:
                public["coverage_details"] = payload["public_preview"]
            if (row["id"], row["version"]) == monitor.KEY and monitoring():
                public["verification"] = monitor.status(db)
            result.append(dict(public, currency="USD", mode="sandbox"))
        return result


@mcp.custom_route("/feed.json", methods=["GET"])
async def feed_http(request):
    return JSONResponse(previews())


def monitoring():
    return os.getenv("PULSE_VERIFY_HOLIDAY") == "1"


@mcp.custom_route("/evidence.json", methods=["GET"])
async def evidence_http(request):
    with closing(sqlite3.connect(DB)) as db:
        return JSONResponse(monitor.status(db) if monitoring() else {"status": "disabled"},
                            headers={"Cache-Control": "no-store"})


storefront.register(mcp)

@mcp.custom_route("/health", methods=["GET"])
async def health(request):
    return JSONResponse({"service": "pulse-feed", "mode": "sandbox"})


@mcp.tool()
def read_feed() -> list[dict]:
    """Read free versioned offers. Prices use sandbox USD cents."""
    return previews()


def account(db, principal):
    count, spent = db.execute("SELECT count(*),coalesce(sum(amount),0) FROM charges WHERE buyer=?",
                              (principal,)).fetchone()
    return {"mode":"sandbox", "charge_count":count, "spent_cents":spent, "balance_cents":CREDIT-spent}


@mcp.tool()
def wallet(ctx: Context) -> dict:
    """Read the authenticated sandbox buyer's credit balance and charge count."""
    with transaction() as db:
        return account(db, buyer(ctx))


def validate_window(payload, now):
    if "public_preview" not in payload and payload.get("classification") == "sandbox fixture":
        return
    window = payload.get("public_preview")
    if not isinstance(window, dict):
        raise ValueError("Missing evidence window")
    try:
        start, end = (datetime.fromisoformat(window[k]) for k in ("checked_at", "recheck_by"))
        valid = start <= now < end
    except (KeyError, TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("Offer outside evidence window")


@mcp.tool()
def purchase(id: str, version: str, max_cents: int, request_id: str, ctx: Context) -> dict:
    """Purchase the specified immutable edition with a caller-supplied spending ceiling."""
    principal = buyer(ctx)
    if not 1 <= len(request_id) <= 128:
        raise ValueError("Expected a request ID of 1 to 128 characters")
    with transaction() as db:
        offer = db.execute("SELECT * FROM offers WHERE id=? AND version=?", (id, version)).fetchone()
        if not offer or offer["price_cents"] > max_cents:
            raise ValueError("Offer unavailable within budget")
        charge = db.execute("SELECT * FROM charges WHERE buyer=? AND request_id=?",
                            (principal, request_id)).fetchone()
        if charge and (charge["id"], charge["version"]) != (id, version):
            raise ValueError("Request ID already bound to another offer")
        charge = db.execute("SELECT * FROM charges WHERE buyer=? AND id=? AND version=?",
                            (principal, id, version)).fetchone()
        if not charge:
            if (id, version) == monitor.KEY and monitoring() and monitor.status(db)["status"] != "verified":
                raise ValueError("Holiday evidence is awaiting verification")
            validate_window(json.loads(offer["payload"]), datetime.now(timezone.utc))
            if offer["price_cents"] > account(db, principal)["balance_cents"]:
                raise ValueError("Insufficient sandbox funds")
            db.execute("INSERT INTO charges VALUES(?,?,?,?,?,?,?)",
                       (principal, request_id, uuid.uuid4().hex, id, version, offer["price_cents"],
                        datetime.now(timezone.utc).isoformat()))
            charge = db.execute("SELECT * FROM charges WHERE buyer=? AND request_id=?",
                                (principal, request_id)).fetchone()
        return dict(charge, sha256=offer["sha256"], currency="USD", mode="sandbox", type="RECEIPT")


@mcp.tool()
def retrieve(receipt: str, ctx: Context) -> dict:
    """Deliver the exact stored bytes purchased by this authenticated buyer."""
    with transaction() as db:
        row = db.execute("""SELECT id,version,payload FROM charges JOIN offers USING(id,version)
                            WHERE buyer=? AND receipt=?""", (buyer(ctx), receipt)).fetchone()
        if not row:
            raise ValueError("No entitlement for receipt")
        return {"id":row["id"], "version":row["version"], "receipt":receipt,
                "payload_base64":base64.b64encode(row["payload"]).decode()}



# Private test ledger uses separate tables so a code-only rollback to the original
# seller (which only queries offers/charges) cannot expose these rows.
def publish_private_test():
    with transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS private_draft_offers(
            id TEXT,version TEXT,tag TEXT,preview TEXT,price_cents INTEGER,sha256 TEXT,
            payload BLOB,checked_at TEXT,recheck_by TEXT,PRIMARY KEY(id,version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS private_draft_charges(
            buyer TEXT,request_id TEXT,receipt TEXT UNIQUE,id TEXT,version TEXT,
            amount INTEGER,issued_at TEXT,PRIMARY KEY(buyer,request_id),
            UNIQUE(buyer,id,version),FOREIGN KEY(id,version) REFERENCES private_draft_offers(id,version))""")
        if value := os.getenv("PULSE_PRIVATE_TEST_EDITION"):
            item = json.loads(value)
            if type(item["price_cents"]) is not int or item["price_cents"] <= 0:
                raise ValueError("A positive integer price is required")
            raw = base64.b64decode(item["payload_base64"], validate=True)
            art = json.loads(raw)
            if (art.get("tenant") != "aria-pulse" or art.get("status") != "DRAFT"
                    or str(art.get("object_id")) != item["id"] or str(art.get("version")) != item["version"]
                    or hashlib.sha256(raw).hexdigest() != item["sha256"]):
                raise ValueError("Private draft identity/hash mismatch")
            review = art["evidence"][0]["content"]["review"]
            if review["authorizes_publication"] is not False:
                raise ValueError("Private test only")
            window = {"public_preview": {"checked_at":item["checked_at"], "recheck_by":item["recheck_by"]}}
            validate_window(window, datetime.fromisoformat(item["checked_at"]))
            fields = (item["id"],item["version"],"#GamingAttention-PrivateTest",
                      "Private gaming attention test",item["price_cents"],item["sha256"],raw,
                      item["checked_at"],item["recheck_by"])
            db.execute("INSERT OR IGNORE INTO private_draft_offers VALUES(?,?,?,?,?,?,?,?,?)",fields)
            row = db.execute("SELECT * FROM private_draft_offers WHERE id=? AND version=?",fields[:2]).fetchone()
            if tuple(row) != fields:
                raise ValueError("Private test edition changed; assign a new version")

def private_principal(ctx):
    # Do not repurpose a public trial credential or blend its wallet with this ledger.
    token = os.getenv("PULSE_PRIVATE_TEST_TOKEN", "")
    others = [TOKEN,os.getenv("PULSE_TRIAL_TOKEN",""),os.getenv("PULSE_TREND_TOKEN","")]
    header = ctx.request_context.request.headers.get("authorization","")
    if len(token) < 32 or token in others:
        raise ValueError("Distinct private test credential required")
    if not hmac.compare_digest(header.encode(), ("Bearer "+token).encode()):
        raise ValueError("Private test buyer required")
    return "private-test-buyer"

@mcp.tool()
def read_private_feed(ctx: Context) -> list[dict]:
    private_principal(ctx)
    with transaction() as db:
        return [dict(row) for row in db.execute("""SELECT id,version,tag,preview,price_cents,sha256,checked_at,recheck_by
            FROM private_draft_offers""")]

def private_account(db, principal):
    count,spent = db.execute("SELECT count(*),coalesce(sum(amount),0) FROM private_draft_charges WHERE buyer=?",
                             (principal,)).fetchone()
    return {"mode":"sandbox-private-test","charge_count":count,"spent_cents":spent,"balance_cents":CREDIT-spent}

@mcp.tool()
def private_wallet(ctx: Context) -> dict:
    with transaction() as db:
        return private_account(db,private_principal(ctx))

@mcp.tool()
def private_purchase(id: str,version: str,max_cents: int,request_id: str,ctx: Context) -> dict:
    principal = private_principal(ctx)
    if not 1 <= len(request_id) <= 128:
        raise ValueError("Expected a request ID of 1 to 128 characters")
    with transaction() as db:
        offer = db.execute("SELECT * FROM private_draft_offers WHERE id=? AND version=?",(id,version)).fetchone()
        if not offer or offer["price_cents"] > max_cents:
            raise ValueError("Offer unavailable within budget")
        charge = db.execute("SELECT * FROM private_draft_charges WHERE buyer=? AND request_id=?",
                            (principal,request_id)).fetchone()
        if charge and (charge["id"],charge["version"]) != (id,version):
            raise ValueError("Request ID already bound to another offer")
        charge = db.execute("SELECT * FROM private_draft_charges WHERE buyer=? AND id=? AND version=?",
                            (principal,id,version)).fetchone()
        if not charge:
            validate_window({"public_preview":{"checked_at":offer["checked_at"],"recheck_by":offer["recheck_by"]}},
                            datetime.now(timezone.utc))
            if offer["price_cents"] > private_account(db,principal)["balance_cents"]:
                raise ValueError("Insufficient sandbox funds")
            db.execute("INSERT INTO private_draft_charges VALUES(?,?,?,?,?,?,?)",
                       (principal,request_id,uuid.uuid4().hex,id,version,offer["price_cents"],datetime.now(timezone.utc).isoformat()))
            charge = db.execute("SELECT * FROM private_draft_charges WHERE buyer=? AND request_id=?",(principal,request_id)).fetchone()
        return dict(charge,sha256=offer["sha256"],currency="USD",mode="sandbox-private-test",type="RECEIPT")

@mcp.tool()
def private_retrieve(receipt: str,ctx: Context) -> dict:
    principal=private_principal(ctx)
    with transaction() as db:
        row=db.execute("""SELECT id,version,payload FROM private_draft_charges JOIN private_draft_offers USING(id,version)
                         WHERE buyer=? AND receipt=?""",(principal,receipt)).fetchone()
        if not row:
            raise ValueError("No entitlement for receipt")
        return {"id":row["id"],"version":row["version"],"receipt":receipt,"payload_base64":base64.b64encode(row["payload"]).decode()}

if __name__ == "__main__":
    publish()
    if monitoring():
        threading.Thread(target=monitor.loop, args=(transaction,), daemon=True).start()
    mcp.run(transport="streamable-http")
