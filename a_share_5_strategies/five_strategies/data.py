# -*- coding: utf-8 -*-
"""数据源：akshare（东方财富/新浪/中证），带本地缓存。

所有接口都做了新旧函数名兼容（akshare 不同版本改过名）。
测试时可以换成 tests/fake_source.py 里的假数据源，接口一致。
"""
import datetime as dt
import os
import pickle
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

from . import config as C


def _ak():
    import akshare as ak  # 延迟导入，测试时不需要
    return ak


def _ak_func(*names):
    ak = _ak()
    for n in names:
        f = getattr(ak, n, None)
        if f is not None:
            return f
    raise AttributeError("akshare 中找不到函数：" + " / ".join(names) + "，请升级 akshare：pip install -U akshare")


def _retry(fn, *a, **kw):
    last = None
    for k in range(C.DOWNLOAD_RETRY):
        try:
            out = fn(*a, **kw)
            if C.DOWNLOAD_SLEEP:
                time.sleep(C.DOWNLOAD_SLEEP)
            return out
        except Exception as e:  # 网络抖动、限流
            last = e
            time.sleep(1.5 * (k + 1))
    raise last


def _load(path):
    with open(path, "rb") as f:
        return pickle.load(f)


def _save(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        pickle.dump(obj, f)
    os.replace(tmp, path)


def _fresh(path, days):
    return os.path.exists(path) and (time.time() - os.path.getmtime(path)) < days * 86400


def _d(x):
    return pd.Timestamp(x).normalize()


HIST_COLS = {"日期": "date", "开盘": "open", "收盘": "close", "最高": "high", "最低": "low",
             "成交量": "vol", "成交额": "amount", "涨跌幅": "pct", "换手率": "turnover"}


class AkshareSource:
    """真实数据源。"""

    def __init__(self, cache_dir=None):
        self.dir = cache_dir or C.DATA_DIR
        os.makedirs(self.dir, exist_ok=True)

    # ---------- 交易日历 ----------
    def trade_dates(self):
        path = os.path.join(self.dir, "trade_dates.pkl")
        if _fresh(path, 5):
            return _load(path)
        f = _ak_func("tool_trade_date_hist_sina", "calendar_trade_date_hist_sina")
        df = _retry(f)
        dates = sorted(pd.to_datetime(df["trade_date"]).dt.normalize().tolist())
        _save(dates, path)
        return dates

    # ---------- 股票列表（代码、名称） ----------
    def stock_list(self):
        path = os.path.join(self.dir, "stock_list.pkl")
        if _fresh(path, 1):
            return _load(path)
        try:
            spot = self.spot()
            df = spot[["code", "name"]].copy()
        except Exception:
            df = _retry(_ak_func("stock_info_a_code_name"))
            df = df.rename(columns={"证券代码": "code", "证券简称": "name"})[["code", "name"]]
        df["code"] = df["code"].astype(str).str.zfill(6)
        _save(df, path)
        return df

    def spot(self):
        """当日全市场快照（收盘后调用即当日日线）。"""
        df = _retry(_ak_func("stock_zh_a_spot_em"))
        df = df.rename(columns={"代码": "code", "名称": "name", "今开": "open", "最新价": "close",
                                "最高": "high", "最低": "low", "成交量": "vol", "成交额": "amount",
                                "涨跌幅": "pct", "换手率": "turnover", "昨收": "prev_close",
                                "总市值": "total_mv", "流通市值": "float_mv"})
        df["code"] = df["code"].astype(str).str.zfill(6)
        return df

    # ---------- 指数成分 ----------
    def index_cons(self, index_code):
        path = os.path.join(self.dir, f"cons_{index_code}.pkl")
        if _fresh(path, 7):
            return _load(path)
        df = _retry(_ak_func("index_stock_cons_csindex"), symbol=index_code)
        codes = sorted(df["成分券代码"].astype(str).str.zfill(6).unique().tolist())
        _save(codes, path)
        return codes

    # ---------- 个股日线（前复权） ----------
    def _hist_path(self, code):
        return os.path.join(self.dir, "hist", f"{code}.pkl")

    def _fetch_hist(self, code, start, end):
        f = _ak_func("stock_zh_a_hist", "stock_zh_a_hist_em")
        df = _retry(f, symbol=code, period="daily", start_date=start.strftime("%Y%m%d"),
                    end_date=end.strftime("%Y%m%d"), adjust=C.PRICE_ADJUST)
        if df is None or len(df) == 0:
            return pd.DataFrame(columns=list(HIST_COLS.values())).set_index("date")
        df = df.rename(columns=HIST_COLS)[list(HIST_COLS.values())]
        df["date"] = pd.to_datetime(df["date"]).dt.normalize()
        return df.set_index("date").sort_index().astype(float)

    def hist(self, code, start, end):
        """返回 [start, end] 的日线；缓存覆盖不全时重新下载。

        缓存元数据记录请求过的区间，避免对停牌/新股反复下载。
        """
        start, end = _d(start), _d(end)
        path = self._hist_path(code)
        if os.path.exists(path):
            obj = _load(path)
            if obj["start"] <= start and obj["end"] >= end:
                df = obj["df"]
                return df.loc[(df.index >= start) & (df.index <= end)]
            # 只缺尾部：增量下载，若重叠那天收盘对不上（除权导致前复权价变化）则全量重下
            if obj["start"] <= start and obj["end"] < end and len(obj["df"]):
                last = obj["df"].index[-1]
                inc = self._fetch_hist(code, last, end)
                if len(inc) and last in inc.index and abs(inc.loc[last, "close"] - obj["df"].loc[last, "close"]) < 1e-3:
                    df = pd.concat([obj["df"], inc[inc.index > last]])
                    _save({"start": obj["start"], "end": end, "df": df}, path)
                    return df.loc[(df.index >= start) & (df.index <= end)]
                start = min(start, obj["start"])
        df = self._fetch_hist(code, start, end)
        _save({"start": start, "end": end, "df": df}, path)
        return df

    def hist_many(self, codes, start, end, progress=True):
        out = {}
        todo = list(codes)
        done = 0
        with ThreadPoolExecutor(max_workers=C.DOWNLOAD_THREADS) as ex:
            futs = {ex.submit(self.hist, c, start, end): c for c in todo}
            for fu in as_completed(futs):
                c = futs[fu]
                try:
                    out[c] = fu.result()
                except Exception as e:
                    print(f"  [行情] {c} 下载失败：{e}")
                done += 1
                if progress and done % 500 == 0:
                    print(f"  [行情] {done}/{len(todo)}")
        return out

    def append_spot_bar(self, date):
        """收盘后用一次快照给缓存补当天日线（每日任务提速）。

        仅对缓存截止到上一交易日、且快照昨收与缓存收盘一致（无除权）的股票生效，返回成功补上的代码集合。
        """
        date = _d(date)
        spot = self.spot()
        ok = set()
        for r in spot.itertuples(index=False):
            path = self._hist_path(r.code)
            if not os.path.exists(path) or pd.isna(r.close) or pd.isna(r.open) or not r.vol:
                continue
            obj = _load(path)
            df = obj["df"]
            if not len(df) or df.index[-1] >= date:
                continue
            if abs(df["close"].iloc[-1] - r.prev_close) > 1e-3:
                continue  # 除权或停牌，交给增量下载
            row = pd.DataFrame([{"open": r.open, "close": r.close, "high": r.high, "low": r.low,
                                 "vol": r.vol, "amount": r.amount, "pct": r.pct, "turnover": r.turnover}],
                               index=pd.DatetimeIndex([date], name="date")).astype(float)
            _save({"start": obj["start"], "end": date, "df": pd.concat([df, row])}, path)
            ok.add(r.code)
        return ok

    # ---------- 指数日线 ----------
    def index_hist(self, code, start, end):
        path = os.path.join(self.dir, f"index_{code}.pkl")
        start, end = _d(start), _d(end)
        if os.path.exists(path):
            df = _load(path)
            if len(df) and df.index[0] <= start and df.index[-1] >= end:
                return df.loc[start:end]
        try:
            f = _ak_func("index_zh_a_hist", "index_zh_hist_em")
            df = _retry(f, symbol=code, period="daily", start_date="20100101", end_date="20500101")
            df = df.rename(columns=HIST_COLS)
        except Exception:
            f = _ak_func("stock_zh_index_daily")
            prefix = "sh" if code.startswith("000") else "sz"
            df = _retry(f, symbol=prefix + code)
        df["date"] = pd.to_datetime(df["date"]).dt.normalize()
        df = df.set_index("date").sort_index()[["open", "high", "low", "close"]].astype(float)
        _save(df, path)
        return df.loc[start:end]

    # ---------- 财报（按报告期，含公告日） ----------
    @staticmethod
    def _secu(code):
        return ("SH" if code.startswith(("6", "9")) else "SZ") + code

    def financials(self, code):
        path = os.path.join(self.dir, "fin", f"{code}.pkl")
        if _fresh(path, C.FIN_CACHE_DAYS):
            return _load(path)
        prof = _retry(_ak_func("stock_profit_sheet_by_report_em"), symbol=self._secu(code))
        bal = _retry(_ak_func("stock_balance_sheet_by_report_em"), symbol=self._secu(code))
        obj = {"profit": prof, "balance": bal}
        _save(obj, path)
        return obj

    def financials_many(self, codes):
        out = {}
        with ThreadPoolExecutor(max_workers=max(1, C.DOWNLOAD_THREADS // 2)) as ex:
            futs = {ex.submit(self.financials, c): c for c in codes}
            n = 0
            for fu in as_completed(futs):
                c = futs[fu]
                try:
                    out[c] = fu.result()
                except Exception as e:
                    print(f"  [财报] {c} 下载失败：{e}")
                n += 1
                if n % 300 == 0:
                    print(f"  [财报] {n}/{len(codes)}")
        return out

    # ---------- 行业 ----------
    def industry_map(self):
        path = os.path.join(self.dir, "industry.pkl")
        if _fresh(path, 30):
            return _load(path)
        f = _ak_func("stock_yjbb_em")
        today = dt.date.today()
        m = {}
        # 依次尝试最近几个报告期，取第一个可用的
        for y in (today.year, today.year - 1):
            for md in ("0930", "0630", "0331", "1231"):
                d = f"{y}{md}"
                if d > today.strftime("%Y%m%d"):
                    continue
                try:
                    df = _retry(f, date=d)
                    if df is not None and len(df):
                        for code, ind in zip(df["股票代码"].astype(str).str.zfill(6), df["所处行业"]):
                            m[code] = str(ind)
                        _save(m, path)
                        return m
                except Exception:
                    continue
        _save(m, path)
        return m
