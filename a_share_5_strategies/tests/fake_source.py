# -*- coding: utf-8 -*-
"""离线假数据源：随机游走 + 刻意构造的趋势/突破/涨停形态，用来验证程序逻辑（不代表真实行情）。"""
import numpy as np
import pandas as pd


class FakeSource:
    def __init__(self, n=240, seed=7, start="2024-01-02", end="2026-12-31"):
        rng = np.random.default_rng(seed)
        self.dates = pd.bdate_range(start, end)
        self.codes = []
        prefixes = ["600", "000", "300", "688", "002", "601"]
        for k in range(n):
            self.codes.append(prefixes[k % len(prefixes)] + f"{k:03d}")
        self.names = {c: (f"ST假{k}" if k % 37 == 5 else f"假股{k}") for k, c in enumerate(self.codes)}
        self.bars = {}
        T = len(self.dates)
        for k, c in enumerate(self.codes):
            lim = 0.2 if c.startswith(("300", "688")) else 0.1
            drift = rng.normal(0.0004, 0.0012)
            kind = k % 6
            vol_s = 0.018 + 0.012 * rng.random()
            r = rng.normal(drift, vol_s, T)
            if kind == 0:      # 强趋势 + 周期性横盘后突破
                r += 0.0025
                for s in range(150, T - 40, 70):
                    r[s:s + 25] = rng.normal(0, 0.006, 25)
                    r[s + 25] = 0.06
            if kind == 1:      # 涨停 + 温和上涨
                for s in range(30, T, 23):
                    r[s] = lim
                r += 0.0012
            r = np.clip(r, -lim, lim)
            close = 10 * np.exp(np.cumsum(np.log1p(r)))
            close = np.round(close, 2)
            prev = np.r_[close[0] / (1 + r[0]), close[:-1]]
            open_ = np.round(prev * (1 + rng.normal(0, 0.006, T)), 2)
            open_ = np.minimum(np.maximum(open_, np.round(prev * (1 - lim), 2)), np.round(prev * (1 + lim), 2))
            high = np.round(np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.012, T))), 2)
            low = np.round(np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.012, T))), 2)
            high = np.minimum(high, np.round(prev * (1 + lim), 2))
            low = np.maximum(low, np.round(prev * (1 - lim), 2))
            hit = r >= lim - 1e-9
            high[hit] = close[hit]
            vol = rng.lognormal(11, 0.4, T)
            vol[np.abs(r) > 0.04] *= 2.5
            float_sh = 1.2e8 * (0.5 + rng.random())
            turnover = vol * 100 / float_sh * 100
            df = pd.DataFrame(dict(open=open_, high=high, low=low, close=close, vol=vol, amount=vol * 100 * close,
                                   pct=r * 100, turnover=turnover), index=self.dates)
            df.index.name = "date"
            if k % 29 == 3:   # 停牌一段
                df = df.drop(df.index[400:410])
            if k % 41 == 7:   # 次新股
                df = df.iloc[-200:]
            self.bars[c] = df
        self.fin = {c: self._fin(rng, k) for k, c in enumerate(self.codes)}

    def _fin(self, rng, k):
        rows_p, rows_b = [], []
        g = 0.35 if k % 6 == 0 else rng.normal(0.08, 0.15)
        base = 1e8 * (1 + rng.random())
        shares = 1e9 * (0.5 + rng.random())
        for y in range(2019, 2027):
            cum_np = cum_rev = cum_tp = 0
            for q, md in enumerate(["03-31", "06-30", "09-30", "12-31"]):
                rd = pd.Timestamp(f"{y}-{md}")
                if rd > pd.Timestamp("2026-09-30"):
                    break
                qnp = base * (1 + g) ** (y - 2019 + q / 4) * (1 + rng.normal(0, 0.03))
                cum_np += qnp
                cum_rev += qnp * 8
                cum_tp += qnp * 1.3
                notice = rd + pd.Timedelta(days=28 if q < 3 else 100)
                rows_p.append(dict(REPORT_DATE=rd, NOTICE_DATE=notice, TOTAL_OPERATE_INCOME=cum_rev,
                                   DEDUCT_PARENT_NETPROFIT=cum_np, PARENT_NETPROFIT=cum_np * 1.02,
                                   TOTAL_PROFIT=cum_tp, FINANCE_EXPENSE=cum_tp * 0.05, BASIC_EPS=cum_np / shares))
                rows_b.append(dict(REPORT_DATE=rd, NOTICE_DATE=notice, MONETARYFUNDS=base * 3, FIXED_ASSET=base * 6,
                                   TOTAL_CURRENT_ASSETS=base * 10, TOTAL_CURRENT_LIAB=base * 6, SHORT_LOAN=base,
                                   LONG_LOAN=base * 2, BOND_PAYABLE=0, NONCURRENT_LIAB_1YEAR=base * 0.3,
                                   SHARE_CAPITAL=shares, TOTAL_PARENT_EQUITY=base * 4 * (1 + g) ** (y - 2019)))
        return {"profit": pd.DataFrame(rows_p[::-1]), "balance": pd.DataFrame(rows_b[::-1])}

    # ---- 与 AkshareSource 相同的接口 ----
    def trade_dates(self):
        return list(self.dates)

    def stock_list(self):
        return pd.DataFrame({"code": self.codes, "name": [self.names[c] for c in self.codes]})

    def index_cons(self, idx):
        return self.codes[::2] if idx == "000300" else self.codes[1::2]

    def hist(self, code, start, end):
        df = self.bars[code]
        return df.loc[(df.index >= pd.Timestamp(start)) & (df.index <= pd.Timestamp(end))]

    def hist_many(self, codes, start, end, progress=True):
        return {c: self.hist(c, start, end) for c in codes}

    def index_hist(self, code, start, end):
        closes = pd.DataFrame({c: self.bars[c]["close"] for c in self.codes[:50]}).ffill().bfill()
        idx = (closes / closes.iloc[0]).mean(axis=1) * 4000
        df = pd.DataFrame(dict(open=idx, high=idx, low=idx, close=idx))
        return df.loc[pd.Timestamp(start):pd.Timestamp(end)]

    def financials(self, code):
        return self.fin[code]

    def financials_many(self, codes):
        return {c: self.fin[c] for c in codes}

    def industry_map(self):
        return {c: ("银行" if k % 10 == 0 else "制造") for k, c in enumerate(self.codes)}
