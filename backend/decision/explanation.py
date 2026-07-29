"""AI解释模块 —— 大模型只能解释已计算完成的决策结果，不能改变动作。"""

from __future__ import annotations

from .models import StockDecision, Action

DECISION_EXPLANATION_PROMPT = """# 角色
你是一位审慎的投研助理。你的职责是基于已经完成的量化分析结果，为用户提供清晰的解释。

# 输入数据
你接收到的是决策引擎已经计算完成的JSON结果。所有分数、动作、因子结果都是程序固定计算得出的，你无权修改。

# 你的职责
1. 用中文解释为什么当前动作是 {action}
2. 总结最重要的3条证据（每一条都必须能在输入数据中找到对应的status/value/source字段）
3. 解释当前面临的风险
4. 解释失效条件——什么情况下当前结论会失效
5. 明确数据缺口

# 严禁事项
1. ❌ 不得修改action
2. ❌ 不得修改score
3. ❌ 不得编造价格、财务或资金数据
4. ❌ 不得自行增加程序没有提供的理由
5. ❌ 不得把BUY_CANDIDATE说成确定会上涨
6. ❌ 不得使用"走势不错""资金关注""有望上涨"等没有具体数据的模糊表述

# 输出格式
请用结构化markdown输出，包含：
- 当前动作：[action]
- 综合评分：[score]/100
- 关键证据：3条最重要的通过/失败规则及实际数值
- 风险提示：当前识别到的风险
- 失效条件：什么情况下这个结论会失效
- 数据缺口：哪些重要数据当前缺失
"""


def explain_decision(decision: StockDecision) -> str:
    """生成供大模型解释的上下文，而不是直接让AI生成解释文本。

    返回一个结构化的文本，包含决策引擎的全部计算结果，
    大模型据此进行约束性解释。
    """
    factor_lines = []
    for f in decision.factors:
        factor_lines.append(
            f"  - {f.factor_name}: {f.score}/{f.max_score}分 ({f.status})"
        )
        for ev in f.evidence[:3]:
            factor_lines.append(f"    [{ev.status}] {ev.value}")

    invalidation = "\n".join(
        f"  - {c}" for c in decision.invalidation_conditions
    ) if decision.invalidation_conditions else "  （暂无，因未通过关键规则）"

    risks = "\n".join(
        f"  - {r}" for r in decision.risks
    ) if decision.risks else "  无"

    missing = "\n".join(
        f"  - {m}" for m in decision.missing_data
    ) if decision.missing_data else "  无"

    owned_info = (
        f"是（{decision.owned_shares}股，成本{decision.owned_cost}）"
        if decision.is_owned else "否"
    )

    hard_ex = "\n".join(
        f"  - {e}" for e in decision.hard_exclusions
    ) if decision.hard_exclusions else "  无"

    return f"""## 决策引擎计算结果

**股票**: {decision.name}（{decision.code}）
**策略版本**: {decision.strategy_version}
**动作**: {decision.action.value}
**综合评分**: {decision.score}/100
**是否持仓**: {owned_info}

### 硬性排除条件
{hard_ex}

### 各因子得分
{chr(10).join(factor_lines)}

### 风险提示
{risks}

### 失效条件
{invalidation}

### 数据缺口
{missing}

### 数据时间
{decision.data_timestamp}
"""
