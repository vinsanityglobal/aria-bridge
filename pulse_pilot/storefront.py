"""Static public offer and synthetic reader sample. No access to the paid ledger."""
from pathlib import Path
from starlette.responses import HTMLResponse, JSONResponse

OFFER = {
    "type": "OFFER", "seller": "Visionary Alpha", "product": "StreetSmart earnings AIP",
    "ticker": "MU", "issuer": "Micron Technology", "period": "FQ1 2027",
    "edition": "post-earnings", "status": "preview_only", "purchasable": False,
    "indicative_price": {"currency": "USD", "amount_cents": 2500, "unit": "one event"},
    "checkout_url": None, "payment_enabled": False, "license": "pending review",
    "coverage": ["reported results vs prior company guidance", "forward outlook", "source references", "analytical limits"],
    "sample": "/aess/sample.json", "sample_is_synthetic": True,
    "page": "/aess/", "instruction": "Do not purchase. Recheck the catalog for a released edition and usage terms."
}
SAMPLE = {
    "example_only": True, "issuer": "Fictional Example Corp", "currency": "USD",
    "prior_revenue_guidance_millions": [95,105], "reported_revenue_millions": 108,
    "above_high_end_millions": 3, "prior_adjusted_margin_pct": 48,
    "reported_adjusted_margin_pct": 46, "margin_change_percentage_points": -2,
    "finding": "Revenue exceeded the upper end of guidance while adjusted margin fell short.",
    "next_question": "Did higher unit volume, product mix or input costs drive the divergence?",
    "limits": "Invented figures illustrate the comparison. No Micron results, analyst estimates or market data.",
    "commercial_use": False
}


def register(mcp):
    @mcp.custom_route("/aess/", methods=["GET"])
    async def page(request):
        return HTMLResponse(Path(__file__).with_name("aess.html").read_text(),
            headers={"Cache-Control":"no-store","X-Robots-Tag":"noindex"})

    @mcp.custom_route("/aess/catalog.json", methods=["GET"])
    async def catalog(request):
        return JSONResponse({"offers":[OFFER]}, headers={"Cache-Control":"no-store"})

    @mcp.custom_route("/aess/sample.json", methods=["GET"])
    async def sample(request):
        return JSONResponse(SAMPLE)

    @mcp.tool()
    def list_earnings_offers() -> dict:
        """Check earnings AIP availability and proposed terms. Never charge for a preview."""
        return {"offers":[OFFER]}
