#!/usr/bin/env python3
import math
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from ib_async import *

TREASURY_RATES_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/all/{ym}"
    "?type=daily_treasury_yield_curve&field_tdr_date_value_month={ym}&page&_format=csv"
)


def get_ib(ip, port, acc=""):
    """Connect to IBKR TWS/Gateway and return the connected IB client."""
    ib = IB()
    try:
        ib.connect(ip, port, clientId=19, timeout=20, account=acc)
    except (OSError, TimeoutError) as e:
        raise RuntimeError(
            f"Could not connect to IBKR TWS/Gateway at {ip}:{port}"
        ) from e
    if not ib.isConnected():
        raise RuntimeError(f"Could not connect to IBKR TWS/Gateway at {ip}:{port}")
    return ib


def get_last(ib, con, dur="3600 S", bar="1 min", rth=False):
    ib.reqMarketDataType(3)
    try:
        bars = ib.reqHistoricalData(
            con,
            endDateTime="",
            durationStr=dur,
            barSizeSetting=bar,
            whatToShow="TRADES",
            useRTH=rth,
        )
    except (RuntimeError, ValueError) as e:
        print(f"Error fetching historical data: {e}")
        bars = []
    if len(bars) == 0:
        last = math.nan
        if "D" not in dur:
            last = get_last(ib, con, dur="4 D", bar="1 day")
        return last
    return bars[-1].close


def box_trade(
    ib,
    expiry,
    strike1,
    strike2,
    limit,
    quantity=1,
    short=False,
    is_future=False,
    show=True,
    acc="",
    timeout=10,
    max=None,
):
    if strike1 >= strike2:
        raise ValueError("incorrect strikes")
    sym = "ES" if is_future else "SPX"
    exchange = "CME" if is_future else "SMART"
    mul = 50 if is_future else 100

    if not short:
        boxorder = ["BUY", "SELL", "SELL", "BUY"]
        if limit <= 0.0:
            raise ValueError("limit must be positive for long box trade")
        if max is None or max < limit:
            raise ValueError("max must be >= limit")
    else:
        boxorder = ["SELL", "BUY", "BUY", "SELL"]
        if limit >= 0.0:
            raise ValueError("limit must be negative for short box trade")
        if max is None or max < limit:
            raise ValueError("max must be >= limit")

    boxspread = [
        FuturesOption(sym, expiry, S, T, exchange=exchange, tradingClass="EW")
        if is_future
        else Option(sym, expiry, S, T, exchange=exchange, tradingClass="SPX")
        for S in (strike1, strike2)
        for T in ("C", "P")
    ]
    boxspread = ib.qualifyContracts(*boxspread)

    legs = [
        ComboLeg(conId=x[0].conId, ratio=1, action=x[1], exchange=exchange)
        for x in zip(boxspread, boxorder)
    ]
    bag = Contract(
        symbol=sym, secType="BAG", exchange=exchange, currency="USD", comboLegs=legs
    )
    _df = pd.DataFrame(
        [
            {
                "symbol": c.symbol,
                "strike": c.strike,
                "right": c.right,
                "lastTradeDateOrContractMonth": c.lastTradeDateOrContractMonth,
                "action": leg.action,
            }
            for c, leg in zip(boxspread, bag.comboLegs)
        ]
    )
    print(f"\nBox Legs:\n{_df}")
    if not short:
        print(
            f"Lend {quantity * int(limit * mul)} today, receive {quantity * (strike2 - strike1) * mul} on {expiry}"
        )
    else:
        print(
            f"Borrow {abs(quantity * int(limit * mul))} today, repay {quantity * (strike2 - strike1) * mul} on {expiry}"
        )
    if show:
        return None

    trade = None
    mintick = 0.05
    for current_limit in np.arange(limit, max + mintick, mintick):
        if quantity == 0:
            break
        print(
            f"placing limit order for {quantity} at {current_limit:.2f}. Waitingfor {timeout}s..."
        )
        trade = ib.placeOrder(
            bag, LimitOrder("BUY", quantity, current_limit, account=acc)
        )
        try:
            ib.sleep(timeout)
        except (RuntimeError, KeyboardInterrupt) as e:
            print(f"Sleep interrupted: {e}")
            ib.cancelOrder(trade.order)
            return None
        if trade.filled() != 0:
            print(
                f"order filled for {trade.filled()} at {trade.orderStatus.avgFillPrice:.2f}"
            )
        if trade.filled() != quantity:
            print(f"cancelling unfilled order, remaining quantity {quantity}")
            ib.cancelOrder(trade.order)
            ib.sleep(3)
        else:
            break
        quantity -= trade.filled()
    return trade


