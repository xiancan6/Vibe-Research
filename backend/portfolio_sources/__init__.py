"""只读持仓同步模块 —— 自动读取已登录证券账户的持仓，绝不提供写入操作。"""

from .base import PortfolioSource, PortfolioEntry, SyncResult
from .normalizer import normalize_entries, merge_entries_into_portfolio

__all__ = [
    "PortfolioSource", "PortfolioEntry", "SyncResult",
    "normalize_entries", "merge_entries_into_portfolio",
]
