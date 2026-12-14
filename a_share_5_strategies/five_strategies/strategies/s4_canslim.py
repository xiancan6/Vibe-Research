# -*- coding: utf-8 -*-
"""策略4 CAN SLIM（机构持股 I 暂不纳入）。"""
import numpy as np

from .. import config as C
from ..engine import Strategy


class CanslimStrategy(Strategy):
    sid = "s4"

    def __init__(self, fundamentals, universe=None):
        super().__init__(C.S4, universe)
        self.F = fundamentals          # code -> Fundamentals
        self._fcache = {}

    def _fund_ok(self, code, date):
        f = self.F.get(code)
        if f is None or not f.ok:
            return False, "无财报"
        a = f.available(date)
        key = (code, None if a is None else a.index[-1])
        if key not in self._fcache:
            self._fcache[key] = f.canslim(date, self.cfg)
        return self._fcache[key]

    def market_ok(self, m, i):
        b = m.bench
        if b is None:
            return True
        c = b["close"].iloc[: i + 1]
        if len(c) < self.cfg["market_ma_days"]:
            return False
        return c.iloc[-1] > c.iloc[-self.cfg["market_ma_days"]:].mean()

    def intraday(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        for code in list(a.positions):
            if not eng.sellable(a, code, i) or eng.has_sell_pending(a, code):
                continue
            bp = a.positions[code]["buy_price"]
            o, h, l, c = m.bar(code, i)
            stop, tp = bp * (1 - cfg["stop_loss"]), bp * (1 + cfg["take_profit"])
            if l <= stop:
                eng.try_sell(a, code, i, min(o, stop), f"止损-{cfg['stop_loss']:.1%}")
            elif h >= tp:
                eng.try_sell(a, code, i, max(o, tp), f"止盈+{cfg['take_profit']:.0%}")

    def on_close(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        d = m.dates[i]
        for code in list(a.positions):
            if not eng.sellable(a, code, i) or eng.has_sell_pending(a, code):
                continue
            pos = a.positions[code]
            c = m.Cl[i, m.j(code)]
            hd = eng.holding_days(a, code, i)
            if hd >= cfg["stall_days"] and c / pos["buy_price"] - 1 < cfg["stall_min_gain"]:
                eng.queue_sell(a, code, f"持有13周涨幅{c / pos['buy_price'] - 1:.1%}<5%", i=i)
                continue
            f = self.F.get(code)
            # 用下一交易日可见的财报判断（当日公告，次日才能用）
            nd = m.dates[i + 1] if i + 1 < len(m.dates) else d + np.timedelta64(1, "D")
            if f is not None and f.ok and f.eps_slowing(nd, cfg["eps_slowdown_quarters"]):
                eng.queue_sell(a, code, "单季EPS增速连续两季放缓", i=i)

    def signals(self, eng, a, i):
        m, cfg = eng.m, self.cfg
        if i < 255 or not self.market_ok(m, i):
            return []
        mask = m.eligible_mask(i, universe=self.universe)
        rs = m.rs_rank(i, mask)
        prev_hi = m.roll_max_prev(cfg["breakout_days"], "close")[i]
        hi52 = m.roll_max(cfg["high52_days"], "high")[i]
        vavg = m.ma_prev(cfg["vol_avg_days"], "vol")[i]
        c = m.Cl[i]
        with np.errstate(invalid="ignore"):
            tech = mask & (rs >= cfg["rs_min"]) & (c > prev_hi) & (c >= hi52 * (1 - cfg["high52_within"])) \
                & (m.V[i] >= vavg * cfg["breakout_vol_mult"])
        # 信号日收盘后选股：信号日当天及以前公告的财报都可用（次日开盘买）
        nd = m.dates[i] + np.timedelta64(1, "D")
        out = []
        for j in np.where(tech)[0]:
            ok, why = self._fund_ok(m.codes[j], nd)
            if ok:
                out.append(dict(code=m.codes[j], score=rs[j], why=f"20日新高 RS{rs[j]:.0f} {why}",
                                meta=dict(rs=float(rs[j]))))
        out.sort(key=lambda x: -x["score"])
        return out
