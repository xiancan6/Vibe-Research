"""决策引擎数据模型。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Optional

BEIJING = timezone(timedelta(hours=8))


class Action(str, Enum):
    """决策动作类型。"""
    BUY_CANDIDATE = "BUY_CANDIDATE"   # 未持有，可考虑买入
    HOLD = "HOLD"                      # 继续持有
    REDUCE = "REDUCE"                  # 考虑减仓
    SELL = "SELL"                      # 考虑卖出
    AVOID = "AVOID"                    # 未持有，暂时回避
    NO_DECISION = "NO_DECISION"        # 数据不足，无法判断


@dataclass
class EvidenceItem:
    """一条因子证据。"""
    factor: str          # 因子名称（如 "趋势结构"）
    status: str          # PASS / FAIL / WARN / SKIP
    value: str           # 实际计算值
    source: str          # 数据来源


@dataclass
class FactorResult:
    """因子计算结果。"""
    factor_name: str
    score: float          # 该因子得分（0-满分）
    max_score: float      # 满分
    weight: float         # 权重
    status: str           # PASS / FAIL / WARN / SKIP
    evidence: list[EvidenceItem] = field(default_factory=list)
    detail: str = ""      # 详细说明
    missing_data: list[str] = field(default_factory=list)


@dataclass
class StockDecision:
    """单只股票的决策结果。"""
    code: str
    name: str = ""
    action: Action = Action.NO_DECISION
    strategy_version: str = "baseline_v0_1"
    score: float = 0.0
    max_score: float = 100.0
    data_timestamp: str = ""
    portfolio_synced_at: str = ""
    factors: list[FactorResult] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    invalidation_conditions: list[str] = field(default_factory=list)
    missing_data: list[str] = field(default_factory=list)
    hard_exclusions: list[str] = field(default_factory=list)
    is_owned: bool = False          # 是否在持仓中
    owned_shares: float = 0.0       # 持仓数量
    owned_cost: float = 0.0         # 持仓成本
    created_at: str = ""

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
        if not self.data_timestamp:
            self.data_timestamp = self.created_at

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @property
    def evidence(self) -> list[EvidenceItem]:
        """展平所有因子的证据。"""
        result = []
        for f in self.factors:
            result.extend(f.evidence)
        return result


@dataclass
class DecisionRun:
    """一次决策运行的完整记录。"""
    run_id: str
    strategy_version: str
    created_at: str
    stock_decisions: list[StockDecision] = field(default_factory=list)
    portfolio_snapshot: dict | None = None
    market_data_snapshot: dict | None = None


@dataclass
class StrategyVersion:
    """策略版本信息。"""
    version: str = "baseline_v0_1"
    description: str = (
        "实验性基线策略 v0.1。基于趋势结构(30分)、相对强度(20分)、"
        "成交量与资金面(15分)、财务质量(20分)、行业强度(10分)、"
        "事件风险(5分)六维评分。明确为实验策略，未经验证，不宣称盈利。"
    )
    experimental: bool = True
    created_at: str = ""


@dataclass
class DecisionConfig:
    """决策引擎配置。"""
    # 评分阈值
    buy_threshold: float = 75.0       # 买入候选最低分
    hold_threshold: float = 60.0      # 持有最低分
    reduce_threshold: float = 40.0    # 减仓最低分
    # 趋势
    ma_short: int = 20
    ma_long: int = 60
    ma_trend_days: int = 5            # MA20斜率计算天数
    far_from_ma_ratio: float = 0.15   # 远离MA20的判断阈值(15%)
    # 相对强度
    benchmark_code: str = "000300"     # 沪深300
    relative_strength_days: int = 20
    industry_rank_percentile: float = 0.3  # 行业强度最低百分位
    # 成交量
    volume_ma_days: int = 20
    volume_shrink_ratio: float = 0.5   # 成交量萎缩阈值
    # 财务
    revenue_growth_min: float = -0.2   # 营收增速最低容忍
    net_profit_growth_min: float = -0.3  # 扣非净利增速最低容忍
    debt_ratio_max: float = 0.85       # 资产负债率上限
    # 事件
    lockup_days_threshold: int = 30    # 未来多少天内的解禁视为风险
    # 扫描
    max_candidates: int = 20
    scan_market_codes: list[str] = field(default_factory=lambda: ["sh", "sz"])

    @classmethod
    def baseline_v0_1(cls) -> "DecisionConfig":
        return cls()
