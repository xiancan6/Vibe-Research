# -*- coding: utf-8 -*-
"""把数据源装配成 Market + 策略对象。"""
import pandas as pd

from . import config as C
from .fundamentals import Fundamentals
from .market import Market, is_bj
from .strategies import FUND_IDS, MID_IDS, SHORT_IDS, build


def trading_days(src, start, end):
    ds = [d for d in src.trade_dates() if pd.Timestamp(start) <= d <= pd.Timestamp(end)]
    return pd.DatetimeIndex(ds)


def mid_universe(src):
    u = set()
    for idx in C.MID_LONG_UNIVERSE_INDEXES:
        try:
            u |= set(src.index_cons(idx))
        except Exception as e:
            print(f"  [成分股] {idx} 获取失败：{e}")
    return sorted(u)


def build_world(src, sids, run_start, run_end, log=print):
    """准备回测/日更所需的一切。返回 (market, {sid: strategy}, run_dates)。"""
    run_start, run_end = pd.Timestamp(run_start), pd.Timestamp(run_end)
    fetch_start = run_start - pd.Timedelta(days=C.HISTORY_CALENDAR_DAYS)
    all_dates = trading_days(src, fetch_start, run_end)
    run_dates = all_dates[all_dates >= run_start]
    if not len(run_dates):
        raise RuntimeError(f"{run_start.date()}~{run_end.date()} 没有交易日")

    sl = src.stock_list()
    names = dict(zip(sl["code"], sl["name"]))
    need_short = any(s in SHORT_IDS for s in sids)
    need_mid = any(s in MID_IDS for s in sids)
    mid_u = mid_universe(src) if need_mid else []
    if need_short and C.SHORT_UNIVERSE == "all":
        codes = [c for c in names if not (C.EXCLUDE_BJ and is_bj(c))]
        short_u = None
    else:
        codes = list(mid_u)
        short_u = mid_u if need_short else None
    codes = sorted(set(codes) | set(mid_u))
    log(f"[数据] 股票 {len(codes)} 只，行情区间 {fetch_start.date()} ~ {run_end.date()}")
    bars = src.hist_many(codes, fetch_start, run_end)
    bench = src.index_hist(C.BENCHMARK, fetch_start, run_end)
    m = Market(bars, names, all_dates, fetch_start, bench)

    F, industry = {}, {}
    if any(s in FUND_IDS for s in sids):
        log(f"[数据] 财报 {len(mid_u)} 只（中证800+中证1000 成分）")
        raw = src.financials_many(mid_u)
        F = {c: Fundamentals(r) for c, r in raw.items()}
        if "s5" in sids:
            industry = src.industry_map()
    strategies = {s: build(s, mid_u if mid_u else None, F, industry, short_u) for s in sids}
    return m, strategies, run_dates
