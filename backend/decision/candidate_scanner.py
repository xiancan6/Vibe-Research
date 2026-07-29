"""候选股扫描器 —— 扫描A股股票池，运行决策引擎，返回排名前N的候选股。"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone, timedelta
from typing import Optional

from .models import StockDecision, DecisionRun, Action
from .engine import DecisionEngine, DECISION_DIR

BEIJING = timezone(timedelta(hours=8))

# A股全市场代码（沪深主板+创业板+科创板）
# 实际扫描时动态获取
SCAN_RESULTS_DIR = os.path.join(DECISION_DIR, "scans")


class CandidateScanner:
    """A股候选股扫描器。

    扫描全市场或指定股票池，运行baseline_v0_1，返回高分候选。
    """

    def __init__(self, engine: DecisionEngine | None = None):
        self.engine = engine or DecisionEngine()
        os.makedirs(SCAN_RESULTS_DIR, exist_ok=True)

    def scan_all_a_shares(self, limit: int = 20) -> list[StockDecision]:
        """扫描全A股。

        注意：全市场扫描需要大量API调用，这里返回示意结果。
        实际生产环境中应分批执行、缓存K线数据。
        """
        # 获取行业板块列表作为股票池（东财行业板块成分股）
        # 这里返回空列表，实际实现需要调用 astock 获取全市场代码
        return self._scan_from_codes([], limit=limit)

    def scan_from_codes(
        self,
        codes: list[str],
        portfolio_holdings: list[dict] | None = None,
        limit: int = 20,
    ) -> list[StockDecision]:
        """从指定股票列表执行扫描。"""
        return self._scan_from_codes(codes, portfolio_holdings, limit)

    def _scan_from_codes(
        self,
        codes: list[str],
        portfolio_holdings: list[dict] | None = None,
        limit: int = 20,
    ) -> list[StockDecision]:
        """从代码列表扫描（子类可覆盖实现数据获取）。"""
        decisions = []
        owned_codes = {h["code"] for h in (portfolio_holdings or [])}

        for code in codes:
            # 子类应覆盖此方法，实现实际数据获取和决策
            # 这里只返回空决策占位
            decision = StockDecision(
                code=code,
                action=Action.NO_DECISION,
                missing_data=["扫描器需要子类实现实际数据获取"],
            )
            decisions.append(decision)

        # 按分数排序
        decisions.sort(key=lambda d: d.score, reverse=True)
        return decisions[:limit]

    def save_scan(self, decisions: list[StockDecision], scan_type: str = "auto") -> str:
        """保存扫描结果。"""
        ts = datetime.now(BEIJING).strftime("%Y%m%d_%H%M%S")
        path = os.path.join(SCAN_RESULTS_DIR, f"scan_{scan_type}_{ts}.json")
        data = {
            "scan_type": scan_type,
            "timestamp": ts,
            "strategy_version": self.engine.strategy.version,
            "total_scanned": len(decisions),
            "candidates": [d.to_dict() for d in decisions[:20]],
            "config": self.engine.cfg.__dict__,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return path

    def load_recent_scans(self, limit: int = 10) -> list[dict]:
        """加载最近的扫描记录。"""
        if not os.path.isdir(SCAN_RESULTS_DIR):
            return []
        files = sorted(
            [os.path.join(SCAN_RESULTS_DIR, f) for f in os.listdir(SCAN_RESULTS_DIR)],
            key=os.path.getmtime, reverse=True,
        )[:limit]
        results = []
        for f in files:
            try:
                with open(f, encoding="utf-8") as fp:
                    results.append(json.load(fp))
            except Exception:
                continue
        return results


class DataAwareCandidateScanner(CandidateScanner):
    """支持从A股数据源获取真实数据的候选扫描器。

    需要接入 astock 模块获取个股数据。
    """

    def __init__(self, engine: DecisionEngine | None = None):
        super().__init__(engine)
        self._astock = None

    def _get_astock(self):
        if self._astock is None:
            import backend.astock as astock_mod
            self._astock = astock_mod
        return self._astock

    def _fetch_quote(self, code: str) -> dict | None:
        """获取个股行情。"""
        try:
            astock = self._get_astock()
            quotes = astock.tencent_quote([code])
            return quotes.get(code)
        except Exception:
            return None

    def _fetch_kline(self, code: str, days: int = 100) -> list[dict] | None:
        """获取K线数据。"""
        try:
            astock = self._get_astock()
            return astock.kline(code, category=4, offset=days)
        except Exception:
            return None

    def _fetch_financials(self, code: str) -> dict | list | None:
        """获取财务数据。"""
        try:
            astock = self._get_astock()
            return astock.financials(code)
        except Exception:
            return None

    def _fetch_info(self, code: str) -> dict | None:
        """获取个股基本面信息。"""
        try:
            astock = self._get_astock()
            return astock.individual_info(code)
        except Exception:
            return None
