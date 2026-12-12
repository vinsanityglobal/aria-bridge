"""Reconcile the 2026 US online holiday edition with its two published sources."""
import hashlib
import json
import logging
import re
import time
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from urllib.request import Request, urlopen

KEY = ("us-holiday-online", "2026-12-09.1")
URLS = ("https://news.adobe.com/news/2026/09/adobe-us-holiday-shopping-season-to-hit-record",
        "https://news.adobe.com/news/2026/12/us-cyber-monday-hits-record")
INTERVAL = 6 * 3600


class Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def extract(raw, index):
    parser = Visible()
    parser.feed(raw.decode("utf-8"))
    text = " ".join(" ".join(parser.parts).split())
    date = ("September 28, 2026", "December 1, 2026")[index]
    if date not in text:
        raise ValueError("publication date")
    amount = r"\$(\d+(?:\.\d+)?) billion"
    growth = r"\s*, up (\d+(?:\.\d+)?)% YoY"
    patterns = {
        "Black Friday": r"Black Friday \(" + amount + (" online" if index else "") + growth,
        "Cyber Monday": (amount + " online on Cyber Monday" if index else
                         r"Cyber Monday \(Nov\. 30\).{1,190}?in a single day \(" + amount) + growth,
    }
    result = {}
    for day, pattern in patterns.items():
        matches = set(re.findall(pattern, text))
        if len(matches) != 1:
            raise ValueError("missing or conflicting data")
        result[day] = list(matches.pop())
    return result


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": "ARIA-Pulse/1.0 evidence verification"}), timeout=18) as r:
        if r.status != 200 or r.geturl() != url:
            raise ValueError("unexpected source")
        data = r.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("response too large")
        return data


def reconcile(payload, read=fetch):
    facts, changes, hashes = [], [], []
    for i, url in enumerate(URLS):
        evidence = payload["evidence"][i]
        if evidence["url"] != url:
            raise ValueError("source mismatch")
        raw = read(url)
        data = extract(raw, i)
        hashes.append(hashlib.sha256(raw).hexdigest())
        facts.append(data)
        for day, pair in data.items():
            for j, metric in enumerate(("usd_bn", "yoy_pct")):
                old = evidence["days"][day][j]
                if Decimal(pair[j]) != Decimal(old):
                    changes.append([evidence["stage"], day, metric, old, pair[j]])
    leads = [Decimal(f["Black Friday"][1])-Decimal(f["Cyber Monday"][1]) for f in facts]
    delta = leads[1]-leads[0]
    if delta != Decimal(payload["metrics"]["lead_change_pp"]):
        changes.append(["derived", "lead_change_pp"])
    return dict(status="changed" if changes else "verified", changes=changes,
                observations=facts, lead_change_pp=str(delta), source_sha256=hashes)


def check(transaction, read=fetch):
    with transaction() as db:
        row = db.execute("SELECT payload FROM offers WHERE id=? AND version=?", KEY).fetchone()
    if not row:
        return
    payload = json.loads(row[0])
    if datetime.now(timezone.utc) >= datetime.fromisoformat(payload["public_preview"]["recheck_by"]):
        return
    try:
        result = reconcile(payload, read)
    except Exception as exc:
        result = dict(status="unverified", error=type(exc).__name__)
    with transaction() as db:
        db.execute("INSERT INTO holiday_checks VALUES (?,?)",
                   (datetime.now(timezone.utc).isoformat(), json.dumps(result)))
    logging.info("Holiday evidence check %s", result["status"])


def status(db):
    rows = db.execute("SELECT checked, result FROM holiday_checks ORDER BY rowid DESC LIMIT 2").fetchall()
    if not rows:
        return {"status":"pending"}
    checked, data = rows[0]
    result = json.loads(data)
    now = datetime.now(timezone.utc)
    stamp = datetime.fromisoformat(checked)
    state = result["status"]
    if not stamp <= now < stamp + timedelta(hours=7):
        state = "overdue"
    offer = db.execute("SELECT payload FROM offers WHERE id=? AND version=?", KEY).fetchone()
    if offer and now >= datetime.fromisoformat(json.loads(offer[0])["public_preview"]["recheck_by"]):
        state = "expired"
    return dict(status=state, checked_at=checked, version=KEY[1], id=KEY[0],
                sources_checked=len(result.get("source_sha256", [])),
                previous_status=json.loads(rows[1][1])["status"] if len(rows)>1 else None,
                last_check=result["status"], error=result.get("error"))


def loop(transaction):
    while True:
        try:
            check(transaction)
        except Exception:
            logging.exception("Evidence monitor failed")
        time.sleep(INTERVAL)
