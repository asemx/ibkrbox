import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from ibkrbox.ibkrbox import box_trade, get_limit, get_rate

FIXTURE_CSV = (
    Path(__file__).resolve().parent / "fixtures" / "treasury_yield_curve_202612.csv"
)


def _mock_ib():
    ib = MagicMock()

    def qualify(*contracts):
        for idx, contract in enumerate(contracts):
            contract.conId = idx + 1
        return list(contracts)

    ib.qualifyContracts.side_effect = qualify
    return ib


class TestTreasuryIntegration(unittest.TestCase):
    def _assert_dry_run(self):
        ib = _mock_ib()
        expiry = (datetime.now() + timedelta(days=100)).strftime("%Y%m%d")
        exp_40d = (datetime.now() + timedelta(days=40)).strftime("%Y%m%d")
        buf = io.StringIO()

        with tempfile.TemporaryDirectory() as td, redirect_stdout(buf):
            rate = get_rate(expiry, show=True, cache_dir=td)
            short_rate = get_rate(exp_40d, show=False, cache_dir=td)
            limit = get_limit(expiry, rate + 0.30, 5300.0, 5800.0)
            trade = box_trade(ib, expiry, 5300.0, 5800.0, limit, show=True, max=limit)

        output = buf.getvalue()
        self.assertIsNone(trade)
        self.assertGreater(rate, 0.0)
        self.assertIsInstance(short_rate, float)
        self.assertGreater(short_rate, 0.0)
        self.assertGreater(limit, 0.0)
        self.assertIn("1.5 Month", output)
        self.assertIn("selected treasury rate:", output)
        self.assertIn("Box Legs:", output)
        self.assertIn("Lend ", output)
        ib.placeOrder.assert_not_called()
        return rate, short_rate

    def test_dry_run_csv_fixture(self):
        with patch("ibkrbox.ibkrbox.TREASURY_RATES_URL", FIXTURE_CSV.as_uri()):
            rate, short_rate = self._assert_dry_run()
        self.assertEqual(rate, 4.47)
        self.assertEqual(short_rate, 4.32)

    @unittest.skipUnless(
        os.getenv("RUN_NETWORK_TESTS"),
        "requires external network access (set RUN_NETWORK_TESTS=1)",
    )
    def test_dry_run_live_rates(self):
        self._assert_dry_run()


if __name__ == "__main__":
    unittest.main()
