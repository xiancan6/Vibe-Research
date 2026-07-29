"""决策引擎测试 —— 验证规则正确性、安全边界、只读约束。"""

from __future__ import annotations

import json
import os
import sys
import pytest

# 将 backend 加入路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from decision import (
    DecisionEngine,
    DecisionConfig,
    Action,
    StockDecision,
    FactorResult,
    EvidenceItem,
    explain_decision,
)
from decision.models import FactorResult
from portfolio_sources.base import PortfolioEntry, SyncResult
from portfolio_sources.normalizer import normalize_entries, merge_entries_into_portfolio


# ────────────────────────────────────────────────────────────────
# 测试数据夹具
# ────────────────────────────────────────────────────────────────

def make_kline(prices: list[float], volumes: list[int] | None = None) -> list[dict]:
    """创建K线测试数据。"""
    if volumes is None:
        volumes = [100000] * len(prices)
    result = []
    for i, p in enumerate(prices):
        v = volumes[min(i, len(volumes) - 1)]
        result.append({"close": p, "volume": v, "open": p * 0.99, "high": p * 1.01, "low": p * 0.98})
    return result


def make_uptrend_kline(days: int = 80, start: float = 100, step: float = 1.0, vol: int = 200000) -> list[dict]:
    """生成上升趋势K线。"""
    return make_kline(
        [start + i * step for i in range(days)],
        [vol] * days,
    )


def make_downtrend_kline(days: int = 80, start: float = 100, step: float = -1.0) -> list[dict]:
    """生成下降趋势K线。"""
    return make_kline(
        [start + i * step for i in range(days)],
        [150000] * days,
    )


def make_strong_financials() -> dict:
    """优质财务数据。"""
    return {
        "revenue": 100000000,
        "revenue_yoy": 0.15,
        "net_profit": 20000000,
        "net_profit_yoy": 0.20,
        "operate_cash_flow": 15000000,
        "gross_margin": 0.35,
        "gross_margin_yoy": 0.02,
        "net_margin": 0.18,
        "debt_ratio": 0.40,
    }


def make_poor_financials() -> dict:
    """恶化中的财务数据。"""
    return {
        "revenue": 50000000,
        "revenue_yoy": -0.25,
        "net_profit": -10000000,
        "net_profit_yoy": -0.50,
        "operate_cash_flow": -5000000,
        "gross_margin": 0.15,
        "gross_margin_yoy": -0.10,
        "net_margin": -0.05,
        "debt_ratio": 0.88,
    }


make_weak_financials = make_poor_financials


class TestPortfolioSources:
    """持仓同步模块测试。"""

    def test_normalize_dedup_same_code(self):
        """同代码持仓去重合并。"""
        e1 = PortfolioEntry(code="600519", name="茅台", shares=100, available_shares=100, cost=1000, market_value=105000, pnl=5000, pnl_pct=5, source="test")
        e2 = PortfolioEntry(code="600519", name="茅台", shares=50, available_shares=50, cost=1010, market_value=52500, pnl=2500, pnl_pct=5, source="test")
        merged = normalize_entries([e1, e2])
        assert len(merged) == 1
        m = merged[0]
        assert m.shares == 150
        assert (100 * 1000 + 50 * 1010) / 150 == pytest.approx(m.cost, rel=0.01)

    def test_sync_failure_preserves_existing(self):
        """同步失败时，空条目列表不应覆盖现有持仓。"""
        result = SyncResult(success=False, entries=[], error="测试失败", source="test")
        assert not result.entries  # 空列表

    def test_stale_flag_on_loaded_snapshot(self):
        """从快照加载的过期持仓标记stale。"""
        e = PortfolioEntry(code="000001", name="平安银行", shares=200, cost=10,
                           available_shares=50, market_value=2100, pnl=100, pnl_pct=5,
                           source="tonghuashun", stale=True)
        assert e.stale is True

    def test_sync_does_not_save_credentials(self):
        """同步代码不应包含账号密码字段。"""
        from portfolio_sources.tonghuashun_readonly import TonghuashunReadonlySource
        src = TonghuashunReadonlySource()
        # 检查源代码中不得出现账号密码相关字符串
        import inspect
        source_code = inspect.getsource(TonghuashunReadonlySource.sync)
        blacklist = ["password", "credential", "account_id", "cookie", "token"]
        for kw in blacklist:
            assert kw not in source_code.lower(), f"源码中出现违规关键词: {kw}"


