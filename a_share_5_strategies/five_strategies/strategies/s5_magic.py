# -*- coding: utf-8 -*-
"""策略5 神奇公式：EBIT/EV + ROC 排名，取前 20 等权，持有一年换仓，不止损。"""
import numpy as np
import pandas as pd

from .. import config as C
from ..engine import Strategy
from ..market import lots_affordable


class MagicStrategy(Strategy):
    sid = "s5"

    def __init__(self, fundamentals, industry, universe=None):
        super().__init__(C.S5, universe)
        self.F = fundamentals
        self.industry = industry or {}

    def max_positions(self):
        return self.cfg["top_n"]

    def _excluded(self, code):
        ind = self.industry.get(code, "")
        return any(k in ind for k in self.cfg["exclude_industry_keywords"])

    def rank(self, m, i):
        cfg = self.cfg
        mask = m.eligible_mask(i, universe=self.universe)
        nd = m.dates[i] + np.timedelta64(1, "D")
        rows = []
        for j in np.where(mask)[0]:
            code = m.codes[j]
            if self._excluded(code):
                continue
            f = self.F.get(code)
            if f is None or not f.ok:
                continue
            r = f.magic(nd, m.Cl[i, j], cfg["use_ttm"])
            if r is None or r["total_mv"] < cfg["min_total_mv"] or not (r["ebit"] > 0):
                continue
            if np.isnan(r["ey"]) or np.isnan(r["roc"]):
                continue
            rows.append(dict(code=code, **r))
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
        df["r_ey"] = df["ey"].rank(ascending=False)
        df["r_roc"] = df["roc"].rank(ascending=False)
        df["score"] = df["r_ey"] + df["r_roc"]
        return df.sort_values(["score", "r_ey"]).reset_index(drop=True)

    def _due(self, eng, a, i):
        last = a.state.get("rebalance_date")
        if last is None:
            return True
        li = eng.m.dates.searchsorted(pd.Timestamp(last))
        return i - li >= self.cfg["hold_trading_days"]

    def signals(self, eng, a, i):
        if not self._due(eng, a, i) or any(o["side"] == "buy" for o in a.pending):
            return []
        df = self.rank(eng.m, i)
        if df.empty:
            return []
        alloc = eng.equity(a, i) / self.cfg["top_n"]
        picked = []
        for r in df.itertuples():
            if len(picked) >= self.cfg["top_n"]:
                break
            if r.code in a.positions or lots_affordable(alloc, eng.m.Cl[i, eng.m.j(r.code)]) > 0:
                picked.append(r.Index)
            elif not self.cfg.get("backfill", True):
                picked.append(r.Index)          # 不顺延：买不起的位置留现金
        top = df.loc[picked]
        keep = set(top["code"])
        # 换仓：不在新名单的次日开盘卖出，新名单里没有的次日开盘买入（已持有的保留）
        for code in list(a.positions):
            if code not in keep:
                eng.queue_sell(a, code, "一年到期换仓", i=i)
        a.state["rebalance_date"] = eng.ds(i)
        a.state["last_list"] = top[["code", "ey", "roc", "score"]].round(4).to_dict("records")
        return [dict(code=r.code, score=r.score, why=f"盈利收益率{r.ey:.1%} 资本回报率{r.roc:.1%} 排名和{r.score:.0f}")
                for r in top.itertuples() if r.code not in a.positions]

    def place_orders(self, eng, a, i, cands):
        if not cands:
            return
        # 等权：用（总权益 ÷ 20）作为每只目标金额；卖出与买入在同一开盘执行，先卖后买
        alloc = eng.equity(a, i) / self.cfg["top_n"]
        for c in cands:
            if lots_affordable(alloc, eng.m.Cl[i, eng.m.j(c["code"])]) <= 0:
                a.skips.append(dict(date=eng.ds(i), code=c["code"], reason="一手超过单只额度，跳过"))
                continue
            a.pending.append(dict(side="buy", code=c["code"], alloc=alloc, meta={}, reason=c["why"],
                                  created=eng.ds(i), max_gap=None))
