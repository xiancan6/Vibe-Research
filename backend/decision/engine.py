"""决策引擎 —— 整合因子计算和规则判断，生成最终决策。

程序固定代码先计算结果，大模型只能解释结果，不能改变动作。
"""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

from .models import (
    Action, FactorResult, EvidenceItem,
    StockDecision, DecisionRun, DecisionConfig, StrategyVersion,
)
from .factors import FactorCalculator
from .rules import RuleEngine

BEIJING = timezone(timedelta(hours=8))

# 决策记录目录
DECISION_DIR = os.environ.get(
    "VR_DECISION_DIR",
    os.path.join(os.path.expanduser("~"), ".vibe-research", "decisions"),
)


class DecisionEngine:
    """决策引擎。

    职责：
    1. 收集股票的多维数据。
    2. 调用 FactorCalculator 进行因子计算。
    3. 调用 RuleEngine 进行规则判断。
    4. 生成最终 StockDecision。
    5. 保存历史记录。
    """

    def __init__(self, config: DecisionConfig | None = None):
        self.cfg = config or DecisionConfig.baseline_v0_1()
        self.factor_calc = FactorCalculator(self.cfg)
        self.rule_engine = RuleEngine(self.cfg)
        self.strategy = StrategyVersion()

    def analyze(
        self,
        code: str,
        name: str = "",
        is_owned: bool = False,
        owned_shares: float = 0.0,
        owned_cost: float = 0.0,
        # 数据输入
        quote: dict | None = None,
        kline: list[dict] | None = None,
        benchmark_kline: list[dict] | None = None,
        industry_kline: list[dict] | None = None,
        industry_data: dict | None = None,
        industry_rank: dict | None = None,
        financials: dict | list | None = None,
        fund_flow: list[dict] | None = None,
        announcements: list[dict] | None = None,
        lockup: list[dict] | None = None,
        dragon_tiger: list[dict] | None = None,
        block_trade: list[dict] | None = None,
        info: dict | None = None,
        portfolio_synced_at: str = "",
    ) -> StockDecision:
        """对一只股票执行完整决策分析。

        程序固定执行所有计算，返回结构化 StockDecision。
        """
        now = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")

        decision = StockDecision(
            code=code,
            name=name,
            strategy_version=self.strategy.version,
            created_at=now,
            data_timestamp=now,
            portfolio_synced_at=portfolio_synced_at,
            is_owned=is_owned,
            owned_shares=owned_shares,
            owned_cost=owned_cost,
        )

        # 1. 检查硬性排除条件
        hard_exclusions = self.rule_engine.check_hard_exclusions(
            code=code, quote=quote, kline=kline,
            financials=financials, announcements=announcements, info=info,
        )
        decision.hard_exclusions = hard_exclusions

        # 2. 计算各因子分数
        factors = []

        # 趋势结构
        factors.append(self.factor_calc.trend_structure(kline, quote))

        # 相对强度
        factors.append(self.factor_calc.relative_strength(
            code, quote, benchmark_kline, industry_kline, industry_rank,
        ))

        # 量价与资金
        factors.append(self.factor_calc.volume_and_money_flow(kline, fund_flow))

        # 财务质量
        factors.append(self.factor_calc.financial_quality(financials))

        # 行业强度
        factors.append(self.factor_calc.industry_strength(industry_data, industry_rank))

        # 事件风险
        factors.append(self.factor_calc.event_risk(
            announcements, lockup, dragon_tiger, block_trade, quote,
        ))

        decision.factors = factors

        # 3. 计算总分（加权）
        total_score = 0.0
        total_weight = 0.0
        for f in factors:
            if f.max_score > 0:
                normalized = f.score / f.max_score * 100
                total_score += normalized * f.weight
                total_weight += f.weight
            else:
                decision.missing_data.append(f"{f.factor_name}无数据")

        if total_weight > 0:
            final_score = round(total_score / total_weight, 1)
        else:
            final_score = 0.0
        decision.score = final_score

        # 4. 收集缺失数据
        decision.missing_data = self.rule_engine.generate_missing_data_list(factors)

        # 5. 检查硬性卖出触发
        sell_triggers = []
        if is_owned:
            sell_triggers = self.rule_engine.check_hard_sell_triggers(
                code=code, kline=kline, quote=quote,
                financials=financials, original_factors=factors,
            )
        decision.risks = sell_triggers + [f"硬性排除：{e}" for e in hard_exclusions]

        # 6. 映射动作（程序固定）
        decision.action = self.rule_engine.map_action(
            score=final_score,
            max_score=100.0,
            is_owned=is_owned,
            hard_exclusions=hard_exclusions,
            sell_triggers=sell_triggers,
            missing_data=decision.missing_data,
            factors=factors,
        )

        # 7. 生成失效条件
        decision.invalidation_conditions = (
            self.rule_engine.generate_invalidation_conditions(decision)
        )

        return decision

    def save_decision(self, decision: StockDecision) -> str:
        """保存决策记录到磁盘。"""
        run_dir = os.path.join(DECISION_DIR, "stock_decisions")
        os.makedirs(run_dir, exist_ok=True)
        path = os.path.join(run_dir, f"{decision.code}_{decision.created_at.replace(':', '-')}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(decision.to_dict(), f, ensure_ascii=False, indent=2)
        return path

    def save_run(self, run: DecisionRun) -> str:
        """保存一次完整运行记录。"""
        os.makedirs(DECISION_DIR, exist_ok=True)
        path = os.path.join(DECISION_DIR, f"run_{run.run_id}.json")
        with open(path, "w", encoding="utf-8") as f:
            data = {
                "run_id": run.run_id,
                "strategy_version": run.strategy_version,
                "created_at": run.created_at,
                "decisions": [d.to_dict() for d in run.stock_decisions],
                "portfolio_snapshot": run.portfolio_snapshot,
            }
            json.dump(data, f, ensure_ascii=False, indent=2)
        return path

    def load_decision_history(
        self, code: str | None = None,
        limit: int = 50,
    ) -> list[StockDecision]:
        """加载历史决策记录。"""
        run_dir = os.path.join(DECISION_DIR, "stock_decisions")
        if not os.path.isdir(run_dir):
            return []

        files = sorted(
            Path(run_dir).glob("*.json"),
            key=os.path.getmtime, reverse=True,
        )[:limit]

        results = []
        for f in files:
            try:
                with open(f, encoding="utf-8") as fp:
                    data = json.load(fp)
                d = StockDecision(**data)
                if code is None or d.code == code:
                    results.append(d)
            except Exception:
                continue
        return results
