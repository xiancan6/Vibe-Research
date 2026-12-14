# -*- coding: utf-8 -*-
"""离线测试：python -m pytest tests -q（在 a_share_5_strategies 目录下）。"""
import datetime as dt
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_source import FakeSource  # noqa: E402
from five_strategies import config as C  # noqa: E402
from five_strategies.account import Account  # noqa: E402
from five_strategies.fundamentals import Fundamentals, _single_quarter  # noqa: E402
from five_strategies.market import buy_cost, lots_affordable, sell_cost  # noqa: E402


@pytest.fixture(scope="module")
def src():
    return FakeSource()


def test_fees():
    assert buy_cost(10000) == pytest.approx(5 + 0.1)              # 佣金最低5元
    assert sell_cost(100000) == pytest.approx(25 + 1 + 50)
    assert lots_affordable(1000, 10.5) == 0                       # 不足一手
    sh = lots_affordable(33333, 10)
    assert sh % 100 == 0 and sh * 10 + buy_cost(sh * 10) <= 33333


def test_single_quarter():
    rd = pd.Series(pd.to_datetime(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]))
    q = _single_quarter(pd.Series([1, 3, 6, 10.0]), rd)
    assert list(q.values) == [1, 2, 3, 4]


def test_notice_date_respected(src):
    f = Fundamentals(src.financials(src.codes[0]))
    a = f.available("2026-05-01")
    assert (a["notice"] < pd.Timestamp("2026-05-01")).all()
    assert a.index[-1] < pd.Timestamp("2026-03-31") or a["notice"].iloc[-1] < pd.Timestamp("2026-05-01")


def test_account_t1_and_pnl():
    a = Account("x", "x")
    d = pd.Timestamp("2026-12-08")
    assert a.buy(d, "600000", "n", 10.0, 1000, "t")
    pnl = a.sell(d + pd.Timedelta(days=1), "600000", 11.0, 1000, "t")
    assert pnl == pytest.approx(1000 - buy_cost(10000) - sell_cost(11000))


def test_backtest_and_daily(src, tmp_path, monkeypatch):
    monkeypatch.setattr(C, "STATE_DIR", str(tmp_path / "acc"))
    monkeypatch.setattr(C, "REPORT_DIR", str(tmp_path / "rep"))
    monkeypatch.setattr(C, "BACKTESTS", [
        dict(tag="上周", start="2026-12-07", end="2026-12-11", sids=["s1", "s2", "s3", "s4", "s5"]),
        dict(tag="近6个月", start="2026-06-12", end="2026-12-11", sids=["s1", "s2", "s3", "s4", "s5"]),
    ])
    from five_strategies.backtest import run_all
    path, results, m = run_all(src, out_dir=str(tmp_path / "rep"), log=lambda *a: None)
    text = open(path, encoding="utf-8").read()
    assert "近6个月" in text
    six = results[1][2]
    for sid, a in six.items():
        n_buy = sum(t["side"] == "买入" for t in a.trades)
        print(sid, a.name, "买", n_buy, "卖", sum(t["side"] == "卖出" for t in a.trades),
              "净值", a.nav[-1][1], "放弃", len(a.skips))
        assert n_buy > 0, f"{a.name} 半年没有任何买入，逻辑可能有误"
        assert a.cash >= -1e-6
        for t in a.trades:   # 不买 ST
            assert "ST" not in m.names.get(t["code"], "")
    # T+1：任何卖出日都晚于该笔买入日
    for a in six.values():
        last_buy = {}
        for t in a.trades:
            if t["side"] == "买入":
                last_buy[t["code"]] = t["date"]
            else:
                assert t["date"] > last_buy[t["code"]]
    # 尾盘法最长持有 3 天
    a1 = six["s1"]
    bd = {}
    for t in a1.trades:
        if t["side"] == "买入":
            bd[t["code"]] = m.i(pd.Timestamp(t["date"]))
        else:
            assert m.i(pd.Timestamp(t["date"])) - bd[t["code"]] <= C.S1["max_hold_days"] + 2
    # 神奇公式持仓 ≤ 20，且不含“银行”
    a5 = six["s5"]
    assert 0 < len(a5.positions) <= 20
    ind = src.industry_map()
    assert all(ind[c] != "银行" for c in a5.positions)

    # 每日：首次从 LIVE_START_DATE 开始，补跑，重复运行不重复记账
    from five_strategies.daily import run_daily
    monkeypatch.setattr(C, "LIVE_START_DATE", "2026-12-14")
    now = dt.datetime(2026, 12, 16, 17, 30)
    p = run_daily(src, now=now, log=lambda *a: None)
    assert p and os.path.exists(p)
    acc = Account.load("s1", "x", C.STATE_DIR)
    assert acc.last_date == "2026-12-16" and len(acc.nav) == 3
    run_daily(src, now=now, log=lambda *a: None)
    acc2 = Account.load("s1", "x", C.STATE_DIR)
    assert len(acc2.nav) == 3 and len(acc2.trades) == len(acc.trades)
    run_daily(src, now=dt.datetime(2026, 12, 17, 18, 0), log=lambda *a: None)
    assert Account.load("s1", "x", C.STATE_DIR).last_date == "2026-12-17"
    # 15:30 之前运行，按上一交易日
    from five_strategies.daily import target_date
    assert target_date(src, dt.datetime(2026, 12, 18, 10, 0)) == pd.Timestamp("2026-12-17")
