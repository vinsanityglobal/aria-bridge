# ARIA Pulse MCP feed pilot

A standalone seller publishes two free previews on startup. An independent policy-based buyer looks for #PS5-US with a 100-cent ceiling. The seller issues one sandbox receipt and serves the immutable bytes identified by its SHA-256. The PS5 edition is a public methodology specimen. Never put paid production content in this repository.

## Run a fresh trial

With Python 3.12 and curl, run the following from pulse_pilot.

    python -m venv .venv
    . .venv/bin/activate
    pip install -r requirements.txt
    ./demo.sh

The script starts the seller on loopback, provisions a temporary 200-cent wallet, runs the separate buyer, prints its trace, then removes the trial. Set PULSE_BUDGET_CENTS=50 for a trial in which both offers are skipped. To run against staging, export the staging service's PULSE_BUYER_TOKEN and run:

    python buyer.py https://pulse-feed-staging.up.railway.app/mcp

Anyone can read GET /feed.json or call the read_feed MCP tool. Purchase, wallet and retrieve require the configured test buyer credential. The pilot models one buyer and one funded wallet. Repeated runs against the same wallet recover the first receipt for that edition. No payment processor is contacted.

## Delivery boundary

Bridge main.py provides authenticated recall and interpretation. Foundry hands completed artifacts back to the tenant for storage. The previous Pulse PS5 observations remained research-only. This pilot starts at the tenant publication boundary with an explicitly staged specimen. The process has its own MCP endpoint, credentials, and persistent ledger.

Publication rejects changed bytes or terms at an existing ID/version. Purchases execute in a single SQLite write transaction. Unique constraints bind each original request and each purchased edition to its buyer. The charge is the authoritative ledger entry, so receipt creation and debit commit together. Retrieval joins that receipt to the purchased version. Staging requires a single seller replica with the volume mounted at /data.
