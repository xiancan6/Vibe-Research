# -*- coding: utf-8 -*-
"""策略1 尾盘选股法（短线）。"""
import numpy as np

from .. import config as C
from ..engine import Strategy


class TailStrategy(Strategy):
    sid = "s1"
    short = True
    buy_at_close = True

    def __init__(self, universe=None):
        super().__init__(C.S1, universe)

    def intraday(self, eng, a, i):
        """次日：开盘<买价→开盘卖；最高≥买价×1.03→按+3%卖。"""
        m, cfg = eng.m, self.cfg
        for code in list(a.positions):
            if not eng.sellable(a, code, i) or eng.has_sell_pending(a, code):
                continue
            pos = a.positions[code]
            bp = pos["buy_price"]
            o, h, l, c = m.bar(code, i)
            tgt = bp * (1 + cfg["take_profit"])
            if o < bp:
                eng.try_sell(a, code, i, o, f"开盘{o:.2f}低于买价{bp:.2f}")
            elif h >= tgt:
                px = max(o, tgt)
                eng.try_sell(a, code, i, px, f"最高触及+{cfg['take_profit']:.0%}止盈")

    def on_close(self, eng, a, i):
        """否则在第 close_sell_day 天收盘卖；跌停卖不出顺延，最长 max_hold_days 天。"""
        m, cfg = eng.m, self.cfg
        for code in list(a.positions):
            if not eng.sellable(a, code, i):
                continue
            hd = eng.holding_days(a, code, i)
            if hd >= cfg["close_sell_day"]:
                c = m.Cl[i, m.j(code)]
                why = "收盘卖出" if hd < cfg["max_hold_days"] else f"满{cfg['max_hold_days']}天收盘卖出"
                if not eng.try_sell(a, code, i, c, why):
                    if hd >= cfg["max_hold_days"]:
                        eng.queue_sell(a, code, f"满{cfg['max_hold_days']}天未卖出", i=i)

    def signals(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        if i < 25:
            return []
        mask = m.eligible_mask(i, short=True, universe=self.universe)
        C_ = m.Cl[i]
        pct = (C_ / m.prev_close[i] - 1) * 100
        vr = m.V[i] / m.ma_prev(cfg["vol_ratio_days"], "vol")[i]
        turn = m.p["turnover"].to_numpy(float)[i]
        float_mv = np.where(turn > 0, C_ * m.V[i] * 100 / (turn / 100), np.nan)  # 成交量单位：手
        lu = m.limit_up_flag()
        lu_recent = np.zeros(len(m.codes), bool)
        lb = cfg["limit_up_lookback"]
        lu_recent[:] = lu[max(0, i - lb + 1):i + 1].any(axis=0)
        ma5, ma10, ma20 = m.ma(cfg["ma_short"])[i], m.ma(cfg["ma_mid"])[i], m.ma(cfg["ma_long"])[i]
        bias5 = (C_ / ma5 - 1) * 100
        with np.errstate(invalid="ignore"):
            ok = (mask & (pct >= cfg["pct_chg_min"]) & (pct <= cfg["pct_chg_max"])
                  & (vr >= cfg["vol_ratio_min"])
                  & (turn >= cfg["turnover_min"]) & (turn <= cfg["turnover_max"])
                  & (float_mv <= cfg["float_mv_max"])
                  & lu_recent
                  & (C_ > ma5) & (C_ > ma10) & (C_ > ma20) & (ma5 > ma10) & (ma10 > ma20)
                  & (bias5 < cfg["bias5_max"])
                  & ~lu[i])
        idx = np.where(ok)[0]
        idx = sorted(idx, key=lambda j: -vr[j])
        return [dict(code=m.codes[j], score=vr[j],
                     why=f"涨{pct[j]:.1f}% 量比{vr[j]:.2f} 换手{turn[j]:.1f}%",
                     meta=dict(vol_ratio=round(float(vr[j]), 2))) for j in idx]
