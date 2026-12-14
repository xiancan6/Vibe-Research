# -*- coding: utf-8 -*-
"""策略2 Qullamaggie 突破。"""
import numpy as np

from .. import config as C
from ..engine import Strategy


class QullaStrategy(Strategy):
    sid = "s2"

    def __init__(self, universe=None):
        super().__init__(C.S2, universe)

    def _base(self, m, j, i):
        """找信号日之前 10–40 日的横盘区间（取满足条件的最长区间）。返回区间最高价或 None。"""
        cfg = self.cfg
        H, L, Cl = m.H[:, j], m.L[:, j], m.Cl[:, j]
        ma = m.ma(cfg["base_ma_days"])[:, j]
        for n in range(cfg["base_max_days"], cfg["base_min_days"] - 1, -1):
            s = i - n
            if s < 0:
                continue
            h, l, c, mv = H[s:i], L[s:i], Cl[s:i], ma[s:i]
            ok = ~np.isnan(c)
            if ok.sum() < cfg["base_min_days"]:
                continue
            hi, lo = np.nanmax(h), np.nanmin(l)
            if hi / lo - 1 > cfg["base_range_max"]:
                continue
            with np.errstate(invalid="ignore"):
                if np.any(c[ok] < mv[ok] * cfg["base_ma_floor"]) or np.isnan(mv[ok]).any():
                    continue
            return hi, n
        return None

    def intraday(self, eng, a, i):
        """硬止损：单笔亏损不超 1 个 ADR，上限 8%。"""
        m = eng.m
        for code in list(a.positions):
            if not eng.sellable(a, code, i) or eng.has_sell_pending(a, code):
                continue
            pos = a.positions[code]
            stop = pos["buy_price"] * (1 - min(pos["meta"].get("adr", 0.08), self.cfg["max_loss_cap"]))
            o, h, l, c = m.bar(code, i)
            if l <= stop:
                px = min(o, stop)
                eng.try_sell(a, code, i, px, f"触及止损{stop:.2f}（1个ADR/上限8%）")

    def on_close(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        for code in list(a.positions):
            if not eng.sellable(a, code, i) or eng.has_sell_pending(a, code):
                continue
            pos = a.positions[code]
            meta = pos["meta"]
            j = m.j(code)
            c = m.Cl[i, j]
            hd = eng.holding_days(a, code, i)
            if c < meta.get("signal_low", -1):
                eng.queue_sell(a, code, f"收盘{c:.2f}跌破信号日最低{meta['signal_low']:.2f}", i=i)
                continue
            # 第 3–5 天盈利卖一半（收盘卖）
            if not meta.get("half_sold") and cfg["partial_day_start"] <= hd <= cfg["partial_day_end"] \
                    and c > pos["buy_price"]:
                half = int(pos["shares"] * cfg["partial_fraction"] / C.LOT_SIZE) * C.LOT_SIZE
                if half >= C.LOT_SIZE and half < pos["shares"]:
                    if eng.try_sell(a, code, i, c, f"第{hd}天盈利卖一半", shares=half):
                        meta["half_sold"] = True
                        continue
                else:
                    meta["half_sold"] = True   # 只有一手，无法拆分，留着走均线规则
            # 剩余仓位：卖完一半后或过了第5天，跌破 10/20 日线卖
            if meta.get("half_sold") or hd > cfg["partial_day_end"]:
                n = cfg["trail_ma_fast"] if meta.get("adr", 0) >= cfg["trail_adr_threshold"] else cfg["trail_ma_slow"]
                ma = m.ma(n)[i, j]
                if c < ma:
                    eng.queue_sell(a, code, f"收盘跌破{n}日线", i=i)

    def signals(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        if i < 130:
            return []
        mask = m.eligible_mask(i, short=False, universe=self.universe)
        mom = np.zeros(len(m.codes), bool)
        for n in cfg["momentum_windows"]:
            with np.errstate(invalid="ignore"):
                mom |= m.ret(n)[i] >= cfg["momentum_min"]
        adr = m.adr(cfg["adr_days"])[i]
        amt = m.ma(cfg["amount_days"], "amount")[i]
        vavg = m.ma_prev(cfg["vol_avg_days"], "vol")[i]
        with np.errstate(invalid="ignore"):
            pre = mask & mom & (adr >= cfg["adr_min"]) & (amt >= cfg["amount_min"]) & \
                (m.V[i] >= vavg * cfg["breakout_vol_mult"])
        r3 = m.ret(cfg["rank_days"])[i]
        out = []
        for j in np.where(pre)[0]:
            b = self._base(m, j, i)
            if b is None:
                continue
            hi, n = b
            if m.Cl[i, j] > hi:
                out.append(dict(code=m.codes[j], score=r3[j], max_gap=cfg["max_gap_up"],
                                why=f"突破{n}日横盘高点{hi:.2f} ADR{adr[j]:.1%} 量{m.V[i, j] / vavg[j]:.1f}倍",
                                meta=dict(signal_low=float(m.L[i, j]), adr=float(adr[j]))))
        out.sort(key=lambda x: -(x["score"] if x["score"] == x["score"] else -9))
        return out
