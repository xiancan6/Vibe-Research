"""因子计算器 —— 计算各维度的量化指标。

每个因子函数返回 (score, max_score, evidence_list, detail, missing_data)。
"""

from __future__ import annotations

import math
from datetime import datetime, timezone, timedelta
from typing import Optional

from .models import EvidenceItem, FactorResult

BEIJING = timezone(timedelta(hours=8))


class FactorCalculator:
    """计算六个维度的量化因子分数。"""

    def __init__(self, config):
        self.cfg = config

    def trend_structure(self, kline: list[dict] | None, quote: dict | None) -> FactorResult:
        """趋势结构因子（满分30分）。

        规则：
        - 收盘价高于MA20: +10
        - MA20高于MA60: +8
        - MA20斜率为正: +7
        - 未明显远离MA20: +5
        """
        evidence = []
        score = 0.0
        max_score = 30.0
        missing = []

        if not kline or len(kline) < self.cfg.ma_long:
            evidence.append(EvidenceItem(
                factor="趋势结构",
                status="SKIP",
                value=f"K线数据不足（需要>{self.cfg.ma_long}个交易日）",
                source="astock.kline",
            ))
            return FactorResult(
                factor_name="趋势结构", score=0.0, max_score=max_score,
                weight=0.3, status="SKIP", evidence=evidence,
                missing_data=[f"K线数据不足（需要>{self.cfg.ma_long}个交易日）"],
            )

        closes = [k.get("close", k.get("c", 0)) for k in kline]
        if not closes or all(c == 0 for c in closes):
            evidence.append(EvidenceItem(
                factor="趋势结构", status="SKIP",
                value="无有效收盘价数据", source="astock.kline",
            ))
            return FactorResult(
                factor_name="趋势结构", score=0.0, max_score=max_score,
                weight=0.3, status="SKIP", evidence=evidence,
                missing_data=["无有效收盘价数据"],
            )

        current_price = closes[-1] if closes else 0
        ma20 = sum(closes[-self.cfg.ma_short:]) / min(self.cfg.ma_short, len(closes))
        ma60 = sum(closes[-self.cfg.ma_long:]) / min(self.cfg.ma_long, len(closes)) if len(closes) >= self.cfg.ma_long else 0

        # 1. 收盘价高于MA20
        if current_price > ma20:
            score += 10
            evidence.append(EvidenceItem(
                factor="趋势结构", status="PASS",
                value=f"收盘价{current_price:.2f} > MA20({ma20:.2f})",
                source="astock.kline",
            ))
        else:
            evidence.append(EvidenceItem(
                factor="趋势结构", status="FAIL",
                value=f"收盘价{current_price:.2f} <= MA20({ma20:.2f})",
                source="astock.kline",
            ))

        # 2. MA20高于MA60（多头排列）
        if ma60 > 0 and ma20 > ma60:
            score += 8
            evidence.append(EvidenceItem(
                factor="趋势结构", status="PASS",
                value=f"MA20({ma20:.2f}) > MA60({ma60:.2f})",
                source="astock.kline",
            ))
        elif ma60 > 0:
            evidence.append(EvidenceItem(
                factor="趋势结构", status="FAIL",
                value=f"MA20({ma20:.2f}) <= MA60({ma60:.2f})",
                source="astock.kline",
            ))
        else:
            evidence.append(EvidenceItem(
                factor="趋势结构", status="SKIP",
                value=f"MA60数据不足（仅{len(closes)}个交易日）",
                source="astock.kline",
            ))

        # 3. MA20斜率为正
        if len(closes) >= self.cfg.ma_short + self.cfg.ma_trend_days:
            ma20_prev = sum(closes[-(self.cfg.ma_short + self.cfg.ma_trend_days):-self.cfg.ma_trend_days]) / self.cfg.ma_short
            if ma20 > ma20_prev:
                score += 7
                evidence.append(EvidenceItem(
                    factor="趋势结构", status="PASS",
                    value=f"MA20斜率上升（{ma20_prev:.2f}→{ma20:.2f}）",
                    source="astock.kline",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="趋势结构", status="FAIL",
                    value=f"MA20斜率下降或持平（{ma20_prev:.2f}→{ma20:.2f}）",
                    source="astock.kline",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="趋势结构", status="SKIP",
                value=f"数据不足以计算MA20斜率",
                source="astock.kline",
            ))

        # 4. 未明显远离MA20
        if ma20 > 0:
            distance = abs(current_price - ma20) / ma20
            if distance < self.cfg.far_from_ma_ratio:
                score += 5
                evidence.append(EvidenceItem(
                    factor="趋势结构", status="PASS",
                    value=f"价格距MA20距离{distance*100:.1f}% < 阈值{self.cfg.far_from_ma_ratio*100:.0f}%",
                    source="astock.kline",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="趋势结构", status="WARN",
                    value=f"价格距MA20距离{distance*100:.1f}% >= 阈值{self.cfg.far_from_ma_ratio*100:.0f}%",
                    source="astock.kline",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="趋势结构", status="SKIP",
                value="MA20为零，无法计算偏离度",
                source="astock.kline",
            ))

        status = "PASS" if score >= max_score * 0.6 else ("FAIL" if score < max_score * 0.3 else "WARN")
        return FactorResult(
            factor_name="趋势结构", score=score, max_score=max_score,
            weight=0.3, status=status, evidence=evidence,
            detail=f"趋势结构得分 {score}/{max_score}",
        )

    def relative_strength(
        self, code: str, quote: dict | None,
        benchmark_kline: list[dict] | None,
        industry_kline: list[dict] | None,
        industry_rank: dict | None,
    ) -> FactorResult:
        """相对强度因子（满分20分）。"""
        evidence = []
        score = 0.0
        max_score = 20.0

        days = self.cfg.relative_strength_days
        stock_returns = self._calc_returns(quote, days)
        bench_returns = self._calc_kline_returns(benchmark_kline, days)

        if stock_returns is None:
            evidence.append(EvidenceItem(
                factor="相对强度", status="SKIP",
                value=f"个股{days}日收益率无法计算",
                source="astock.tencent_quote/astock.kline",
            ))
            return FactorResult(
                factor_name="相对强度", score=0.0, max_score=max_score,
                weight=0.2, status="SKIP", evidence=evidence,
                missing_data=[f"个股{days}日收益率无法计算"],
            )

        # 1. 个股近N日收益 > 沪深300
        if bench_returns is not None and stock_returns > bench_returns:
            score += 8
            evidence.append(EvidenceItem(
                factor="相对强度", status="PASS",
                value=f"个股{days}日收益{stock_returns*100:.2f}% > 沪深300{bench_returns*100:.2f}%",
                source="astock.kline",
            ))
        elif bench_returns is not None:
            evidence.append(EvidenceItem(
                factor="相对强度", status="FAIL",
                value=f"个股{days}日收益{stock_returns*100:.2f}% <= 沪深300{bench_returns*100:.2f}%",
                source="astock.kline",
            ))
        else:
            evidence.append(EvidenceItem(
                factor="相对强度", status="SKIP",
                value="沪深300数据不足",
                source="astock.kline",
            ))

        # 2. 个股近期表现不弱于所属行业
        industry_ret = self._calc_kline_returns(industry_kline, days)
        if industry_ret is not None and stock_returns >= industry_ret * 0.9:
            score += 6
            evidence.append(EvidenceItem(
                factor="相对强度", status="PASS",
                value=f"个股收益{stock_returns*100:.2f}% >= 行业收益{industry_ret*100:.2f}%",
                source="astock.kline",
            ))
        elif industry_ret is not None:
            evidence.append(EvidenceItem(
                factor="相对强度", status="FAIL",
                value=f"个股收益{stock_returns*100:.2f}% < 行业收益{industry_ret*100:.2f}%",
                source="astock.kline",
            ))
        else:
            evidence.append(EvidenceItem(
                factor="相对强度", status="SKIP",
                value="行业指数数据不足",
                source="astock.kline",
            ))

        # 3. 行业强度排位
        if industry_rank:
            rank_pct = industry_rank.get("percentile", 1.0)
            if rank_pct >= self.cfg.industry_rank_percentile:
                score += 6
                evidence.append(EvidenceItem(
                    factor="相对强度", status="PASS",
                    value=f"行业强度排位{rank_pct*100:.0f}% >= 阈值{self.cfg.industry_rank_percentile*100:.0f}%",
                    source="astock.industry_comparison",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="相对强度", status="FAIL",
                    value=f"行业强度排位{rank_pct*100:.0f}% < 阈值{self.cfg.industry_rank_percentile*100:.0f}%",
                    source="astock.industry_comparison",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="相对强度", status="SKIP",
                value="行业强度排名数据不可用",
                source="astock.industry_comparison",
            ))

        status = "PASS" if score >= max_score * 0.6 else ("FAIL" if score < max_score * 0.3 else "WARN")
        return FactorResult(
            factor_name="相对强度", score=score, max_score=max_score,
            weight=0.2, status=status, evidence=evidence,
            detail=f"相对强度得分 {score}/{max_score}",
        )

    def volume_and_money_flow(
        self, kline: list[dict] | None,
        fund_flow: list[dict] | None,
    ) -> FactorResult:
        """成交量与资金面因子（满分15分）。"""
        evidence = []
        score = 0.0
        max_score = 15.0
        missing = []

        if not kline or len(kline) < 2:
            evidence.append(EvidenceItem(
                factor="量价与资金", status="SKIP",
                value="K线数据不足", source="astock.kline",
            ))
            return FactorResult(
                factor_name="量价与资金", score=0.0, max_score=max_score,
                weight=0.15, status="SKIP", evidence=evidence,
                missing_data=["K线数据不足"],
            )

        volumes = [k.get("volume", k.get("v", 0)) for k in kline]
        closes = [k.get("close", k.get("c", 0)) for k in kline]

        # 1. 近期成交额未明显萎缩
        vol_ma = sum(volumes[-self.cfg.volume_ma_days:]) / min(self.cfg.volume_ma_days, len(volumes))
        vol_recent = sum(volumes[-5:]) / min(5, len(volumes))
        if vol_ma > 0 and vol_recent >= vol_ma * self.cfg.volume_shrink_ratio:
            score += 5
            evidence.append(EvidenceItem(
                factor="量价与资金", status="PASS",
                value=f"近5日均量{vol_recent:.0f} >= 近{self.cfg.volume_ma_days}日均量{vol_ma:.0f}×{self.cfg.volume_shrink_ratio}",
                source="astock.kline",
            ))
        elif vol_ma > 0:
            evidence.append(EvidenceItem(
                factor="量价与资金", status="FAIL",
                value=f"近5日均量{vol_recent:.0f} < 近{self.cfg.volume_ma_days}日均量{vol_ma:.0f}×{self.cfg.volume_shrink_ratio}（缩量）",
                source="astock.kline",
            ))
        else:
            evidence.append(EvidenceItem(
                factor="量价与资金", status="SKIP",
                value="成交量数据不足", source="astock.kline",
            ))

        # 2. 上涨有成交量确认
        up_days = 0
        up_vol_days = 0
        for i in range(-min(10, len(closes)), 0):
            if i < -1 and closes[i] > closes[i-1]:
                up_days += 1
                if volumes[i] > volumes[i-1]:
                    up_vol_days += 1
        if up_days > 0 and up_vol_days / up_days >= 0.5:
            score += 5
            evidence.append(EvidenceItem(
                factor="量价与资金", status="PASS",
                value=f"上涨日{up_days}天中{up_vol_days}天有成交量确认（{up_vol_days/up_days*100:.0f}%）",
                source="astock.kline",
            ))
        elif up_days > 0:
            evidence.append(EvidenceItem(
                factor="量价与资金", status="WARN",
                value=f"上涨日{up_days}天中仅{up_vol_days}天有成交量确认（{up_vol_days/up_days*100:.0f}%）",
                source="astock.kline",
            ))
        else:
            evidence.append(EvidenceItem(
                factor="量价与资金", status="SKIP",
                value="近10日无上涨日", source="astock.kline",
            ))

        # 3. 资金面
        if fund_flow and len(fund_flow) >= 5:
            recent_flows = fund_flow[-5:]
            net_inflows = [
                f.get("net_inflow", f.get("main_net_inflow", 0))
                for f in recent_flows
            ]
            if net_inflows and sum(net_inflows) >= 0:
                score += 5
                evidence.append(EvidenceItem(
                    factor="量价与资金", status="PASS",
                    value=f"近5日主力资金净流入{sum(net_inflows):.0f}",
                    source="astock.stock_fund_flow_120d",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="量价与资金", status="WARN",
                    value=f"近5日主力资金净流出{sum(net_inflows):.0f}",
                    source="astock.stock_fund_flow_120d",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="量价与资金", status="SKIP",
                value="资金流数据不可用",
                source="astock.stock_fund_flow_120d",
            ))

        status = "PASS" if score >= max_score * 0.6 else ("FAIL" if score < max_score * 0.3 else "WARN")
        return FactorResult(
            factor_name="量价与资金", score=score, max_score=max_score,
            weight=0.15, status=status, evidence=evidence,
            detail=f"量价与资金得分 {score}/{max_score}",
        )

    def _safe_float(self, val, default: float = 0.0) -> float:
        """安全转换为浮点数。"""
        if val is None:
            return default
        try:
            return float(val)
        except (ValueError, TypeError):
            return default

    def financial_quality(self, financials: list[dict] | dict | None) -> FactorResult:
        """财务质量因子（满分20分）。"""
        evidence = []
        score = 0.0
        max_score = 20.0
        missing = []

        if not financials:
            evidence.append(EvidenceItem(
                factor="财务质量", status="SKIP",
                value="财务数据不可用", source="astock.financials",
            ))
            return FactorResult(
                factor_name="财务质量", score=0.0, max_score=max_score,
                weight=0.2, status="SKIP", evidence=evidence,
                missing_data=["财务数据不可用"],
            )

        # 支持 list[dict] 和 dict 两种格式
        if isinstance(financials, list) and financials:
            fin = financials[-1]  # 最新一期
        elif isinstance(financials, dict):
            fin = financials
        else:
            evidence.append(EvidenceItem(
                factor="财务质量", status="SKIP",
                value="财务数据格式异常", source="astock.financials",
            ))
            return FactorResult(
                factor_name="财务质量", score=0.0, max_score=max_score,
                weight=0.2, status="SKIP", evidence=evidence,
            )

        # 1. 营收趋势
        revenue = self._safe_float(fin.get("revenue", fin.get("营业收入", 0)))
        revenue_yoy = self._safe_float(fin.get("revenue_yoy", fin.get("营收同比", 0)))
        if revenue_yoy != 0:
            if revenue_yoy >= self.cfg.revenue_growth_min:
                score += 5
                evidence.append(EvidenceItem(
                    factor="财务质量", status="PASS",
                    value=f"营收同比{revenue_yoy*100:.1f}% >= {self.cfg.revenue_growth_min*100:.0f}%",
                    source="astock.financials",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="财务质量", status="FAIL",
                    value=f"营收同比{revenue_yoy*100:.1f}% < {self.cfg.revenue_growth_min*100:.0f}%（恶化）",
                    source="astock.financials",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="财务质量", status="SKIP",
                value="营收同比数据不可用", source="astock.financials",
            ))

        # 2. 扣非净利润趋势
        np = self._safe_float(fin.get("net_profit", fin.get("净利润", fin.get("deducted_profit", fin.get("扣非净利润", 0)))))
        np_yoy = self._safe_float(fin.get("net_profit_yoy", fin.get("净利同比", fin.get("deducted_profit_yoy", 0))))
        if np_yoy != 0:
            if np_yoy >= self.cfg.net_profit_growth_min:
                score += 6
                evidence.append(EvidenceItem(
                    factor="财务质量", status="PASS",
                    value=f"扣非净利润同比{np_yoy*100:.1f}% >= {self.cfg.net_profit_growth_min*100:.0f}%",
                    source="astock.financials",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="财务质量", status="FAIL",
                    value=f"扣非净利润同比{np_yoy*100:.1f}% < {self.cfg.net_profit_growth_min*100:.0f}%（恶化）",
                    source="astock.financials",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="财务质量", status="SKIP",
                value="扣非净利润同比数据不可用", source="astock.financials",
            ))

        # 3. 经营现金流
        ocf = self._safe_float(fin.get("operate_cash_flow", fin.get("经营现金流", fin.get("cash_flow", 0))))
        if ocf != 0:
            if ocf > 0:
                score += 3
                evidence.append(EvidenceItem(
                    factor="财务质量", status="PASS",
                    value=f"经营现金流为正（{ocf:.0f}）",
                    source="astock.financials",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="财务质量", status="FAIL",
                    value=f"经营现金流为负（{ocf:.0f}）",
                    source="astock.financials",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="财务质量", status="SKIP",
                value="经营现金流数据不可用", source="astock.financials",
            ))

        # 4. 毛利率与净利率趋势
        gross_margin = self._safe_float(fin.get("gross_margin", fin.get("毛利率", 0)))
        net_margin = self._safe_float(fin.get("net_margin", fin.get("净利率", 0)))
        if gross_margin > 0:
            gm_yoy = self._safe_float(fin.get("gross_margin_yoy", fin.get("毛利率同比", 0)))
            if gm_yoy >= -0.05:
                score += 3
                evidence.append(EvidenceItem(
                    factor="财务质量", status="PASS",
                    value=f"毛利率{gross_margin*100:.1f}%，同比{gm_yoy*100:.1f}%",
                    source="astock.financials",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="财务质量", status="WARN",
                    value=f"毛利率同比{gm_yoy*100:.1f}%（恶化）",
                    source="astock.financials",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="财务质量", status="SKIP",
                value="毛利率数据不可用", source="astock.financials",
            ))

        # 5. 资产负债率变化
        debt = self._safe_float(fin.get("debt_ratio", fin.get("资产负债率", 0)))
        if debt > 0:
            if debt <= self.cfg.debt_ratio_max:
                score += 3
                evidence.append(EvidenceItem(
                    factor="财务质量", status="PASS",
                    value=f"资产负债率{debt*100:.1f}% <= {self.cfg.debt_ratio_max*100:.0f}%",
                    source="astock.financials",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="财务质量", status="FAIL",
                    value=f"资产负债率{debt*100:.1f}% > {self.cfg.debt_ratio_max*100:.0f}%（高负债）",
                    source="astock.financials",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="财务质量", status="SKIP",
                value="资产负债率数据不可用", source="astock.financials",
            ))

        status = "PASS" if score >= max_score * 0.6 else ("FAIL" if score < max_score * 0.3 else "WARN")
        return FactorResult(
            factor_name="财务质量", score=score, max_score=max_score,
            weight=0.2, status=status, evidence=evidence,
            detail=f"财务质量得分 {score}/{max_score}",
        )

    def industry_strength(
        self, industry_data: dict | None,
        industry_rank: dict | None,
    ) -> FactorResult:
        """行业强度因子（满分10分）。"""
        evidence = []
        score = 0.0
        max_score = 10.0

        if not industry_data and not industry_rank:
            evidence.append(EvidenceItem(
                factor="行业强度", status="SKIP",
                value="行业数据不可用", source="astock.industry_comparison",
            ))
            return FactorResult(
                factor_name="行业强度", score=0.0, max_score=max_score,
                weight=0.1, status="SKIP", evidence=evidence,
                missing_data=["行业数据不可用"],
            )

        # 行业涨跌幅排名
        if industry_rank:
            rank = industry_rank.get("rank", 999)
            total = industry_rank.get("total", 100)
            rank_pct = rank / total if total > 0 else 1.0

            if rank_pct <= 0.3:  # 前30%
                score += 5
                evidence.append(EvidenceItem(
                    factor="行业强度", status="PASS",
                    value=f"行业涨跌幅排名第{rank}/{total}（前{rank_pct*100:.0f}%）",
                    source="astock.industry_comparison",
                ))
            elif rank_pct <= 0.5:
                score += 3
                evidence.append(EvidenceItem(
                    factor="行业强度", status="WARN",
                    value=f"行业涨跌幅排名第{rank}/{total}（中游{rank_pct*100:.0f}%）",
                    source="astock.industry_comparison",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="行业强度", status="FAIL",
                    value=f"行业涨跌幅排名第{rank}/{total}（后{rank_pct*100:.0f}%）",
                    source="astock.industry_comparison",
                ))

        # 行业资金流向
        if industry_data:
            flow = industry_data.get("fund_flow", industry_data.get("net_flow", 0))
            if flow > 0:
                score += 5
                evidence.append(EvidenceItem(
                    factor="行业强度", status="PASS",
                    value=f"行业资金净流入{flow:.0f}",
                    source="astock.industry_comparison",
                ))
            elif flow < 0:
                evidence.append(EvidenceItem(
                    factor="行业强度", status="WARN",
                    value=f"行业资金净流出{flow:.0f}",
                    source="astock.industry_comparison",
                ))
            else:
                evidence.append(EvidenceItem(
                    factor="行业强度", status="SKIP",
                    value="行业资金流数据为零或不可用",
                    source="astock.industry_comparison",
                ))
        else:
            evidence.append(EvidenceItem(
                factor="行业强度", status="SKIP",
                value="行业资金流数据不可用", source="astock.industry_comparison",
            ))

        status = "PASS" if score >= max_score * 0.6 else ("FAIL" if score < max_score * 0.3 else "WARN")
        return FactorResult(
            factor_name="行业强度", score=score, max_score=max_score,
            weight=0.1, status=status, evidence=evidence,
            detail=f"行业强度得分 {score}/{max_score}",
        )

    def event_risk(
        self, announcements: list[dict] | None,
        lockup: list[dict] | None,
        dragon_tiger: list[dict] | None,
        block_trade: list[dict] | None,
        quote: dict | None,
    ) -> FactorResult:
        """事件风险因子（满分5分，扣分制）。"""
        evidence = []
        score = 5.0  # 初始满分
        max_score = 5.0
        risks = []

        # 1. 重大公告
        if announcements and len(announcements) > 0:
            risk_keywords = ["诉讼", "处罚", "监管", "退市", "st", "ST", "亏损", "预警"]
            for ann in announcements[:10]:
                title = ann.get("title", ann.get("announcementTitle", ann.get("name", "")))
                if any(k in title for k in risk_keywords):
                    score -= 2
                    risks.append(f"存在风险类公告：{title[:50]}")
                    evidence.append(EvidenceItem(
                        factor="事件风险", status="FAIL",
                        value=f"发现风险公告：{title[:80]}",
                        source="astock.announcements",
                    ))
                    break

        # 2. 大额解禁
        if lockup and isinstance(lockup, list):
            upcoming = [l for l in lockup if l.get("status") != "expired"]
            if upcoming:
                score -= 1.5
                total_unlock = sum(float(l.get("ratio", l.get("amount", 0))) for l in upcoming)
                risks.append(f"未来有{len(upcoming)}次解禁（总{total_unlock:.1f}亿/股）")
                evidence.append(EvidenceItem(
                    factor="事件风险", status="FAIL",
                    value=f"发现{len(upcoming)}笔待解禁（合计{total_unlock:.1f}）",
                    source="astock.lockup_expiry",
                ))

        # 3. 业绩预告变化
        if announcements:
            perf_keywords = ["业绩预告", "业绩快报", "业绩修正", "预减", "预亏", "预降"]
            for ann in announcements[:5]:
                title = ann.get("title", ann.get("announcementTitle", ann.get("name", "")))
                if any(k in title for k in perf_keywords):
                    if any(k in title for k in ["预减", "预亏", "预降", "修正"]):
                        score -= 1
                        risks.append(f"业绩预警：{title[:50]}")
                        evidence.append(EvidenceItem(
                            factor="事件风险", status="FAIL",
                            value=f"业绩预警公告：{title[:80]}",
                            source="astock.announcements",
                        ))
                    break

        # 4. 龙虎榜异常
        if dragon_tiger and isinstance(dragon_tiger, list) and len(dragon_tiger) > 0:
            recent_dt = dragon_tiger[:3]
            for dt in recent_dt:
                net_buy = dt.get("net_buy", dt.get("net_amount", 0))
                if net_buy < 0:
                    score -= 0.5
                    risks.append(f"龙虎榜出现净卖出")
                    evidence.append(EvidenceItem(
                        factor="事件风险", status="WARN",
                        value=f"龙虎榜净卖出{net_buy}",
                        source="astock.dragon_tiger_board",
                    ))

        # 5. 大宗交易
        if block_trade and isinstance(block_trade, list) and len(block_trade) > 0:
            total_discount = sum(
                float(b.get("discount", b.get("amount", 0)))
                for b in block_trade[:5]
                if b.get("type") == "sell" or float(b.get("amount", 0)) < 0
            )
            if total_discount < 0:
                score -= 0.5
                risks.append("存在大宗减持")
                evidence.append(EvidenceItem(
                    factor="事件风险", status="WARN",
                    value=f"大宗交易折价/减持合计{total_discount}",
                    source="astock.block_trade",
                ))

        score = max(0, score)
        status = "PASS" if score >= max_score * 0.6 else ("FAIL" if score < max_score * 0.3 else "WARN")
        return FactorResult(
            factor_name="事件风险", score=score, max_score=max_score,
            weight=0.05, status=status, evidence=evidence,
            detail=f"事件风险得分 {score}/{max_score}，风险项：{'、'.join(risks) if risks else '无'}",
        )

    def _calc_returns(self, quote: dict | None, days: int) -> float | None:
        """从实时行情计算N日收益率。"""
        if not quote:
            return None
        price = quote.get("price", 0)
        last_close = quote.get("last_close", 0)
        if price and last_close:
            return (price - last_close) / last_close
        return None

    def _calc_kline_returns(self, kline: list[dict] | None, days: int) -> float | None:
        """从K线计算N日收益率。"""
        if not kline or len(kline) < 2:
            return None
        closes = [k.get("close", k.get("c", 0)) for k in kline]
        if len(closes) < 2 or closes[-1] == 0 or closes[0] == 0:
            return None
        lookback = min(days, len(closes) - 1)
        start = closes[-lookback - 1] if len(closes) > lookback else closes[0]
        end = closes[-1]
        if start > 0:
            return (end - start) / start
        return None
