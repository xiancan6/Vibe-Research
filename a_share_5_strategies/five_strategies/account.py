# -*- coding: utf-8 -*-
"""模拟账户：现金、持仓、待执行指令、成交记录、每日净值。纯记账。"""
import json
import os

from . import config as C
from .market import buy_cost, sell_cost


class Account:
    def __init__(self, sid, name, cash=None):
        self.sid = sid
        self.name = name
        self.cash = C.INITIAL_CASH if cash is None else cash
        self.positions = {}     # code -> dict(shares, cost, buy_price, buy_date, sellable_from, meta)
        self.pending = []       # 次日开盘执行：dict(side, code, reason, alloc/shares, meta, created)
        self.trades = []        # 成交记录
        self.nav = []           # [date, equity, cash, n_pos]
        self.last_date = None   # 已处理到的交易日
        self.state = {}         # 策略自用（如神奇公式上次换仓日）
        self.skips = []         # 放弃/未成交记录（一字涨停、高开过多、资金不足一手等）

    # ---------- 成交 ----------
    def buy(self, date, code, name, price, shares, reason, meta=None):
        amt = price * shares
        fee = buy_cost(amt)
        if shares <= 0 or amt + fee > self.cash + 1e-6:
            return False
        self.cash -= amt + fee
        pos = self.positions.get(code)
        if pos:
            tot = pos["shares"] + shares
            pos["cost"] += amt + fee
            pos["shares"] = tot
        else:
            self.positions[code] = dict(shares=shares, cost=amt + fee, buy_price=price, buy_date=str(date.date()),
                                        name=name, meta=meta or {}, init_shares=shares)
        self.trades.append(dict(date=str(date.date()), code=code, name=name, side="买入", price=round(price, 3),
                                shares=shares, amount=round(amt, 2), fee=round(fee, 2), reason=reason, pnl=None))
        return True

    def sell(self, date, code, price, shares, reason):
        pos = self.positions[code]
        shares = min(shares, pos["shares"])
        amt = price * shares
        fee = sell_cost(amt)
        cost_part = pos["cost"] * shares / pos["shares"]
        pnl = amt - fee - cost_part
        self.cash += amt - fee
        pos["cost"] -= cost_part
        pos["shares"] -= shares
        self.trades.append(dict(date=str(date.date()), code=code, name=pos.get("name", ""), side="卖出",
                                price=round(price, 3), shares=shares, amount=round(amt, 2), fee=round(fee, 2),
                                reason=reason, pnl=round(pnl, 2), ret=round(pnl / cost_part, 4) if cost_part else None))
        if pos["shares"] <= 0:
            del self.positions[code]
        return pnl

    # ---------- 估值 ----------
    def equity(self, price_fn):
        return self.cash + sum(p["shares"] * price_fn(c) for c, p in self.positions.items())

    # ---------- 持久化 ----------
    def path(self, base=None):
        return os.path.join(base or C.STATE_DIR, f"{self.sid}.json")

    def save(self, base=None):
        p = self.path(base)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.__dict__, f, ensure_ascii=False, indent=1, default=str)
        os.replace(p + ".tmp", p)

    @classmethod
    def load(cls, sid, name, base=None):
        a = cls(sid, name)
        p = a.path(base)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                a.__dict__.update(json.load(f))
        return a
