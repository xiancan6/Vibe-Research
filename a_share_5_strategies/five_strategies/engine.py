# -*- coding: utf-8 -*-
"""逐日撮合引擎（回测与每日更新共用同一套逻辑）。

每个交易日的顺序：
  1. 开盘：执行昨日收盘生成的卖出指令（跌停/停牌顺延），再执行买入指令（一字涨停放弃）
  2. 盘中：策略的价格类退出（止损价、止盈价、尾盘法的开盘/+3%规则）
  3. 收盘：策略的收盘类退出（当日收盘卖或生成次日开盘卖出指令）
  4. 收盘选股：尾盘法当日收盘价直接买；其余策略生成次日开盘买入指令
  5. 记录收盘净值
T+1：当日买入的股票当日不能卖。
"""
import math

import pandas as pd

from .market import lots_affordable


class Strategy:
    sid = ""
    short = False          # 短线：上市满 60 个交易日即可
    buy_at_close = False   # 信号日收盘价直接买入（尾盘法）

    def __init__(self, cfg, universe=None):
        self.cfg = cfg
        self.universe = universe   # None=面板内全部股票
        self.name = cfg["name"]

    def max_positions(self):
        return self.cfg.get("max_positions", self.cfg.get("top_n", 5))

    # 以下由子类实现
    def intraday(self, eng, a, i):
        pass

    def on_close(self, eng, a, i):
        pass

    def signals(self, eng, a, i):
        """返回候选列表 [dict(code, score, meta)]，已按优先级排序。"""
        return []

    def place_orders(self, eng, a, i, cands):
        """默认：按空余仓位、等权分配。"""
        free = self.max_positions() - len(a.positions) - sum(1 for o in a.pending if o["side"] == "buy")
        if free <= 0 or not cands:
            return
        equity = eng.equity(a, i)
        alloc = equity / self.max_positions()
        for c in cands:
            if free <= 0:
                break
            if c["code"] in a.positions or any(o["code"] == c["code"] for o in a.pending):
                continue
            px0 = eng.m.Cl[i, eng.m.j(c["code"])]
            if lots_affordable(alloc, px0) <= 0:
                # 一手都买不起（高价股），不占名额，让给下一只
                a.skips.append(dict(date=eng.ds(i), code=c["code"], reason=f"股价{px0:.2f}一手超过单只额度{alloc:,.0f}，跳过"))
                continue
            if self.buy_at_close:
                px = eng.m.Cl[i, eng.m.j(c["code"])]
                sh = lots_affordable(min(alloc, a.cash), px)
                if sh <= 0:
                    a.skips.append(dict(date=eng.ds(i), code=c["code"], reason="资金不足一手"))
                    continue
                a.buy(eng.m.dates[i], c["code"], eng.name(c["code"]), px, sh, "收盘买入：" + c.get("why", ""), c.get("meta"))
            else:
                a.pending.append(dict(side="buy", code=c["code"], alloc=alloc, meta=c.get("meta", {}),
                                      reason=c.get("why", ""), created=eng.ds(i),
                                      max_gap=c.get("max_gap")))
            free -= 1


class Engine:
    def __init__(self, market):
        self.m = market

    # ---------- 工具 ----------
    def ds(self, i):
        return str(self.m.dates[i].date())

    def name(self, code):
        return self.m.names.get(code, "")

    def price(self, code, i):
        return self.m.last_close(code, i)

    def equity(self, a, i):
        return a.equity(lambda c: self.price(c, i))

    def holding_days(self, a, code, i):
        """买入后已经过的交易日数（买入当日为 0）。"""
        bd = pd.Timestamp(a.positions[code]["buy_date"])
        bi = self.m.didx.get(bd)
        if bi is None:
            bi = self.m.dates.searchsorted(bd)
        return i - bi

    def sellable(self, a, code, i):
        p = a.positions.get(code)
        return p is not None and p["buy_date"] != self.ds(i) and self.m.has_bar(code, i)

    def try_sell(self, a, code, i, price, reason, shares=None):
        """按指定价卖出；跌停价位卖不出、停牌、T+1 则返回 False。"""
        if not self.sellable(a, code, i):
            return False
        if self.m.at_limit_down(code, i, price):
            return False
        sh = a.positions[code]["shares"] if shares is None else shares
        a.sell(self.m.dates[i], code, price, sh, reason)
        return True

    def queue_sell(self, a, code, reason, shares=None, i=None):
        if any(o["side"] == "sell" and o["code"] == code for o in a.pending):
            return
        a.pending.append(dict(side="sell", code=code, shares=shares, reason=reason,
                              created=self.ds(i) if i is not None else ""))

    def has_sell_pending(self, a, code):
        return any(o["side"] == "sell" and o["code"] == code for o in a.pending)

    # ---------- 一天 ----------
    def step(self, strat, a, i):
        m = self.m
        d = m.dates[i]
        keep = []
        # 1a. 开盘卖
        for o in [o for o in a.pending if o["side"] == "sell"]:
            code = o["code"]
            if code not in a.positions:
                continue
            if not m.has_bar(code, i):
                keep.append(o)          # 停牌顺延
                continue
            op = m.O[i, m.j(code)]
            if not self.try_sell(a, code, i, op, "开盘卖出：" + o["reason"], o.get("shares")):
                o["reason"] = o["reason"].replace("（跌停顺延）", "") + "（跌停顺延）"
                keep.append(o)
        # 1b. 开盘买
        for o in [o for o in a.pending if o["side"] == "buy"]:
            code = o["code"]
            if code in a.positions:
                continue
            if not m.has_bar(code, i):
                a.skips.append(dict(date=self.ds(i), code=code, reason="停牌，放弃买入"))
                continue
            j = m.j(code)
            op = m.O[i, j]
            if m.one_word_limit_up(code, i):
                a.skips.append(dict(date=self.ds(i), code=code, reason="一字涨停买不进，放弃"))
                continue
            if o.get("max_gap") is not None and op > m.prev_close[i, j] * (1 + o["max_gap"]):
                a.skips.append(dict(date=self.ds(i), code=code,
                                    reason=f"高开{op / m.prev_close[i, j] - 1:.1%}超过{o['max_gap']:.0%}，放弃"))
                continue
            sh = lots_affordable(min(o["alloc"], a.cash), op)
            if sh <= 0:
                a.skips.append(dict(date=self.ds(i), code=code, reason="资金不足一手，跳过"))
                continue
            meta = dict(o.get("meta") or {})
            a.buy(d, code, self.name(code), op, sh, "开盘买入：" + o["reason"], meta)
        a.pending = keep
        # 2. 盘中
        strat.intraday(self, a, i)
        # 3. 收盘退出
        strat.on_close(self, a, i)
        # 4. 收盘选股
        cands = strat.signals(self, a, i)
        strat.place_orders(self, a, i, cands)
        # 5. 净值
        eq = self.equity(a, i)
        a.nav.append([self.ds(i), round(eq, 2), round(a.cash, 2), len(a.positions)])
        a.last_date = self.ds(i)

    def run(self, strat, a, i0, i1, verbose=False):
        for i in range(i0, i1 + 1):
            self.step(strat, a, i)
            if verbose:
                print(f"  {strat.name} {self.ds(i)} 净值 {a.nav[-1][1]:.0f}")
        return a


def nan(x):
    return x is None or (isinstance(x, float) and math.isnan(x))
