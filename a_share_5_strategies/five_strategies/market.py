# -*- coding: utf-8 -*-
"""行情面板 + 交易规则（涨跌停、上市天数、停牌、费用）。"""
import math

import numpy as np
import pandas as pd

from . import config as C

FIELDS = ["open", "high", "low", "close", "vol", "amount", "pct", "turnover"]


def board_limit(code):
    if code.startswith(("300", "301", "688", "689")):
        return C.LIMIT_GEM_STAR
    return C.LIMIT_MAIN


def is_bj(code):
    return code.startswith(("4", "8", "92"))


def buy_cost(amount):
    comm = max(amount * C.COMMISSION_RATE, C.COMMISSION_MIN)
    return comm + amount * C.TRANSFER_FEE_RATE


def sell_cost(amount):
    comm = max(amount * C.COMMISSION_RATE, C.COMMISSION_MIN)
    return comm + amount * (C.TRANSFER_FEE_RATE + C.STAMP_DUTY_RATE)


def lots_affordable(cash, price):
    """在 cash 内最多能买多少股（整手，含费用）。"""
    if price <= 0 or cash <= 0:
        return 0
    lots = int(cash // (price * C.LOT_SIZE))
    while lots > 0:
        amt = lots * C.LOT_SIZE * price
        if amt + buy_cost(amt) <= cash + 1e-6:
            return lots * C.LOT_SIZE
        lots -= 1
    return 0


class Market:
    """dates × codes 的面板。停牌日为 NaN。"""

    def __init__(self, bars: dict, names: dict, dates, fetch_start, benchmark: pd.DataFrame):
        self.dates = pd.DatetimeIndex(dates)
        self.codes = sorted(c for c, df in bars.items() if df is not None and len(df))
        self.names = names
        self.didx = {d: i for i, d in enumerate(self.dates)}
        self.p = {}
        for f in FIELDS:
            self.p[f] = pd.DataFrame({c: bars[c][f] for c in self.codes}, index=self.dates, columns=self.codes) \
                if self.codes else pd.DataFrame(index=self.dates)
            self.p[f] = self.p[f].reindex(self.dates)
        self.O, self.H, self.L, self.Cl = (self.p[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        self.V = self.p["vol"].to_numpy(float)
        self.col = {c: j for j, c in enumerate(self.codes)}
        # 上一有效收盘（停牌跨日）
        self.prev_close = self.p["close"].ffill().shift(1).to_numpy(float)
        self.limit = np.array([board_limit(c) for c in self.codes]) if self.codes else np.array([])
        # 上市日估计：首根K线明显晚于下载起点即视为该日上市
        fetch_start = pd.Timestamp(fetch_start)
        self.list_date = {}
        for c in self.codes:
            first = bars[c].index.min()
            self.list_date[c] = first if first > fetch_start + pd.Timedelta(days=20) else pd.Timestamp("1990-01-01")
        self.bars_count = self.p["close"].notna().cumsum().to_numpy(float)
        self.bench = benchmark.reindex(self.dates).ffill() if benchmark is not None else None
        self._cache = {}

    # ---------- 基础 ----------
    def i(self, date):
        return self.didx[pd.Timestamp(date)]

    def j(self, code):
        return self.col.get(code)

    def has_bar(self, code, i):
        j = self.j(code)
        return j is not None and not math.isnan(self.Cl[i, j]) and not math.isnan(self.O[i, j]) and self.V[i, j] > 0

    def bar(self, code, i):
        j = self.j(code)
        return self.O[i, j], self.H[i, j], self.L[i, j], self.Cl[i, j]

    def last_close(self, code, i):
        """i 日或之前最近收盘（停牌用前收盘估值）。"""
        j = self.j(code)
        if j is None:
            return float("nan")
        v = self.Cl[i, j]
        if not math.isnan(v):
            return v
        pc = self.prev_close[i, j]
        return pc

    def limit_up_price(self, code, i):
        j = self.j(code)
        return self.prev_close[i, j] * (1 + self.limit[j])

    def limit_down_price(self, code, i):
        j = self.j(code)
        return self.prev_close[i, j] * (1 - self.limit[j])

    def at_limit_up(self, code, i, price):
        j = self.j(code)
        pc = self.prev_close[i, j]
        return pc > 0 and price / pc - 1 >= self.limit[j] - 0.003

    def at_limit_down(self, code, i, price):
        j = self.j(code)
        pc = self.prev_close[i, j]
        return pc > 0 and price / pc - 1 <= -self.limit[j] + 0.003

    def one_word_limit_up(self, code, i):
        o, h, l, c = self.bar(code, i)
        return abs(h - l) < 1e-6 and self.at_limit_up(code, i, o)

    # ---------- 股票池 ----------
    def eligible_mask(self, i, short=False, universe=None):
        """i 日可选：非 ST、非北交所、上市满期、当日有成交。"""
        d = self.dates[i]
        key = ("elig", i, short, id(universe))
        if key in self._cache:
            return self._cache[key]
        m = np.zeros(len(self.codes), bool)
        uni = set(universe) if universe is not None else None
        for j, c in enumerate(self.codes):
            if uni is not None and c not in uni:
                continue
            name = self.names.get(c, "")
            if C.EXCLUDE_ST and ("ST" in name.upper() or "退" in name):
                continue
            if C.EXCLUDE_BJ and is_bj(c):
                continue
            if math.isnan(self.Cl[i, j]) or not self.V[i, j] > 0:
                continue
            if short:
                if self.bars_count[i, j] < C.MIN_LISTED_TRADING_DAYS_SHORT:
                    continue
            elif (d - self.list_date[c]).days < C.MIN_LISTED_DAYS:
                continue
            m[j] = True
        self._cache[key] = m
        return m

    # ---------- 指标（按每只股票自身有效K线计算，停牌不打断） ----------
    def ind(self, name, fn):
        if name not in self._cache:
            self._cache[name] = fn()
        return self._cache[name]

    def per_stock(self, field, func):
        """对每列去掉 NaN 后应用 func(Series)->Series，再对齐回面板。"""
        df = self.p[field]
        out = {}
        for c in self.codes:
            s = df[c].dropna()
            out[c] = func(s) if len(s) else s
        return pd.DataFrame(out, index=self.dates, columns=self.codes).to_numpy(float)

    def ma(self, n, field="close"):
        return self.ind(f"ma_{field}_{n}", lambda: self.per_stock(field, lambda s: s.rolling(n).mean()))

    def ma_prev(self, n, field="vol"):
        """前 n 日均值（不含当日）。"""
        return self.ind(f"maprev_{field}_{n}", lambda: self.per_stock(field, lambda s: s.rolling(n).mean().shift(1)))

    def ret(self, n):
        return self.ind(f"ret_{n}", lambda: self.per_stock("close", lambda s: s / s.shift(n) - 1))

    def roll_max_prev(self, n, field):
        return self.ind(f"maxprev_{field}_{n}", lambda: self.per_stock(field, lambda s: s.rolling(n).max().shift(1)))

    def roll_max(self, n, field):
        return self.ind(f"max_{field}_{n}", lambda: self.per_stock(field, lambda s: s.rolling(n).max()))

    def roll_min(self, n, field):
        return self.ind(f"min_{field}_{n}", lambda: self.per_stock(field, lambda s: s.rolling(n).min()))

    def adr(self, n):
        def f():
            hl = (self.p["high"] / self.p["low"] - 1)
            p = self.p
            out = {}
            for c in self.codes:
                s = hl[c][p["close"][c].notna()]
                out[c] = s.rolling(n).mean()
            return pd.DataFrame(out, index=self.dates, columns=self.codes).to_numpy(float)
        return self.ind(f"adr_{n}", f)

    def limit_up_flag(self):
        """当日收盘涨停（收盘=最高 且 达到涨停幅度）。"""
        def f():
            pct = self.Cl / self.prev_close - 1
            return (pct >= self.limit[None, :] - 0.003) & (np.abs(self.Cl - self.H) < 1e-6)
        return self.ind("limit_up_flag", f)

    def rs_rank(self, i, mask):
        """相对强度 1–99：0.4×3月+0.2×6月+0.2×9月+0.2×12月，在 mask 股票里排名。"""
        score = np.zeros(len(self.codes))
        for n, w in C.RS_WEIGHTS:
            score = score + w * self.ret(n)[i]
        out = np.full(len(self.codes), np.nan)
        ok = mask & ~np.isnan(score)
        if ok.sum() == 0:
            return out
        s = pd.Series(score[ok])
        pr = s.rank(pct=True, method="average").to_numpy()
        out[ok] = np.floor(pr * 98.999) + 1
        return np.clip(out, 1, 99)
