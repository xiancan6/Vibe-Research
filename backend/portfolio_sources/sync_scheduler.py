"""持仓同步调度器 —— 启动时同步 + 定时同步。"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone, timedelta
from typing import Optional

from .base import SyncResult
from .tonghuashun_readonly import TonghuashunReadonlySource
from .normalizer import merge_entries_into_portfolio, load_sync_meta

logger = logging.getLogger("vibe-research.portfolio-sync")

# 交易时段参数（北京时间）
MARKET_OPEN = 9  # 9:00
MARKET_CLOSE = 15  # 15:00
MARKET_CLOSE_MINUTE = 5  # 15:05 收盘后同步

BEIJING = timezone(timedelta(hours=8))

# 全局状态
_last_sync_result: SyncResult | None = None
_last_sync_time: str | None = None
_sync_lock = threading.Lock()


def is_trading_time(dt: datetime | None = None) -> bool:
    """判断当前是否在 A 股交易时段（9:00-15:00）。"""
    if dt is None:
        dt = datetime.now(BEIJING)
    # 简单判断：工作日 9:00-15:00
    if dt.weekday() >= 5:  # 周末
        return False
    hour = dt.hour
    minute = dt.minute
    if hour < MARKET_OPEN or hour > MARKET_CLOSE:
        return False
    if hour == MARKET_CLOSE and minute > 0:
        # 15:00 收盘，但 15:05 有一次收盘后同步
        if minute >= MARKET_CLOSE_MINUTE:
            return False
    return True


def is_after_market_close(dt: datetime | None = None) -> bool:
    """判断是否过了收盘时间（15:05 之后）。"""
    if dt is None:
        dt = datetime.now(BEIJING)
    if dt.weekday() >= 5:
        return False
    return dt.hour > MARKET_CLOSE or (dt.hour == MARKET_CLOSE and dt.minute >= MARKET_CLOSE_MINUTE)


def sync_now() -> SyncResult:
    """立即执行一次持仓同步。"""
    global _last_sync_result, _last_sync_time

    with _sync_lock:
        source = TonghuashunReadonlySource()
        result = source.sync()
        _last_sync_result = result
        _last_sync_time = result.synced_at

        if result.success and result.entries:
            try:
                merge_entries_into_portfolio(result.entries, source=source.name)
                logger.info(
                    "持仓同步成功: %d 条, 来源=%s",
                    len(result.entries), source.name,
                )
            except Exception as e:
                logger.error("持仓写入失败: %s", e)
                result.success = False
                result.error = f"写入失败: {e}"
        elif not result.success:
            logger.warning("持仓同步失败: %s", result.error)
        else:
            logger.info("持仓同步完成，无持仓数据")

        return result


def get_last_sync() -> tuple[SyncResult | None, str | None]:
    """获取最后一次同步结果。"""
    global _last_sync_result, _last_sync_time
    if _last_sync_result is None:
        meta = load_sync_meta()
        _last_sync_time = meta.get("last_sync_time")
    return _last_sync_result, _last_sync_time


def _scheduler_loop() -> None:
    """定时同步循环。"""
    while True:
        try:
            now = datetime.now(BEIJING)
            # 启动后立即执行一次
            sync_now()

            # 交易时段每15分钟同步一次
            while True:
                time.sleep(60)  # 每分钟检查
                now = datetime.now(BEIJING)
                if is_trading_time(now):
                    # 每15分钟执行
                    if now.minute % 15 == 0:
                        sync_now()
                        time.sleep(30)  # 避免同一分钟重复触发
                elif is_after_market_close(now):
                    # 收盘后15:05同步一次
                    if now.hour == MARKET_CLOSE and now.minute == MARKET_CLOSE_MINUTE:
                        sync_now()
                    time.sleep(60)
                else:
                    # 非交易时段，每30分钟检查一次
                    time.sleep(1800)
        except Exception as e:
            logger.error("同步调度异常: %s", e)
            time.sleep(300)


def start_sync_scheduler() -> None:
    """启动持仓同步调度器（后台 daemon 线程）。

    启动后立即同步一次。
    """
    thread = threading.Thread(target=_scheduler_loop, daemon=True)
    thread.start()
    logger.info("持仓同步调度器已启动")
