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

## Dated sandbox editions

The seller can receive one operator-prepared edition in the staging service variable
PULSE_STAGING_EDITION (the catalog entry format). It persists each immutable edition
in the same ledger as the original pilot. Only the explicitly public preview fields
are copied to the feed. Keep the research payload and buyer trace outside the public
repository. A second optional staging credential, PULSE_TRIAL_TOKEN, identifies a
separate sandbox wallet for the edition trial.

For a dated offer the demo buyer defaults to ZIP 33547, considers newer research
first, and skips coverage mismatches and expired editions. Override PULSE_TARGET_ZIP
or PULSE_BUDGET_CENTS to exercise rejection. After expiry use the original receipt
to retrieve purchased historical evidence. The six-hour cutoff is a research policy.

## Historical holiday comparison

Run from pulse_pilot with the dependencies above installed.

    python -m unittest -v test_trend
    export PULSE_TAG='#HolidayShopping-US'
    export PULSE_TREND_EDITION="$(python trend.py)"
    sh demo.sh
    PULSE_BUDGET_CENTS=49 sh demo.sh

The edition compares manually transcribed Adobe forecast and reported figures.
It is public evaluation material. The dates are fixed. After December 16 at
11:19 UTC the buyer skips it and the server refuses new purchases. Existing
buyers can recover receipts and bytes. Review sources and issue a new version
for future trials. The unit tests use a fixed clock for the boundary.

On isolated staging, set PULSE_TREND_EDITION to the JSON and PULSE_TREND_TOKEN
to a unique random credential. Pass that credential to buyer.py as
PULSE_BUYER_TOKEN. The trend buyer has a separate 200-cent sandbox wallet.
No processor, LLM, automatic source collection or Kernel call is involved.
The buyer recomputes the growth spread change after retrieval. A correct
calculation demonstrates data use, not willingness to pay.

## Verify the published holiday edition

Set PULSE_VERIFY_HOLIDAY=1 on the single-replica staging seller to re-read
the two public Adobe releases on startup and every six hours until expiry.
The monitor covers only us-holiday-online 2026-12-09.1. It reconciles eight
figures and the difference between the two growth spreads. SQLite records
the extracted facts, source hashes, changes and check times. GET /evidence.json
and the free MCP feed expose status without revealing the paid observations.
Pending, failed, changed or overdue checks block new sales. A check becomes
overdue after seven hours. Prior receipts still work. The original expiry
remains in force. There is no automatic extension, replacement or repricing.

For changes, review the underlying figures and create a separate edition
with its own interpretation and monitoring scope. The parser is specific to
the wording of these two reports. A formatting change can suspend sales.
The historical demo still runs offline by default. Run python -m unittest
-v test_trend for simulated revision, source outage and entitlement tests.
