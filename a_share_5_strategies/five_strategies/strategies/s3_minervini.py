# -*- coding: utf-8 -*-
"""策略3 Minervini 趋势模板。"""
import numpy as np

from .. import config as C
from ..engine import Strategy


class MinerviniStrategy(Strategy):
    sid = "s3"

    def __init__(self, universe=None):
        super().__init__(C.S3, universe)

    def template_mask(self, m, i, mask):
        cfg = self.cfg
        c = m.Cl[i]
        ma50, ma150, ma200 = m.ma(cfg["ma50"])[i], m.ma(cfg["ma150"])[i], m.ma(cfg["ma200"])[i]
        ma200_prev = m.ma(cfg["ma200"])[i - cfg["ma200_rising_lookback"]] if i >= cfg["ma200_rising_lookback"] \
            else np.full(len(c), np.nan)
        lo250 = m.roll_min(250, "low")[i]
        hi250 = m.roll_max(250, "high")[i]
        rs = m.rs_rank(i, mask)
        with np.errstate(invalid="ignore"):
            ok = (mask & (c > ma150) & (c > ma200)                    # 1 收盘>150、200日线
                  & (ma150 > ma200)                                   # 2 150>200
                  & (ma200 > ma200_prev)                              # 3 200日线高于20日前
                  & (ma50 > ma150) & (ma50 > ma200)                   # 4 50>150、200
                  & (c > ma50)                                        # 5 收盘>50日线
                  & (c >= lo250 * (1 + cfg["low250_above"]))          # 6 高于250日最低≥30%
                  & (c >= hi250 * (1 - cfg["high250_within"]))        # 7 距250日最高≤25%
                  & (rs >= cfg["rs_min"]))                            # 8 RS≥70
        return ok, rs

    def intraday(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        for code in list(a.positions):
            if not eng.sellable(a, code, i) or eng.has_sell_pending(a, code):
                continue
            pos = a.positions[code]
            bp = pos["buy_price"]
            stop = bp if pos["meta"].get("breakeven") else bp * (1 - cfg["stop_loss"])
            o, h, l, c = m.bar(code, i)
            if l <= stop:
                why = "回落到买价（保本止损）" if pos["meta"].get("breakeven") else f"止损-{cfg['stop_loss']:.0%}"
                eng.try_sell(a, code, i, min(o, stop), why)

    def on_close(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        ma50 = m.ma(cfg["ma50"])
        for code in list(a.positions):
            pos = a.positions[code]
            j = m.j(code)
            if not m.has_bar(code, i):
                continue
            c = m.Cl[i, j]
            if c >= pos["buy_price"] * (1 + cfg["breakeven_trigger"]):
                pos["meta"]["breakeven"] = True
            if eng.sellable(a, code, i) and not eng.has_sell_pending(a, code) and c < ma50[i, j]:
                eng.queue_sell(a, code, "收盘跌破50日线", i=i)

    def signals(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        if i < 255:
            return []
        mask = m.eligible_mask(i, universe=self.universe)
        ok, rs = self.template_mask(m, i, mask)
        prev_hi = m.roll_max_prev(cfg["breakout_days"], "close")[i]
        vavg = m.ma_prev(cfg["vol_avg_days"], "vol")[i]
        with np.errstate(invalid="ignore"):
            ok = ok & (m.Cl[i] > prev_hi) & (m.V[i] >= vavg * cfg["breakout_vol_mult"])
        idx = sorted(np.where(ok)[0], key=lambda j: -rs[j])
        return [dict(code=m.codes[j], score=rs[j], why=f"趋势模板8条+突破20日收盘高 RS{rs[j]:.0f}",
                     meta=dict(rs=float(rs[j]))) for j in idx]
