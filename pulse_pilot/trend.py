"""Build a sandbox edition from two manually verified, comparable US observations."""
import json
from decimal import Decimal

def build():
    sources = [
        ("2026-09-28", "https://news.adobe.com/news/2026/09/adobe-us-holiday-shopping-season-to-hit-record",
         {"Black Friday": ["12.9","9.2"], "Cyber Monday": ["15.1","6.2"]}),
        ("2026-12-01", "https://news.adobe.com/news/2026/12/us-cyber-monday-hits-record",
         {"Black Friday": ["13.1","11.1"], "Cyber Monday": ["15.6","9.5"]}),
    ]
    prior, actual = [s[2] for s in sources]
    def gap(data):
        return Decimal(data["Black Friday"][1]) - Decimal(data["Cyber Monday"][1])
    results = {day: str(Decimal(actual[day][0])-Decimal(prior[day][0])) for day in actual}
    delta = gap(actual)-gap(prior)
    item = dict(id="us-holiday-online", version="2026-12-09.1", tag="#HolidayShopping-US",
                price_cents=50, preview="US online spending, Black Friday vs Cyber Monday 2026. Did the forecast growth lead hold? Includes forecast errors and limits.")
    item["aip"] = dict(type="RESULT", id=item["id"], version=item["version"],
        classification="historical sandbox research", rights="pilot evaluation only",
        public_preview=dict(checked_at="2026-12-09T11:19:00Z",recheck_by="2026-12-16T11:19:00Z",
                            coverage="US e-commerce, Nov 27 and Nov 30, 2026. Historical comparison only."),
        evidence=[dict(stage=stage,published=date,url=url,days=data)
                  for stage,(date,url,data) in zip(("forecast","reported"),sources)],
        units="Each pair is [online spend in USD billions, year-over-year growth in percent].",
        metrics=dict(above_forecast_usd_bn=results,forecast_growth_lead_pp=str(gap(prior)),
                     actual_growth_lead_pp=str(gap(actual)),lead_change_pp=str(delta)),
        finding=f"Black Friday grew faster, but its lead narrowed from {gap(prior)} to {gap(actual)} percentage points versus forecast. Cyber Monday had higher sales and the larger dollar upside.",
        implication="Keep Cyber Monday in the campaign review. Faster Black Friday growth alone does not establish a shift of purchases away from Monday.",
        confidence="High for arithmetic on rounded Adobe figures. Both reports share one provider.",
        limits="No causal attribution, store sales, SKU availability, ad returns or December forecast. Recalculate if Adobe revises either series.")
    return item

if __name__ == "__main__":
    print(json.dumps(build(),separators=(",",":")))