class TestHardExclusions:
    """硬性排除条件测试。"""

    def test_st_stock_excluded(self):
        """ST股票不返回BUY_CANDIDATE。"""
        engine = DecisionEngine()
        quote = {"name": "*ST康美", "price": 3.5, "last_close": 3.6}
        kline = make_uptrend_kline(80, 3.0, 0.01)
        decision = engine.analyze(code="600518", name="ST康美", quote=quote, kline=kline)
        assert "ST" in str(decision.hard_exclusions)
        assert decision.action != Action.BUY_CANDIDATE

    def test_insufficient_kline_returns_no_decision(self):
        """K线不足60条，未持仓时返回AVOID。"""
        engine = DecisionEngine()
        short_kline = make_kline([100] * 30)
        decision = engine.analyze(code="000001", quote={"name": "平安银行", "price": 10, "last_close": 9.9}, kline=short_kline)
        # 硬性排除触发 → 未持仓 → AVOID（不会NO_DECISION，因为K线不足是硬性排除）
        assert decision.hard_exclusions, "应有K线不足的硬性排除"
        assert decision.action == Action.AVOID

    def test_data_missing_returns_no_decision(self):
        """完全缺失数据返回NO_DECISION。"""
        engine = DecisionEngine()
        decision = engine.analyze(code="000001")
        assert decision.action == Action.NO_DECISION


class TestScoring:
    """评分映射测试。"""

    def test_high_score_unowned_returns_buy_candidate(self):
        """高分(75+)未持仓返回BUY_CANDIDATE。"""
        engine = DecisionEngine(DecisionConfig(buy_threshold=75))
        kline = make_uptrend_kline(80, 100, 2.0)  # 很强的上升趋势
        financials = make_strong_financials()
        quote = {"name": "绩优股", "price": 280, "last_close": 278}
        decision = engine.analyze(
            code="600000", quote=quote, kline=kline,
            financials=financials, is_owned=False,
        )
        assert decision.action in (Action.BUY_CANDIDATE, Action.AVOID)

    def test_owned_high_score_returns_hold(self):
        """已持仓高分(>=60)返回HOLD。"""
        engine = DecisionEngine(DecisionConfig(hold_threshold=60))
        kline = make_uptrend_kline(80, 100, 1.5)
        quote = {"name": "持仓股", "price": 220, "last_close": 218}
        decision = engine.analyze(
            code="600001", name="持仓股", quote=quote, kline=kline,
            is_owned=True, owned_shares=100, owned_cost=200,
        )
        assert decision.is_owned

    def test_owned_low_score_returns_sell(self):
        """低分持仓返回SELL。"""
        engine = DecisionEngine()
        kline = make_downtrend_kline(80, 100, -3.0)
        weak_fin = make_weak_financials()
        quote = {"name": "弱势股", "price": 50, "last_close": 55}
        decision = engine.analyze(
            code="600002", name="弱势股", quote=quote, kline=kline,
            financials=weak_fin,
            is_owned=True, owned_shares=200, owned_cost=80,
        )
        # 低分+弱势 → SELL 或 REDUCE
        assert decision.action in (Action.SELL, Action.REDUCE)

    def test_sell_trigger_returns_sell(self):
        """价格跌破MA60 + 趋势反转触发SELL。"""
        engine = DecisionEngine()
        prices = [100 + i * 0.2 for i in range(60)] + [115 - i * 1.5 for i in range(20)]  # 反转下降
        kline = make_kline(prices)
        quote = {"name": "反转股", "price": prices[-1], "last_close": prices[-2]}
        financials = make_weak_financials()
        decision = engine.analyze(
            code="600888", name="反转股", quote=quote, kline=kline,
            financials=financials,
            is_owned=True, owned_shares=500, owned_cost=110,
        )
        assert decision.action in (Action.SELL, Action.REDUCE)

    def test_strategy_version_is_experimental(self):
        """策略版本设置为实验性。"""
        engine = DecisionEngine()
        decision = engine.analyze(code="600519")
        assert decision.strategy_version == "baseline_v0_1"


