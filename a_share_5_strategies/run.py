# -*- coding: utf-8 -*-
"""五策略模拟账户入口。

  python run.py check      检查数据接口是否可用
  python run.py backtest   跑 config.BACKTESTS 里的回测，写《五策略对比报告.md》
  python run.py daily      每日更新 5 个模拟账户并出日报（漏跑的交易日自动补）
"""
import datetime as dt
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from five_strategies import config as C  # noqa: E402


class Tee:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.f = open(path, "a", encoding="utf-8")

    def __call__(self, *a):
        msg = " ".join(str(x) for x in a)
        line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
        print(line, flush=True)
        self.f.write(line + "\n")
        self.f.flush()


def check(src, log):
    ok = True
    tests = [
        ("交易日历", lambda: f"{len(src.trade_dates())} 天，最新 {src.trade_dates()[-1].date()}"),
        ("股票列表", lambda: f"{len(src.stock_list())} 只"),
        ("沪深300 日线", lambda: f"{len(src.index_hist('000300', '2026-01-01', dt.date.today()))} 根"),
        ("沪深300 成分", lambda: f"{len(src.index_cons('000300'))} 只"),
        ("个股日线 600519", lambda: f"{len(src.hist('600519', '2026-01-01', dt.date.today()))} 根"),
    ]

    def fin():
        from five_strategies.fundamentals import Fundamentals
        raw = src.financials("600519")
        miss = [k for k, names in C.FIN_FIELDS.items()
                if not any(n in raw["profit"].columns or n in raw["balance"].columns for n in names)]
        f = Fundamentals(raw)
        return f"利润表 {len(raw['profit'])} 期，缺字段：{miss or '无'}，最近单季扣非EPS同比 {f.p['eps_q_yoy'].dropna().iloc[-1]:.1%}"
    tests.append(("财报 600519", fin))
    tests.append(("行业分类", lambda: f"{len(src.industry_map())} 只"))
    for name, fn in tests:
        try:
            log(f"[检查] {name}：OK，{fn()}")
        except Exception as e:
            ok = False
            log(f"[检查] {name}：失败 {e!r}")
    return ok


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "daily"
    log = Tee(os.path.join(C.LOG_DIR, f"{cmd}_{dt.date.today():%Y%m}.log"))
    from five_strategies.data import AkshareSource
    src = AkshareSource()
    try:
        if cmd == "check":
            sys.exit(0 if check(src, log) else 1)
        elif cmd == "backtest":
            from five_strategies.backtest import run_all
            run_all(src, log=log)
        elif cmd == "daily":
            from five_strategies.daily import run_daily
            run_daily(src, log=log)
        else:
            print(__doc__)
            sys.exit(2)
    except Exception:
        log("[错误] " + traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
