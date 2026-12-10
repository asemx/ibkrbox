import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from ibkrbox.ibkrbox import box_trade, get_rate


def _qualify_contracts(*contracts):
    for idx, contract in enumerate(contracts):
        contract.conId = idx + 1
    return list(contracts)


class TestIbkrbox(unittest.TestCase):
    def test_get_rate_legacy_csv_and_cache(self):
        csv_data = (
            "Date,1 Mo,2 Mo,3 Mo,4 Mo,6 Mo,1 Yr,2 Yr,3 Yr,5 Yr,7 Yr\n"
            "12/09/2026,4.5,4.5,4.4,4.3,4.2,4.1,4.0,4.0,4.1,4.2\n"
        )
        expiry = (datetime.now() + timedelta(days=100)).strftime("%Y%m%d")

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "legacy.csv"
            src.write_text(csv_data)
            with patch("ibkrbox.ibkrbox.TREASURY_RATES_URL", src.as_uri()):
                rate_from_csv = get_rate(expiry, show=False, cache_dir=td)
                src.unlink()
                rate_from_cache = get_rate(expiry, show=False, cache_dir=td)

        self.assertEqual(rate_from_csv, 4.3)
        self.assertEqual(rate_from_cache, 4.3)

    def test_box_trade_dry_run_dataframe_interop(self):
        ib = MagicMock()
        ib.qualifyContracts.side_effect = _qualify_contracts

        trade = box_trade(
            ib,
            expiry="20991218",
            strike1=5500,
            strike2=6000,
            limit=490.0,
            quantity=1,
            short=False,
            is_future=False,
            show=True,
            max=490.0,
        )

        self.assertIsNone(trade)
        ib.placeOrder.assert_not_called()


if __name__ == "__main__":
    unittest.main()
