# -*- coding: utf-8 -*-
"""回测：按 config.BACKTESTS 跑，并写《五策略对比报告.md》。"""
import datetime as dt
import json
import os

import pandas as pd

from . import config as C
from . import report as R
from .account import Account
from .engine import Engine
from .loader import build_world

NOTES = """## 口径说明

- 纯模拟记账，不连券商、不下真实订单。每个策略独立一个 10 万元账户，费用：佣金万2.5（最低5元）、印花税0.05%（卖）、过户费0.001%（在 config.py 修改）。
- 行情为前复权日线：优先东方财富，东财限流时自动改用腾讯证券（本次报告在云端生成，东财对云服务器限流，全部用的腾讯行情）；信号和成交价都用前复权价（近似处理分红除权）。
- T+1：信号日收盘选股，次日开盘买（尾盘法为信号日收盘价买）；当日买入当日不卖。一字涨停买不进放弃；卖出价位于跌停价则卖不出，顺延到下一交易日开盘；停牌顺延。
- 一手 100 股，按「总权益 ÷ 最大持仓数」等额分配，不足一手跳过。
- 股票池排除 ST（按当前名称）、北交所、上市不满 1 年（尾盘法放宽到 60 个交易日）。尾盘法、Qullamaggie 扫全市场；Minervini、CAN SLIM、神奇公式用沪深300+中证500+中证1000 当前成分股（有幸存者偏差）。
- 盘中价格类退出（止损价、止盈价、+3%）用日线最高/最低判断是否触及；开盘已越过则按开盘价成交。同一天既触及止损又触及止盈时，按先止损处理（保守）。
- 尾盘法：次日开盘<买价开盘卖；否则最高≥买价×1.03 按 +3% 卖；否则次日收盘卖；收盘跌停卖不出则顺延，最长 3 天。
- Qullamaggie：涨幅按收盘价对比 22/67/126 日前；横盘区间取信号日前 10–40 日中满足条件的最长一段；硬止损 = 买价×(1−min(ADR, 8%))；收盘跌破信号日最低价次日开盘卖；第 3–5 天收盘盈利卖一半（只有一手则不拆）；之后 ADR≥6% 跌破 10 日线、否则跌破 20 日线次日开盘卖。
- Minervini：盈利 20% 按收盘价判断，触发后止损价移到买价。
- CAN SLIM：单季扣非 EPS = 单季扣非归母净利润 ÷ 期末总股本；季报累计数拆单季；财报按公告日之后才可用（缺公告日按法定最晚披露日）；年度 EPS 用年报基本每股收益，近 3 年逐年增长且 3 年复合≥25%；ROE = 年报归母净利润 ÷ 期末归母权益；沪深300 收盘在 50 日均线上才开新仓；机构持股未纳入。
- 神奇公式：EBIT = 利润总额 + 财务费用（近四季 TTM）；有息负债 = 短期借款 + 长期借款 + 应付债券 + 一年内到期非流动负债；总市值 = 收盘价 × 总股本（股本字段与「归母净利润÷基本每股收益」相差超过 30% 的公司，如面值 0.1 元的紫金矿业，改用后者反推股数）；按公式，账上现金接近或超过市值的公司（如央企工程、军工）EV 很小，盈利收益率会很高、排名靠前；行业按东方财富行业名称排除金融、公用事业。持有约 244 个交易日换仓。
- 财报接口返回的是最新口径，个别公司事后追溯调整会带来少量前视偏差。
"""


def run_all(src, out_dir=None, log=print):
    out_dir = out_dir or C.REPORT_DIR
    os.makedirs(out_dir, exist_ok=True)
    sids = sorted({s for b in C.BACKTESTS for s in b["sids"]})
    start = min(pd.Timestamp(b["start"]) for b in C.BACKTESTS)
    end = max(pd.Timestamp(b["end"]) for b in C.BACKTESTS)
    m, strats, _ = build_world(src, sids, start, end, log=log)
    eng = Engine(m)
    results = []
    for b in C.BACKTESTS:
        dates = m.dates[(m.dates >= pd.Timestamp(b["start"])) & (m.dates <= pd.Timestamp(b["end"]))]
        i0, i1 = m.i(dates[0]), m.i(dates[-1])
        accts = {}
        for sid in b["sids"]:
            log(f"[回测] {b['tag']} {strats[sid].name} {dates[0].date()} ~ {dates[-1].date()}")
            a = Account(sid, strats[sid].name)
            eng.run(strats[sid], a, i0, i1)
            accts[sid] = a
            a.save(os.path.join(out_dir, "backtest_accounts", b["tag"]))
        results.append((b, dates, accts))
    path = write_report(m, results, out_dir)
    log(f"[报告] {path}")
    return path, results, m


def write_report(m, results, out_dir):
    lines = [f"# 五策略模拟账户对比报告", "",
             f"生成时间：{dt.datetime.now():%Y-%m-%d %H:%M}　基准：沪深300（000300）　每个策略初始资金 {C.INITIAL_CASH:,.0f} 元", ""]
    for b, dates, accts in results:
        lines += [f"## {b['tag']}回测（{dates[0].date()} ~ {dates[-1].date()}，{len(dates)} 个交易日）", ""]
        rows = [R.stats(a, m, dates[0], dates[-1]) for a in accts.values()]
        lines += [R.summary_table(rows), ""]
        # 每日净值
        br, bnorm = R.bench_return(m, dates[0], dates[-1])
        nav = {sid: R.nav_series(a) for sid, a in accts.items()}
        step = max(1, len(dates) // 30)   # 长回测抽样显示，避免表格过长
        show = list(dates[::step])
        if dates[-1] not in show:
            show.append(dates[-1])
        hdr = "| 日期 | " + " | ".join(accts[s].name for s in accts) + " | 沪深300 |"
        lines += ["每日净值（相对初始资金）：", "", hdr, "|---|" + "---:|" * (len(accts) + 1)]
        for d in show:
            vals = [f"{nav[s].get(d, float('nan')) / C.INITIAL_CASH:.4f}" for s in accts]
            lines.append(f"| {d.date()} | " + " | ".join(vals) + f" | {bnorm.get(d, float('nan')):.4f} |")
        lines.append("")
        for sid, a in accts.items():
            lines += [f"### {a.name}：成交明细", "", R.trades_table(a), R.skips_text(a, dates[0], dates[-1]), "",
                      f"期末持仓（{dates[-1].date()}）：", "", R.holdings_table(a, m, m.i(dates[-1])), ""]
    lines += [NOTES]
    path = os.path.join(out_dir, "五策略对比报告.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    # 结构化结果，便于再加工
    summ = {b["tag"]: [R.stats(a, m, dates[0], dates[-1]) for a in accts.values()] for b, dates, accts in results}
    with open(os.path.join(out_dir, "backtest_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summ, f, ensure_ascii=False, indent=1, default=float)
    return path
