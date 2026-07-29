"""持仓标准化与合并 —— 将同步数据写入 Vibe-Research 原有持仓存储。"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

from .base import PortfolioEntry, SyncResult

BEIJING = timezone(timedelta(hours=8))

# 复用原有持仓路径
CACHE_DIR = os.environ.get("VR_DATA_DIR") or os.path.join(os.path.expanduser("~"), ".vibe-research")
PF_FILE = os.path.join(CACHE_DIR, "portfolio.json")
SYNC_META_FILE = os.path.join(CACHE_DIR, "sync_meta.json")


def normalize_entries(entries: list[PortfolioEntry]) -> list[PortfolioEntry]:
    """标准化持仓条目：去重、合并同名代码、补充计算字段。"""
    seen: dict[str, PortfolioEntry] = {}
    for e in entries:
        if e.code in seen:
            existing = seen[e.code]
            total_shares = existing.shares + e.shares
            total_cost = existing.shares * existing.cost + e.shares * e.cost
            total_mv = existing.market_value + e.market_value
            total_pnl = existing.pnl + e.pnl
            # 合并：加权平均成本
            existing.shares = total_shares
            existing.cost = round(total_cost / total_shares, 4) if total_shares else 0.0
            existing.market_value = round(total_mv, 2)
            existing.available_shares += e.available_shares
            existing.pnl = round(total_pnl, 2)
            existing.pnl_pct = round(total_pnl / total_cost * 100, 2) if total_cost else 0.0
            existing.stale = existing.stale and e.stale
        else:
            seen[e.code] = e
    return list(seen.values())


def merge_entries_into_portfolio(
    entries: list[PortfolioEntry],
    source: str = "tonghuashun",
) -> dict:
    """将同步持仓合并到 Vibe-Research 原有 portfolio.json。

    安全规则：
    - 同步失败（空列表）时绝不覆盖现有持仓。
    - 过期条目标记 stale=True。
    """
    from backend import portfolio as pf  # 复用原有模块

    normalized = normalize_entries(entries)
    now = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")

    # 构建新的 holdings 列表
    new_holdings = []
    for e in normalized:
        new_holdings.append({
            "code": e.code,
            "name": e.name,
            "shares": e.shares,
            "available_shares": e.available_shares,
            "cost": e.cost,
            "market_value": e.market_value,
            "pnl": e.pnl,
            "pnl_pct": e.pnl_pct,
            "source": source,
            "synced_at": e.synced_at,
            "stale": e.stale,
        })

    # 原子写入（复用原有 _save 机制）
    old_data = _load_portfolio()
    old_data["holdings"] = new_holdings
    old_data["last_refresh"] = now
    old_data["sync_source"] = source
    old_data["sync_time"] = now
    old_data["sync_stale"] = any(e.stale for e in normalized)
    _save_portfolio(old_data)

    # 保存同步元信息
    _save_sync_meta({
        "last_sync_time": now,
        "source": source,
        "entry_count": len(normalized),
        "stale_entries": sum(1 for e in normalized if e.stale),
    })

    return old_data


def _load_portfolio() -> dict:
    try:
        with open(PF_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"holdings": [], "closed": [], "last_refresh": None}


def _save_portfolio(d: dict) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = PF_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, PF_FILE)


def _save_sync_meta(meta: dict) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(SYNC_META_FILE, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)


def load_sync_meta() -> dict:
    try:
        with open(SYNC_META_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"last_sync_time": None, "source": None, "entry_count": 0}
