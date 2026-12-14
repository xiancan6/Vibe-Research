# -*- coding: utf-8 -*-
"""财报处理：累计数拆单季、按公告日取数（公告日之后的交易日才能用）。"""
import math

import numpy as np
import pandas as pd

from . import config as C


def _pick(df, key):
    for name in C.FIN_FIELDS[key]:
        if name in df.columns:
            return pd.to_numeric(df[name], errors="coerce")
    return pd.Series(np.nan, index=df.index)


def _date(df, key):
    for name in C.FIN_FIELDS[key]:
        if name in df.columns:
            return pd.to_datetime(df[name], errors="coerce").dt.normalize()
    return pd.Series(pd.NaT, index=df.index)


def _single_quarter(cum: pd.Series, rdate: pd.Series):
    """按报告期把累计数拆成单季。缺上一期的季度记 NaN。"""
    s = pd.Series(cum.values, index=pd.DatetimeIndex(rdate.values))
    out = pd.Series(np.nan, index=s.index)
    for d, v in s.items():
        if d.month == 3:
            out[d] = v
        else:
            prev = d - pd.offsets.QuarterEnd(1)
            if prev in s.index and not math.isnan(s[prev]):
                out[d] = v - s[prev]
    return out


class Fundamentals:
    """单只股票的财报时间序列。"""

    def __init__(self, raw):
        prof = raw.get("profit") if raw else None
        bal = raw.get("balance") if raw else None
        self.ok = prof is not None and len(prof) > 0
        if not self.ok:
            return
        p = pd.DataFrame({
            "rdate": _date(prof, "report_date"),
            "notice": _date(prof, "notice_date"),
            "rev": _pick(prof, "revenue"),
            "dnp": _pick(prof, "deduct_np"),
            "np": _pick(prof, "parent_np"),
            "tp": _pick(prof, "total_profit"),
            "fe": _pick(prof, "finance_expense"),
            "eps": _pick(prof, "basic_eps"),
        }).dropna(subset=["rdate"])
        p = p[p["rdate"].dt.month.isin([3, 6, 9, 12])]
        p = p.sort_values("rdate").drop_duplicates("rdate", keep="last").set_index("rdate")
        # 公告日缺失时按法定最晚披露日估计
        est = p.index.map(_deadline)
        p["notice"] = p["notice"].fillna(pd.Series(est, index=p.index))
        if bal is not None and len(bal):
            b = pd.DataFrame({
                "rdate": _date(bal, "report_date"),
                "notice_b": _date(bal, "notice_date"),
                "cash": _pick(bal, "monetary_funds"),
                "fa": _pick(bal, "fixed_asset"),
                "ca": _pick(bal, "current_assets"),
                "cl": _pick(bal, "current_liab"),
                "sl": _pick(bal, "short_loan"),
                "ll": _pick(bal, "long_loan"),
                "bp": _pick(bal, "bonds_payable"),
                "nc1": _pick(bal, "noncurrent_1y"),
                "shares": _pick(bal, "share_capital"),
                "eq": _pick(bal, "parent_equity"),
            }).dropna(subset=["rdate"]).sort_values("rdate").drop_duplicates("rdate", keep="last").set_index("rdate")
            p = p.join(b, how="left")
        else:
            for k in ("notice_b", "cash", "fa", "ca", "cl", "sl", "ll", "bp", "nc1", "shares", "eq"):
                p[k] = np.nan
        p["shares"] = p["shares"].ffill()
        # 股本字段是“金额”，面值不是 1 元（如紫金矿业 0.1 元）或字段口径异常时与股数对不上：
        # 用 归母净利润 ÷ 基本每股收益 反推股数；与股本字段相差超过 30% 时改用反推值
        ok = (p["eps"].abs() > 0.05) & (p["np"].abs() > 0) & (p["shares"] > 0)
        if ok.any():
            implied = (p["np"] / p["eps"]).where(ok)
            ratio = float((implied / p["shares"])[ok].median())
            if not 0.77 < ratio < 1.3:
                p["shares"] = implied.ffill().bfill()
        p["dnp_q"] = _single_quarter(p["dnp"], p.index.to_series())
        p["rev_q"] = _single_quarter(p["rev"], p.index.to_series())
        p["eps_q"] = p["dnp_q"] / p["shares"]          # 单季扣非 EPS
        # 同比（上年同季 > 0 才有意义）
        for k in ("eps_q", "rev_q"):
            prev = p[k].reindex(p.index - pd.DateOffset(years=1)).to_numpy()
            prev = pd.Series(prev, index=p.index)
            p[k + "_yoy"] = np.where(prev > 0, p[k] / prev - 1, np.nan)
        self.p = p

    # 截至 date（不含当日公告）可用的报告期
    def available(self, date):
        if not self.ok:
            return None
        date = pd.Timestamp(date)
        a = self.p[self.p["notice"] < date]
        return a if len(a) else None

    # ---------- CAN SLIM ----------
    def canslim(self, date, cfg):
        """返回 (是否通过, 说明)。"""
        a = self.available(date)
        if a is None or len(a) < 8:
            return False, "财报不足"
        last = a.iloc[-1]
        eps_yoy = last["eps_q_yoy"]
        if not (eps_yoy >= cfg["q_eps_yoy_min"]):
            return False, "单季EPS同比不足"
        rev_yoy = a["rev_q_yoy"].iloc[-cfg["rev_accel_quarters"]:]
        accel = len(rev_yoy) == cfg["rev_accel_quarters"] and rev_yoy.notna().all() and \
            all(rev_yoy.iloc[k] < rev_yoy.iloc[k + 1] for k in range(len(rev_yoy) - 1))
        if not (last["rev_q_yoy"] >= cfg["q_rev_yoy_min"] or accel):
            return False, "营收同比不足且未加速"
        ann = a[a.index.month == 12]
        n = cfg["annual_years"]
        if len(ann) < n + 1:
            return False, "年报不足"
        eps = ann["eps"].iloc[-(n + 1):].to_numpy()
        if np.isnan(eps).any() or eps[0] <= 0 or not all(eps[k] < eps[k + 1] for k in range(n)):
            return False, "年度EPS非逐年增长"
        cagr = (eps[-1] / eps[0]) ** (1 / n) - 1
        if cagr < cfg["annual_cagr_min"]:
            return False, "EPS复合增速不足"
        la = ann.iloc[-1]
        roe = la["np"] / la["eq"] if la["eq"] and la["eq"] > 0 else np.nan
        if not (roe >= cfg["roe_min"]):
            return False, "ROE不足"
        return True, f"EPS同比{eps_yoy:.0%} 营收同比{last['rev_q_yoy']:.0%} 3年复合{cagr:.0%} ROE{roe:.0%}"

    def eps_slowing(self, date, quarters=2):
        """单季 EPS 同比增速连续 quarters 季放缓。"""
        a = self.available(date)
        if a is None:
            return False
        g = a["eps_q_yoy"].dropna().iloc[-(quarters + 1):]
        if len(g) < quarters + 1:
            return False
        return all(g.iloc[k] > g.iloc[k + 1] for k in range(quarters))

    # ---------- 神奇公式 ----------
    def magic(self, date, price, use_ttm=True):
        """返回 dict(ebit, ev, ey, roc, total_mv) 或 None。"""
        a = self.available(date)
        if a is None:
            return None
        last = a.iloc[-1]
        rd = a.index[-1]
        ebit_cum = a["tp"] + a["fe"].fillna(0)
        if use_ttm and rd.month != 12:
            prev_fy = pd.Timestamp(year=rd.year - 1, month=12, day=31)
            same_prev = rd - pd.DateOffset(years=1)
            same_prev = same_prev + pd.offsets.QuarterEnd(0)
            if prev_fy in a.index and same_prev in a.index:
                ebit = ebit_cum[rd] + ebit_cum[prev_fy] - ebit_cum[same_prev]
            else:
                return None
        elif use_ttm:
            ebit = ebit_cum[rd]
        else:
            ann = a[a.index.month == 12]
            if not len(ann):
                return None
            ebit = ebit_cum[ann.index[-1]]
        shares = last["shares"]
        if not (shares > 0) or not (price > 0) or math.isnan(ebit):
            return None
        total_mv = price * shares
        debt = np.nansum([last["sl"], last["ll"], last["bp"], last["nc1"]])
        cash = 0 if math.isnan(last["cash"]) else last["cash"]
        ev = total_mv + debt - cash
        sl = 0 if math.isnan(last["sl"]) else last["sl"]
        capital = np.nansum([last["fa"], last["ca"]]) - cash - (np.nan_to_num(last["cl"]) - sl)
        if math.isnan(last["ca"]) or math.isnan(last["cl"]):
            return None
        return dict(ebit=ebit, ev=ev, total_mv=total_mv, capital=capital,
                    ey=ebit / ev if ev > 0 else np.nan,
                    roc=ebit / capital if capital > 0 else np.nan)


def _deadline(rd):
    """法定最晚披露日：一季报 4/30、半年报 8/31、三季报 10/31、年报次年 4/30。"""
    rd = pd.Timestamp(rd)
    if rd.month == 3:
        return pd.Timestamp(rd.year, 4, 30)
    if rd.month == 6:
        return pd.Timestamp(rd.year, 8, 31)
    if rd.month == 9:
        return pd.Timestamp(rd.year, 10, 31)
    return pd.Timestamp(rd.year + 1, 4, 30)
