# -*- coding: utf-8 -*-
"""每日更新：把 5 个模拟账户推进到最近一个已收盘交易日，并出日报。

漏跑的交易日会自动补上（从各账户上次处理日的下一天开始，首次从 LIVE_START_DATE 开始）。
"""
import datetime as dt
import os

import pandas as pd

from . import config as C
from . import report as R
from .account import Account
from .engine import Engine
from .loader import build_world


def target_date(src, now=None):
    now = now or dt.datetime.now()
    today = pd.Timestamp(now.date())
    days = [d for d in src.trade_dates() if d <= today]
    hh, mm = map(int, C.DAILY_RUN_AFTER.split(":"))
    if days and days[-1] == today and (now.hour, now.minute) < (hh, mm):
        days = days[:-1]
    return days[-1]


def run_daily(src, now=None, log=print, state_dir=None, report_dir=None):
    state_dir = state_dir or C.STATE_DIR
    report_dir = report_dir or C.REPORT_DIR
    tgt = target_date(src, now)
    live0 = pd.Timestamp(C.LIVE_START_DATE)
    if tgt < live0:
        log(f"[日更] 最近收盘日 {tgt.date()} 早于开始日 {live0.date()}，无需处理")
        return None
    names = {"s1": C.S1["name"], "s2": C.S2["name"], "s3": C.S3["name"], "s4": C.S4["name"], "s5": C.S5["name"]}
    accts = {s: Account.load(s, names[s], state_dir) for s in C.STRATEGY_IDS}
    starts = [pd.Timestamp(a.last_date) + pd.Timedelta(days=1) if a.last_date else live0 for a in accts.values()]
    start = min(starts)
    if start > tgt:
        log(f"[日更] 账户已更新到 {tgt.date()}，重新生成日报")
        start = tgt
    # 收盘后当天：先用一次全市场快照给缓存补当天K线（加速）
    if hasattr(src, "append_spot_bar") and tgt == pd.Timestamp(dt.date.today()):
        try:
            n = len(src.append_spot_bar(tgt))
            log(f"[数据] 快照补齐当日K线 {n} 只")
        except Exception as e:
            log(f"[数据] 快照补齐失败（改为逐只下载）：{e}")
    m, strats, _ = build_world(src, C.STRATEGY_IDS, start, tgt, log=log)
    eng = Engine(m)
    it = m.i(tgt)
    for sid, a in accts.items():
        s0 = pd.Timestamp(a.last_date) + pd.Timedelta(days=1) if a.last_date else live0
        idx = [i for i, d in enumerate(m.dates) if s0 <= d <= tgt]
        if idx:
            log(f"[日更] {a.name}：处理 {m.dates[idx[0]].date()} ~ {tgt.date()}")
            eng.run(strats[sid], a, idx[0], idx[-1])
            a.save(state_dir)
    path = write_daily(m, accts, tgt, live0, report_dir)
    log(f"[日报] {path}")
    return path


def write_daily(m, accts, tgt, live0, report_dir):
    i = m.i(tgt)
    d = tgt.date()
    lines = [f"# 五策略模拟账户日报 {d}", "",
             f"自 {live0.date()} 起每个策略 10 万元模拟账户（纯记账，非真实交易）。基准：沪深300。", "",
             "## 累计表现", "",
             R.summary_table([R.stats(a, m, live0, tgt) for a in accts.values()]), ""]
    for a in accts.values():
        today = [t for t in a.trades if t["date"] == str(d)]
        lines += [f"## {a.name}", "",
                  f"权益 {R.nav_series(a).get(tgt, float('nan')):,.0f} 元，现金 {a.cash:,.0f} 元", "",
                  "今日成交：", "", R.trades_table(a, d, d) if today else "（无）", R.skips_text(a, d, d), "",
                  "当前持仓：", "", R.holdings_table(a, m, i), "",
                  "下一交易日开盘待执行：", "", R.pending_table(a), ""]
        if a.sid == "s5" and a.state.get("rebalance_date"):
            lines += [f"上次选股/换仓日：{a.state['rebalance_date']}（约 {C.S5['hold_trading_days']} 个交易日后换仓）", ""]
    out = os.path.join(report_dir, "日报")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"日报_{d:%Y%m%d}.md")
    text = "\n".join(lines)
    for p in (path, os.path.join(report_dir, "最新日报.md")):
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
    return path
