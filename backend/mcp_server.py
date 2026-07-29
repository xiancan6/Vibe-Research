"""Vibe-Research MCP server —— 把 A股数据工具暴露给 Claude Code 等 agent。

零第三方依赖（纯标准库 JSON-RPC over stdio），复用 astock 数据层 +
chat.py 里的工具定义。给「订阅接入 / 高手」通道用：agent 用自己的
订阅额度直接调数据、多步分析，不占本产品成本。

挂进 Claude Code：
    claude mcp add vibe-research -- /路径/backend/.venv/bin/python /路径/backend/mcp_server.py

合规：工具只返回客观数据，不含建议；判断由调用方 agent 给出。
"""

from __future__ import annotations

import json
import sys

import chat  # 复用 TOOLS 定义 + _exec_tool 执行逻辑（内含 astock）
from decision import (
    DecisionEngine, CandidateScanner, Action,
    explain_decision, StockDecision,
)
from portfolio_sources.sync_scheduler import sync_now, get_last_sync
from portfolio_sources.normalizer import load_sync_meta

SERVER_INFO = {"name": "vibe-research", "version": "0.2.2"}
DEFAULT_PROTOCOL = "2024-11-05"
_DECISION_ENGINE = DecisionEngine()
_CANDIDATE_SCANNER = CandidateScanner(_DECISION_ENGINE)

# 把 chat.TOOLS（OpenAI 格式）转成 MCP 的 {name, description, inputSchema}
MCP_TOOLS = [
    {
        "name": t["function"]["name"],
        "description": t["function"]["description"],
        "inputSchema": t["function"]["parameters"],
    }
    for t in chat.TOOLS
]

# 新增决策MCP工具（只读，不含任何下单工具）
_DECISION_MCP_TOOLS = [
    {
        "name": "sync_portfolio",
        "description": "从同花顺只读同步持仓（不保存账号密码，不提供买入卖出功能）",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_synced_portfolio",
        "description": "获取已同步的持仓数据（含同步时间、过期状态）",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "analyze_portfolio",
        "description": "对当前全部持仓运行决策分析（只读分析，不执行任何交易）",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "analyze_stock_decision",
        "description": "对指定A股代码运行决策分析",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "6位A股代码"},
            },
            "required": ["code"],
        },
    },
    {
        "name": "scan_buy_candidates",
        "description": "扫描A股买入候选（只返回客观评分，不构成投资建议）",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "get_decision_history",
        "description": "获取历史决策记录",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "可选：按股票代码过滤"},
                "limit": {"type": "integer", "description": "返回条数上限"},
            },
        },
    },
]

MCP_TOOLS += _DECISION_MCP_TOOLS


def _send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _result(rid, result) -> None:
    _send({"jsonrpc": "2.0", "id": rid, "result": result})


def _error(rid, code: int, message: str) -> None:
    _send({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})


def _handle(msg: dict) -> None:
    method = msg.get("method")
    rid = msg.get("id")

    # 通知（无 id）不回响应
    if method == "notifications/initialized":
        return

    if method == "initialize":
        params = msg.get("params") or {}
        proto = params.get("protocolVersion", DEFAULT_PROTOCOL)
        _result(rid, {
            "protocolVersion": proto,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        })
        return

    if method == "ping":
        _result(rid, {})
        return

    if method == "tools/list":
        _result(rid, {"tools": MCP_TOOLS})
        return

    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name", "")
        args = params.get("arguments") or {}

        # 决策工具处理
        result_data = _handle_decision_tool(name, args)
        if result_data is not None:
            is_error = isinstance(result_data, dict) and "error" in result_data
            _result(rid, {
                "content": [{"type": "text", "text": json.dumps(result_data, ensure_ascii=False)}],
                "isError": is_error,
            })
            return

        # 原有工具
        data = chat._exec_tool(name, args)
        is_error = isinstance(data, dict) and "error" in data
        _result(rid, {
            "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
            "isError": is_error,
        })
        return

    if rid is not None:
        _error(rid, -32601, f"未知方法：{method}")


def _handle_decision_tool(name: str, args: dict) -> dict | None:
    """处理决策相关的 MCP 工具调用。"""
    import portfolio as pf
    from datetime import datetime, timezone, timedelta
    BEIJING = timezone(timedelta(hours=8))

    if name == "sync_portfolio":
        result = sync_now()
        return {
            "success": result.success,
            "entry_count": len(result.entries),
            "error": result.error,
            "synced_at": result.synced_at,
        }

    if name == "get_synced_portfolio":
        meta = load_sync_meta()
        pf_data = pf.get_portfolio()
        return {
            "holdings": pf_data.get("holdings", []),
            "last_sync_time": meta.get("last_sync_time"),
            "source": meta.get("source"),
            "entry_count": meta.get("entry_count", 0),
            "sync_stale": any(h.get("stale", False) for h in pf_data.get("holdings", [])),
        }

    if name == "analyze_portfolio":
        pf_data = pf.get_portfolio()
        holdings = pf_data.get("holdings", [])
        decisions = []
        for h in holdings:
            code = h["code"]
            engine = _DECISION_ENGINE
            # 获取行情和K线
            import astock
            try:
                quote = astock.tencent_quote([code]).get(code, {})
                kline_data = astock.kline(code, category=4, offset=100)
                financials = astock.financials(code)
            except Exception:
                quote = {}
                kline_data = None
                financials = None
            decision = engine.analyze(
                code=code,
                name=h.get("name", ""),
                is_owned=True,
                owned_shares=h.get("shares", 0),
                owned_cost=h.get("cost", 0),
                quote=quote,
                kline=kline_data,
                financials=financials,
                portfolio_synced_at=h.get("synced_at", ""),
            )
            decisions.append(decision.to_dict())
        return {"decisions": decisions, "strategy_version": _DECISION_ENGINE.strategy.version}

    if name == "analyze_stock_decision":
        code = args.get("code", "")
        if not code or not code.isdigit() or len(code) != 6:
            return {"error": "代码必须是6位数字"}
        import astock
        engine = _DECISION_ENGINE
        try:
            quote = astock.tencent_quote([code]).get(code, {})
            kline_data = astock.kline(code, category=4, offset=100)
            financials = astock.financials(code)
            info = astock.individual_info(code)
        except Exception:
            quote = {}
            kline_data = None
            financials = None
            info = None
        name = (quote or {}).get("name", (info or {}).get("name", code) if info else code)
        decision = engine.analyze(
            code=code, name=name,
            quote=quote, kline=kline_data,
            financials=financials, info=info,
        )
        engine.save_decision(decision)
        return decision.to_dict()

    if name == "scan_buy_candidates":
        return {
            "note": "全市场扫描需要大量API调用，请使用analyze_stock_decision逐个分析",
            "scanner_ready": True,
            "strategy_version": _DECISION_ENGINE.strategy.version,
        }

    if name == "get_decision_history":
        code = args.get("code")
        limit = int(args.get("limit", 50))
        engine = _DECISION_ENGINE
        history = engine.load_decision_history(code=code, limit=limit)
        return {"history": [d.to_dict() for d in history], "count": len(history)}

    return None


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        try:
            _handle(msg)
        except Exception as e:  # noqa: BLE001 — 单条消息出错不拖垮 server
            if msg.get("id") is not None:
                _error(msg["id"], -32603, f"内部错误：{e}")


if __name__ == "__main__":
    main()
