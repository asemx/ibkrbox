import io
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pandas as pd

from ibkrbox.ibkrbox import box_trade, get_rate


def _qualify_contracts(*contracts):
    for idx, contract in enumerate(contracts):
        contract.conId = idx + 1
    return list(contracts)


class TestIbkrbox(unittest.TestCase):
    def test_get_rate_csv_and_pickle_cache(self):
        real_read_csv = pd.read_csv
        csv_data = (
            "Date,1 Mo,2 Mo,3 Mo,4 Mo,6 Mo,1 Yr,2 Yr,3 Yr,5 Yr,7 Yr\n"
            "12/09/2026,4.5,4.5,4.4,4.3,4.2,4.1,4.0,4.0,4.1,4.2\n"
        )
        expiry = (datetime.now() + timedelta(days=120)).strftime("%Y%m%d")

        with (
            tempfile.TemporaryDirectory() as td,
            patch("ibkrbox.ibkrbox.platform.system", return_value="Linux"),
            patch("ibkrbox.ibkrbox.tempfile.gettempdir", return_value=td),
            patch(
                "ibkrbox.ibkrbox.pd.read_csv",
                side_effect=lambda _url: real_read_csv(io.StringIO(csv_data)),
            ) as mock_read_csv,
        ):
            rate_from_csv = get_rate(expiry, show=False)
            rate_from_cache = get_rate(expiry, show=False)

        self.assertEqual(mock_read_csv.call_count, 1)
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
