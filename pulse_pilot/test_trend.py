import os
import tempfile
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import trend
import buyer

class Trial(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, {"PULSE_BUYER_TOKEN": "a"*32}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        import seller
        self.s = seller
        db = patch.object(seller, "DB", folder.name + "/test.db")
        db.start()
        self.addCleanup(db.stop)
        identity = patch.object(seller, "buyer", return_value="test")
        self.actor = identity.start()
        self.addCleanup(identity.stop)
        self.item = trend.build()
        self.window = self.item["aip"]["public_preview"]
        self.args = (self.item["id"], self.item["version"], 50, "test-id", None)

    def publish(self):
        os.environ["PULSE_TREND_EDITION"] = json.dumps(self.item)
        self.s.publish()

    def test_bad_windows(self):
        for end in ("missing", None, "2026-12-09T11:19:00", "2001-01-01T00:00:00Z"):
            self.window["recheck_by"] = end
            self.assertFalse(buyer.current(self.window))
            with self.assertRaises(ValueError):
                self.s.validate_window(self.item["aip"], datetime.now(timezone.utc))

    def test_expiry_blocks_new_sales_only(self):
        self.publish()
        with patch.object(self.s, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromisoformat(self.window["checked_at"])
            receipt = self.s.purchase(*self.args)
            clock.now.return_value = datetime.fromisoformat(self.window["recheck_by"])
            self.assertEqual(receipt, self.s.purchase(*self.args))
            self.s.retrieve(receipt["receipt"], None)
            self.actor.return_value = "other"
            with self.assertRaisesRegex(ValueError, "window"):
                self.s.purchase(*self.args)
            with self.assertRaisesRegex(ValueError, "entitlement"):
                self.s.retrieve(receipt["receipt"], None)
            self.assertEqual(self.s.wallet(None)["charge_count"], 0)

    def test_budget_and_immutable_terms(self):
        self.publish()
        with self.assertRaisesRegex(ValueError, "budget"):
            self.s.purchase(*self.args[:2], 49, "x", None)
        self.assertEqual(self.s.wallet(None)["charge_count"], 0)
        self.item["price_cents"] = 51
        with self.assertRaisesRegex(ValueError, "version"):
            self.publish()

    def test_metrics(self):
        metrics = self.item["aip"]["metrics"]
        self.assertEqual(metrics["lead_change_pp"], "-1.4")
        self.assertEqual(metrics["above_forecast_usd_bn"], {"Black Friday":"0.2","Cyber Monday":"0.5"})

    def test_evidence_changes_do_not_revoke_paid_access(self):
        import monitor
        os.environ["PULSE_VERIFY_HOLIDAY"] = "1"
        self.publish()
        real_now = datetime.fromisoformat("2026-12-11T14:00:00Z")
        with patch.object(monitor, "datetime", wraps=datetime) as clock, patch.object(self.s, "datetime", wraps=datetime) as sale:
            clock.now.return_value = sale.now.return_value = real_now
            with self.assertRaisesRegex(ValueError, "verification"):
                self.s.purchase(*self.args)
            sample = {monitor.URLS[0]: b"September 28, 2026 Cyber Monday (Nov. 30) test in a single day ($15.1 billion, up 6.2% YoY) Black Friday ($12.9 billion, up 9.2% YoY)",
                      monitor.URLS[1]: b"December 1, 2026 $15.6 billion online on Cyber Monday, up 9.5% YoY Black Friday ($13.1 billion online, up 11.1% YoY)"}
            monitor.check(self.s.transaction, sample.get)
            receipt = self.s.purchase(*self.args)
            sample[monitor.URLS[1]] = sample[monitor.URLS[1]].replace(b"11.1%", b"10.8%")
            monitor.check(self.s.transaction, sample.get)
            self.assertEqual(self.s.previews()[-1]["verification"]["status"], "changed")
            self.assertEqual(receipt, self.s.purchase(*self.args))
            self.s.retrieve(receipt["receipt"], None)
            self.actor.return_value = "second"
            with self.assertRaisesRegex(ValueError, "verification"):
                self.s.purchase(*self.args)
            monitor.check(self.s.transaction, lambda url: b"unavailable")
            self.assertEqual(self.s.previews()[-1]["verification"]["status"], "unverified")
            with self.assertRaisesRegex(ValueError, "verification"):
                self.s.purchase(*self.args)
            self.assertEqual(self.s.wallet(None)["charge_count"], 0)
            clock.now.return_value = datetime.fromisoformat("2026-12-11T21:01:00Z")
            self.assertEqual(self.s.previews()[-1]["verification"]["status"], "overdue")
