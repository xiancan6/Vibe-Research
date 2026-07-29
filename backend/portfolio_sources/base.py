"""只读持仓源的抽象基类和数据结构。"""

from __future__ import annotations

import abc
import json
import os
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from typing import Optional

BEIJING = timezone(timedelta(hours=8))
SNAPSHOT_DIR = os.environ.get(
    "VR_SNAPSHOT_DIR",
    os.path.join(os.path.expanduser("~"), ".vibe-research", "portfolio_snapshots"),
)


@dataclass
class PortfolioEntry:
    """标准化后的单笔持仓。"""

    code: str                    # 6位A股代码
    name: str                    # 股票名称
    shares: float                # 持仓数量（股）
    available_shares: float      # 可用数量
    cost: float                  # 持仓成本（均价）
    market_value: float          # 当前市值
    pnl: float                   # 浮动盈亏
    pnl_pct: float               # 浮动盈亏百分比
    source: str = "unknown"      # 数据来源（如 tonghuashun）
    synced_at: str = ""          # 同步时间
    stale: bool = False          # 是否过期

    def __post_init__(self):
        if not self.synced_at:
            self.synced_at = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
        self.code = self.code.strip()
        self.name = self.name.strip()


@dataclass
class SyncResult:
    """一次同步的结果。"""
    success: bool
    entries: list[PortfolioEntry] = field(default_factory=list)
    raw_data: dict | None = None
    normalized_data: dict | None = None
    error: str | None = None
    synced_at: str = ""
    source: str = ""

    def __post_init__(self):
        if not self.synced_at:
            self.synced_at = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")


class PortfolioSource(abc.ABC):
    """只读持仓源的抽象基类。

    子类必须实现 sync()，且不得包含 buy、sell、cancel 等写入方法。
    """

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """数据来源名称。"""
        ...

    @abc.abstractmethod
    def sync(self) -> SyncResult:
        """执行一次只读同步。

        返回 SyncResult，success=False 时 entries 应为空列表，
        由外层保证不覆盖现有持仓。
        """
        ...

    def save_snapshot(self, result: SyncResult) -> str:
        """保存同步快照到磁盘。"""
        os.makedirs(SNAPSHOT_DIR, exist_ok=True)
        ts = datetime.now(BEIJING).strftime("%Y%m%d_%H%M%S")
        path = os.path.join(SNAPSHOT_DIR, f"snapshot_{self.name}_{ts}.json")
        data = {
            "source": self.name,
            "synced_at": result.synced_at,
            "success": result.success,
            "error": result.error,
            "raw": result.raw_data,
            "normalized": result.normalized_data,
            "entries": [asdict(e) for e in result.entries],
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return path

    def load_latest_snapshot(self) -> SyncResult | None:
        """加载最后一次成功快照（当前源）。"""
        if not os.path.isdir(SNAPSHOT_DIR):
            return None
        snapshots = sorted(
            [f for f in os.listdir(SNAPSHOT_DIR) if f.startswith(f"snapshot_{self.name}_")],
            reverse=True,
        )
        if not snapshots:
            return None
        path = os.path.join(SNAPSHOT_DIR, snapshots[0])
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            entries = [PortfolioEntry(**e) for e in data.get("entries", [])]
            return SyncResult(
                success=data["success"],
                entries=entries,
                error=data.get("error"),
                synced_at=data["synced_at"],
                source=data["source"],
            )
        except (json.JSONDecodeError, KeyError, TypeError):
            return None