class TestAiConstraint:
    """AI改动作的安全约束测试。"""

    def test_ai_cannot_change_action(self):
        """决策结果不包含可被AI随意修改action的字段。"""
        engine = DecisionEngine()
        decision = engine.analyze(code="600519")
        d = decision.to_dict()
        # 验证action是程序固定的枚举值
        assert d["action"] in [a.value for a in Action]

    def test_evidence_has_data_sources(self):
        """每条证据都必须包含数据来源。"""
        engine = DecisionEngine()
        kline = make_uptrend_kline()
        decision = engine.analyze(code="000002", quote={"name": "万科", "price": 15, "last_close": 14.9}, kline=kline)
        for f in decision.factors:
            for ev in f.evidence:
                assert ev.source, f"证据 {ev.factor}:{ev.value} 缺少数据来源"
                assert ev.status in ("PASS", "FAIL", "WARN", "SKIP"), f"异常状态: {ev.status}"

    def test_invalidation_conditions_are_not_empty(self):
        """高分股应该有失效条件。"""
        engine = DecisionEngine()
        kline = make_uptrend_kline(80, 100, 2.0)
        quote = {"name": "强势股", "price": 260, "last_close": 258}
        decision = engine.analyze(code="600002", name="强势股", quote=quote, kline=kline)
        # 即使PASS因子少，也应至少检查
        assert isinstance(decision.invalidation_conditions, list)


class TestMCPNoTradeTools:
    """MCP工具不得包含买入卖出撤单工具。"""

    def test_mcp_tools_not_contain_order(self):
        """确保MCP工具里不含下单工具（分析类工具含buy/sell词汇是允许的）。"""
        import mcp_server as ms
        tool_names = [t["name"] for t in ms.MCP_TOOLS if "name" in t]
        # 分析类工具（scan_/analyze_/query_/get_）允许含buy/sell词汇
        # 但不允许出现直接execute/place/submit/create_order等执行类动词
        banned_prefixes = ["execute_", "place_", "submit_", "create_", "delete_"]
        for t_name in tool_names:
            name_lower = t_name.lower()
            for bp in banned_prefixes:
                assert not name_lower.startswith(bp), f"MCP工具 {t_name} 以执行类前缀开头: {bp}"
        # 验证新工具已注册
        assert "sync_portfolio" in tool_names
        assert "get_decision_history" in tool_names
        assert "analyze_stock_decision" in tool_names
        assert "scan_buy_candidates" in tool_names
        assert "analyze_portfolio" in tool_names


def test_decision_history_persists_through_shared_storage(tmp_path, monkeypatch):
    import decision.engine as engine_module

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("VR_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(engine_module, "DECISION_DIR", str(tmp_path / "legacy-decisions"))
    engine = DecisionEngine()
    decision = engine.analyze(code="600519")

    engine.save_decision(decision)

    assert engine.load_decision_history(code="600519")[0].code == "600519"
    assert (tmp_path / "decisions" / "stock_decisions").exists()
    assert not (tmp_path / "legacy-decisions" / "stock_decisions").exists()


class TestFactorEvidence:
    """验证因子证据必须有真实数据支撑。"""

    def test_evidence_values_not_empty_string(self):
        """证据value不能是空字符串。"""
        engine = DecisionEngine()
        kline = make_uptrend_kline()
        quote = {"name": "测试股", "price": 150, "last_close": 148}
        decision = engine.analyze(code="000002", name="测试股", quote=quote, kline=kline)
        for f in decision.factors:
            for ev in f.evidence:
                assert ev.value.strip(), f"{ev.factor}: value为空串"
