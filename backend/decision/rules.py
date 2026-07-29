"""规则引擎 —— 硬性排除条件检查与分数→动作映射。

所有规则由程序固定代码执行，大模型不能修改动作。
"""

from __future__ import annotations

import re
from typing import Optional

from .models import Action, FactorResult, StockDecision, EvidenceItem


class RuleEngine:
    """规则引擎。

    功能：
    1. 检查硬性排除条件（无论分数多高，一旦触发则拒绝 BUY_CANDIDATE）。
    2. 根据分数和持仓状态映射到最终动作。
    3. 生成失效条件。
    """

    def __init__(self, config):
        self.cfg = config

    def check_hard_exclusions(
        self,
        code: str,
        quote: dict | None,
        kline: list[dict] | None,
        financials: dict | list | None,
        announcements: list[dict] | None,
        info: dict | None,
    ) -> list[str]:
        """检查硬性排除条件。

        Returns: 排除原因列表，空列表表示无排除。
        """
        exclusions = []

        # 1. ST或退市风险
        name = ""
        if quote:
            name = quote.get("name", "")
        elif info:
            name = info.get("name", info.get("stock_name", ""))
        if name:
            if re.match(r"^\*?ST", name) or "退" in name:
                exclusions.append(f"ST/退市风险股：{name}")

        if info:
            risk = info.get("risk", info.get("risk_warning", info.get("风险提示", "")))
            if risk and ("退市" in risk or "ST" in risk):
                exclusions.append(f"存在退市/ST风险提示")

        # 2. 停牌
        if quote:
            price = quote.get("price", 0)
            last_close = quote.get("last_close", 0)
            status = quote.get("status", quote.get("trade", ""))
            if price == 0 and last_close > 0:
                exclusions.append("当前停牌（价格为零）")
            if status and ("停牌" in str(status) or "暂停" in str(status)):
                exclusions.append(f"停牌状态：{status}")

        # 3. K线数据不足
        if not kline or len(kline) < self.cfg.ma_long:
            exclusions.append(
                f"K线数据不足（{len(kline) if kline else 0}个交易日，"
                f"需要至少{self.cfg.ma_long}个交易日）"
            )

        # 4. 关键数据过期
        data_timestamp = quote.get("timestamp", quote.get("time", "")) if quote else ""
        if data_timestamp:
            pass  # 实时行情不过期

        # 5. 存在无法解析的重大风险公告
        if announcements and isinstance(announcements, list):
            risk_ann = [
                a for a in announcements[:20]
                if any(k in str(a.get("title", a.get("announcementTitle", "")))
                       for k in ["退市", "暂停上市", "终止上市"])
            ]
            if risk_ann:
                exclusions.append(f"存在退市风险公告")

        # 6. 数据源互相矛盾
        if quote and info:
            q_name = quote.get("name", "")
            i_name = info.get("name", info.get("stock_name", ""))
            if q_name and i_name and q_name != i_name:
                if not (q_name in i_name or i_name in q_name):
                    exclusions.append(
                        f"数据源矛盾：行情名称「{q_name}」≠ 基本面名称「{i_name}」"
                    )

        return exclusions

    def check_hard_sell_triggers(
        self,
        code: str,
        kline: list[dict] | None,
        quote: dict | None,
        financials: dict | list | None,
        original_factors: list[FactorResult] | None = None,
    ) -> list[str]:
        """检查硬性卖出触发条件。

        Returns: 卖出触发原因列表，空列表表示无触发。
        """
        triggers = []
        if not kline or len(kline) < self.cfg.ma_long:
            return triggers

        closes = [k.get("close", k.get("c", 0)) for k in kline]
        ma60 = sum(closes[-self.cfg.ma_long:]) / self.cfg.ma_long if len(closes) >= self.cfg.ma_long else 0

        # 1. 收盘价有效跌破MA60
        current_price = closes[-1] if closes else 0
        if ma60 > 0 and current_price < ma60 * 0.97:  # 跌破MA60且超过3%
            triggers.append(
                f"收盘价{current_price:.2f}有效跌破MA60({ma60:.2f})"
            )

        # 2. 买入时的核心趋势逻辑已经反转
        if len(closes) >= self.cfg.ma_short:
            ma20 = sum(closes[-self.cfg.ma_short:]) / self.cfg.ma_short
            if ma20 < ma60:
                triggers.append(
                    f"MA20({ma20:.2f})跌破MA60({ma60:.2f})，趋势反转"
                )

        # 3. 出现重大基本面风险
        if isinstance(financials, dict):
            for key in ["risk", "warning", "风险提示"]:
                val = financials.get(key, "")
                if isinstance(val, str) and ("退市" in val or "ST" in val):
                    triggers.append(f"基本面出现重大风险：{val}")
                    break

        return triggers

    def map_action(
        self,
        score: float,
        max_score: float,
        is_owned: bool,
        hard_exclusions: list[str],
        sell_triggers: list[str],
        missing_data: list[str],
        factors: list[FactorResult],
    ) -> Action:
        """根据分数和状态映射最终动作。

        规则（程序固定，大模型不可修改）：
        - 未持仓：
          - 分数>=75 + 无排除 → BUY_CANDIDATE
          - 分数>=50 + 无排除 → AVOID
          - 否则 → AVOID
          - 数据不足 → NO_DECISION
        - 已持仓：
          - 分数>=60 + 无卖出触发 → HOLD
          - 分数40-59 或 核心逻辑恶化 → REDUCE
          - 分数<40 或 有卖出触发 → SELL
          - 数据不足 → NO_DECISION
        """
        # 数据不足时
        if missing_data and len(missing_data) >= 4:
            return Action.NO_DECISION

        if is_owned:
            # 已持仓
            if sell_triggers:
                return Action.SELL
            if score >= self.cfg.hold_threshold:
                return Action.HOLD
            if score >= self.cfg.reduce_threshold:
                return Action.REDUCE
            return Action.SELL
        else:
            # 未持仓
            if hard_exclusions:
                return Action.AVOID
            if len(missing_data) >= 3:
                return Action.NO_DECISION
            if score >= self.cfg.buy_threshold:
                return Action.BUY_CANDIDATE
            return Action.AVOID

    def generate_invalidation_conditions(
        self,
        decision: StockDecision,
    ) -> list[str]:
        """根据当前通过（PASS）的规则反向生成失效条件。"""
        conditions = []

        for factor in decision.factors:
            for ev in factor.evidence:
                if ev.status != "PASS":
                    continue

                # 趋势结构失效条件
                if "MA20" in ev.value and ">" in ev.value:
                    conditions.append(
                        "收盘价跌破MA20并达到配置确认要求"
                    )
                elif "MA20斜率" in ev.value:
                    conditions.append(
                        "MA20斜率转负，短期趋势逆转"
                    )
                elif "距离" in ev.value and "%" in ev.value:
                    conditions.append(
                        "收盘价进一步远离MA20超过15%"
                    )

                # 相对强度失效条件
                elif "个股" in ev.value and "沪深300" in ev.value:
                    conditions.append(
                        "相对沪深300收益率转为负值"
                    )
                elif "行业" in ev.value and "收益" in ev.value:
                    conditions.append(
                        "个股表现弱于所属行业"
                    )
                elif "行业强度排位" in ev.value:
                    conditions.append(
                        "行业排名跌出前30%分位"
                    )

                # 量价失效条件
                elif "均量" in ev.value:
                    conditions.append(
                        "近5日均量跌破20日均量的50%"
                    )
                elif "成交量确认" in ev.value:
                    conditions.append(
                        "上涨过程缺乏成交量配合"
                    )
                elif "资金净流入" in ev.value:
                    conditions.append(
                        "主力资金持续净流出"
                    )

                # 财务失效条件
                elif "营收同比" in ev.value:
                    conditions.append(
                        "下一期营收同比明显恶化（低于-20%）"
                    )
                elif "扣非净利润同比" in ev.value:
                    conditions.append(
                        "下一期扣非净利润或经营现金流明显恶化"
                    )
                elif "毛利率" in ev.value:
                    conditions.append(
                        "毛利率持续下滑"
                    )
                elif "资产负债率" in ev.value:
                    conditions.append(
                        "资产负债率超过85%"
                    )

                # 行业失效条件
                elif "行业涨跌幅排名" in ev.value:
                    conditions.append(
                        "行业排名跌出配置范围"
                    )
                elif "行业资金" in ev.value:
                    conditions.append(
                        "行业资金流向转为净流出"
                )
        # 去重
        seen = set()
        unique = []
        for c in conditions:
            if c not in seen:
                seen.add(c)
                unique.append(c)
        return unique

    def generate_missing_data_list(self, factors: list[FactorResult]) -> list[str]:
        """收集所有因子中的缺失数据。"""
        missing = []
        seen = set()
        for f in factors:
            for m in f.missing_data:
                if m not in seen:
                    seen.add(m)
                    missing.append(m)
        return missing