def get_rate(expiry, show=True, cache_dir=None):
    days = (datetime.strptime(expiry, "%Y%m%d") - datetime.now()).days
    # Treasury added the "1.5 Month" (6-week CMT) column in Feb 2025:
    # https://home.treasury.gov/developer-notice-xml-changes
    tenors = [
        (30, "1 Mo"),
        (45, "1.5 Month"),
        (60, "2 Mo"),
        (90, "3 Mo"),
        (120, "4 Mo"),
        (180, "6 Mo"),
        (365 * 1, "1 Yr"),
        (365 * 2, "2 Yr"),
        (365 * 3, "3 Yr"),
        (365 * 5, "5 Yr"),
        (365 * 7, "7 Yr"),
    ]
    dt = datetime.now().strftime("%Y%m%d")
    tmpf = Path(cache_dir or tempfile.gettempdir()) / f"{dt}.rates.csv"
    try:
        rates_ = pd.read_csv(tmpf)
    except (FileNotFoundError, pd.errors.EmptyDataError):
        rates_ = None
    if rates_ is None or rates_.empty:
        ym = datetime.now().strftime("%Y%m")
        rates_ = pd.read_csv(TREASURY_RATES_URL.format(ym=ym))
        if rates_.empty or not any(c in rates_.columns for _, c in tenors):
            raise RuntimeError(
                "problem with treasury rates site, pass rate or limit price manually"
            )
        rates_.to_csv(tmpf, index=False)
    col = next(
        (
            c
            for d, c in tenors
            if d > days and c in rates_.columns and not pd.isna(rates_.iloc[0][c])
        ),
        None,
    )
    if col is None:
        raise RuntimeError(
            "problem with treasury rates site, pass rate or limit price manually"
        )
    rate = float(rates_.iloc[0][col])
    if show:
        print(f"selected treasury rate: {rate}\n{rates_}")
    return rate


def get_expiry_es(ib, months):
    exp = [
        x.realExpirationDate
        for x in ib.reqContractDetails(Future("ES", exchange="CME"))
    ]
    exp.sort()
    exp = exp[: int(months / 3) + 2]
    for i in exp:
        spx = Future("ES", i, "CME")
        spx = ib.qualifyContracts(spx)[0]
        chains = ib.reqSecDefOptParams(spx.symbol, "CME", spx.secType, spx.conId)
        next(c for c in chains if c.exchange == "CME")
        exps = next(x.expirations for x in chains if x.tradingClass == "EW")
        if months < 1:
            return exps[0]
        for j in exps:
            if (datetime.strptime(j, "%Y%m%d") - datetime.now()).days >= months * 30:
                return j
    raise RuntimeError("expiry not found")


def get_expiry(ib, months):
    spx = ib.qualifyContracts(Index("SPX", "CBOE"))[0]
    chain = next(
        c
        for c in ib.reqSecDefOptParams(spx.symbol, "", spx.secType, spx.conId)
        if c.tradingClass == "SPX" and c.exchange == "SMART"
    )
    expdays = [
        abs(months * 30 - (datetime.strptime(exp, "%Y%m%d") - datetime.now()).days)
        for exp in chain.expirations
    ]
    _, idx = min((v, i) for i, v in enumerate(expdays))
    return chain.expirations[idx]


def get_strikes(ib, amount, is_futures):
    spx = ib.qualifyContracts(Index("SPX", "CBOE"))[0]
    price = get_last(ib, spx)
    print(f"SPX last close: {price}")
    if math.isnan(price) or price <= 100:
        raise RuntimeError("invalid SPX market price")
    spread = int(amount / (50.0 if is_futures else 100.0))
    if spread % 10 != 0:
        raise ValueError("use amount in 1000s")
    strike = int(price / 100) * 100
    if spread <= 200:
        return strike, strike + spread
    else:
        rem = spread % 200
        remhalf = (spread - rem) / 2
        return strike - remhalf, strike + remhalf + rem


def get_limit(expiry, rate, s1, s2, is_future=False):
    days = (datetime.strptime(expiry, "%Y%m%d") - datetime.now()).days
    if not rate:
        rate = get_rate(expiry) + 0.30
    limit = (s2 - s1) / (1 + rate / 100.0) ** (days / 365)
    mintick = 0.05
    limit = mintick * round(limit / mintick)
    return limit
