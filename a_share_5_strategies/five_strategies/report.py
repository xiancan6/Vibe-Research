# -*- coding: utf-8 -*-
"""统计与报告（Markdown）。"""
import numpy as np
import pandas as pd

from . import config as C


def nav_series(a):
    if not a.nav:
        return pd.Series(dtype=float)
    return pd.Series([x[1] for x in a.nav], index=pd.to_datetime([x[0] for x in a.nav]))


def max_drawdown(s):
    if s.empty:
        return 0.0
    s = pd.concat([pd.Series([C.INITIAL_CASH]), s.reset_index(drop=True)])
    return float((s / s.cummax() - 1).min())


def bench_return(m, start, end):
    b = m.bench["close"]
    b = b[(b.index >= pd.Timestamp(start)) & (b.index <= pd.Timestamp(end))]
    if b.empty:
        return np.nan, b
    # 基准起点用开始日前一交易日收盘，与账户“从现金起步”对齐
    i0 = m.dates.searchsorted(b.index[0])
    base = m.bench["close"].iloc[i0 - 1] if i0 > 0 else b.iloc[0]
    return float(b.iloc[-1] / base - 1), b / base


def bench_mdd(norm):
    if norm.empty:
        return 0.0
    s = pd.concat([pd.Series([1.0]), norm.reset_index(drop=True)])
    return float((s / s.cummax() - 1).min())


def stats(a, m, start, end):
    s = nav_series(a)
    s = s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))]
    final = float(s.iloc[-1]) if len(s) else C.INITIAL_CASH
    ret = final / C.INITIAL_CASH - 1
    br, _ = bench_return(m, start, end)
    sells = [t for t in a.trades if t["side"] == "卖出" and pd.Timestamp(start) <= pd.Timestamp(t["date"]) <= pd.Timestamp(end)]
    buys = [t for t in a.trades if t["side"] == "买入" and pd.Timestamp(start) <= pd.Timestamp(t["date"]) <= pd.Timestamp(end)]
    wins = [t for t in sells if (t["pnl"] or 0) > 0]
    fees = sum(t["fee"] for t in a.trades if pd.Timestamp(start) <= pd.Timestamp(t["date"]) <= pd.Timestamp(end))
    return dict(name=a.name, final=final, ret=ret, bench=br, excess=ret - br if br == br else np.nan,
                mdd=max_drawdown(s), buys=len(buys), sells=len(sells),
                win_rate=len(wins) / len(sells) if sells else np.nan,
                realized=sum(t["pnl"] or 0 for t in sells), fees=fees, n_pos=len(a.positions))


def pct(x):
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:+.2%}"


def summary_table(rows):
    out = ["| 策略 | 期末权益 | 收益率 | 沪深300 | 超额 | 最大回撤 | 买入笔数 | 卖出笔数 | 胜率(按卖出) | 已实现盈亏 | 费用 | 期末持仓 |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        wr = "—" if np.isnan(r["win_rate"]) else f"{r['win_rate']:.0%}"
        out.append(f"| {r['name']} | {r['final']:,.0f} | {pct(r['ret'])} | {pct(r['bench'])} | {pct(r['excess'])} | "
                   f"{r['mdd']:.2%} | {r['buys']} | {r['sells']} | {wr} | {r['realized']:,.0f} | {r['fees']:,.0f} | {r['n_pos']} |")
    return "\n".join(out)


def trades_table(a, start=None, end=None, limit=None):
    ts = a.trades
    if start:
        ts = [t for t in ts if pd.Timestamp(start) <= pd.Timestamp(t["date"]) <= pd.Timestamp(end)]
    if not ts:
        return "（无成交）"
    if limit:
        ts = ts[-limit:]
    out = ["| 日期 | 代码 | 名称 | 方向 | 价格 | 股数 | 金额 | 费用 | 盈亏 | 原因 |", "|---|---|---|---|---:|---:|---:|---:|---:|---|"]
    for t in ts:
        pnl = "" if t["pnl"] is None else f"{t['pnl']:,.0f}（{t.get('ret', 0):+.1%}）"
        out.append(f"| {t['date']} | {t['code']} | {t['name']} | {t['side']} | {t['price']:.2f} | {t['shares']} | "
                   f"{t['amount']:,.0f} | {t['fee']:.1f} | {pnl} | {t['reason']} |")
    return "\n".join(out)


def holdings_table(a, m, i):
    if not a.positions:
        return "（空仓）"
    out = ["| 代码 | 名称 | 股数 | 买入日 | 买价 | 现价 | 浮盈 |", "|---|---|---:|---|---:|---:|---:|"]
    for c, p in a.positions.items():
        px = m.last_close(c, i)
        fl = p["shares"] * px - p["cost"]
        out.append(f"| {c} | {p.get('name', '')} | {p['shares']} | {p['buy_date']} | {p['buy_price']:.2f} | {px:.2f} | "
                   f"{fl:,.0f}（{fl / p['cost']:+.1%}） |")
    return "\n".join(out)


def pending_table(a):
    if not a.pending:
        return "（无）"
    return "\n".join(f"- {'买入' if o['side'] == 'buy' else '卖出'} {o['code']}：{o['reason']}" for o in a.pending)


def skips_text(a, start, end):
    s = [x for x in a.skips if pd.Timestamp(start) <= pd.Timestamp(x["date"]) <= pd.Timestamp(end)]
    if not s:
        return ""
    return "\n放弃/未成交：\n" + "\n".join(f"- {x['date']} {x['code']}：{x['reason']}" for x in s)
