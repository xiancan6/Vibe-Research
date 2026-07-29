"""同花顺只读持仓读取器。

只读：绝不提供买入、卖出、撤单功能。

策略：
1. 优先读取同花顺本地数据文件（SQLite/JSON/cookie 文件）。
2. 降级使用 pywinauto 读取同花顺窗口控件。
3. 降级使用剪贴板读取（同花顺支持 Ctrl+C 复制持仓）。

不同步账号密码、Cookie 或验证码。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from .base import PortfolioSource, PortfolioEntry, SyncResult, BEIJING

# 常见同花顺数据目录
_THS_PATHS = [
    # 标准安装
    Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "同花顺",
    Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")) / "同花顺",
    Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Hexin",
    Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")) / "Hexin",
    # 用户目录
    Path.home() / "AppData" / "Local" / "同花顺",
    Path.home() / "AppData" / "Local" / "Hexin",
    Path.home() / "AppData" / "Roaming" / "同花顺",
    Path.home() / "AppData" / "Roaming" / "Hexin",
    # 绿色版 / 自定义目录
    Path("C:\\同花顺"),
    Path("C:\\THS"),
    Path("C:\\New_tdx"),
    Path.home() / "同花顺",
    Path.home() / "THS",
]

# 同花顺持仓数据文件（常见名称）
_THS_PORTFOLIO_FILES = [
    "user_config.xml",        # 旧版持仓
    "portfolio.json",         # 新版持仓
    "holdings.json",          # 某些版本
    "stock.xml",
    "SelfStock.xml",          # 自选股
    "cfg.xml",
    "config.xml",
]

# pywinauto 检查
_PYwINAUTO_AVAILABLE: bool | None = None


def _check_pywinauto() -> bool:
    global _PYwINAUTO_AVAILABLE
    if _PYwINAUTO_AVAILABLE is not None:
        return _PYwINAUTO_AVAILABLE
    try:
        import pywinauto  # noqa: F401
        _PYwINAUTO_AVAILABLE = True
    except ImportError:
        _PYwINAUTO_AVAILABLE = False
    return _PYwINAUTO_AVAILABLE


def _detect_ths_install() -> Path | None:
    """找到同花顺安装目录。"""
    for p in _THS_PATHS:
        if p.exists():
            # 确认是可执行的同花顺目录
            exe = p / "hexin.exe"
            if not exe.exists():
                exe = p / "TONGHUASHUN.exe"
            if not exe.exists():
                exe = p / "xiadan.exe"
            if exe.exists():
                return p
    # 宽搜
    for p in _THS_PATHS:
        if p.exists() and p.is_dir():
            return p
    return None


class TonghuashunReadonlySource(PortfolioSource):
    """同花顺只读持仓源。

    只读保证：本类不包含任何 buy、sell、cancel、order、trade 方法。
    """

    @property
    def name(self) -> str:
        return "tonghuashun"

    def _find_ths_dir(self) -> Path | None:
        return _detect_ths_install()

    def _find_portfolio_files(self) -> list[Path]:
        """在 THS 目录下查找可能的持仓数据文件。"""
        ths_dir = self._find_ths_dir()
        if not ths_dir:
            return []

        found = []
        for pattern in _THS_PORTFOLIO_FILES:
            for f in ths_dir.rglob(pattern):
                if f.is_file() and os.access(f, os.R_OK):
                    found.append(f)
        return found

    def _parse_ths_user_config(self, path: Path) -> list[dict]:
        """解析同花顺 user_config.xml 中的持仓信息。"""
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            try:
                text = path.read_text(encoding="gbk", errors="ignore")
            except Exception:
                return []

        entries = []

        # 尝试解析 XML 结构中的 stock 节点
        stock_pattern = re.compile(
            r'<stock[^>]*code="(\d+)"[^>]*name="([^"]*)"[^>]*'
            r'amount="([\d.]+)"[^>]*'
            r'cost="([\d.]+)"[^>]*'
            r'market_value="([\d.]*)"[^>]*'
            r'profit="([\d.\-]*)"[^>]*/?>',
            re.IGNORECASE,
        )
        for m in stock_pattern.finditer(text):
            entries.append({
                "code": m.group(1),
                "name": m.group(2),
                "shares": float(m.group(3)),
                "cost": float(m.group(4)),
                "market_value": float(m.group(5) or 0),
                "pnl": float(m.group(6) or 0),
            })

        # 尝试JSON格式（最新版同花顺）
        if not entries:
            try:
                data = json.loads(text)
                stocks = data.get("stock", data.get("holdings", data.get("portfolio", [])))
                if isinstance(stocks, list):
                    for s in stocks:
                        if "code" in s and "amount" in s:
                            entries.append({
                                "code": s.get("code", ""),
                                "name": s.get("name", ""),
                                "shares": float(s.get("amount", s.get("shares", 0))),
                                "cost": float(s.get("cost", s.get("cost_price", 0))),
                                "market_value": float(s.get("market_value", s.get("mValue", 0))),
                                "pnl": float(s.get("profit", s.get("pnl", s.get("floatProfit", 0)))),
                            })
            except (json.JSONDecodeError, TypeError):
                pass

        return entries

    def _read_via_clipboard(self) -> list[dict]:
        """通过剪贴板读取（同花顺持仓页 Ctrl+C）。

        需要 pyperclip 或 win32clipboard。
        """
        # 尝试通过 PowerShell 读剪贴板
        try:
            script = '''
Add-Type -AssemblyName System.Windows.Forms
$tb = New-Object System.Windows.Forms.TextBox
$tb.Multiline = $true
[System.Windows.Forms.Clipboard]::GetText()
'''
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                capture_output=True, text=True, timeout=5,
            )
            text = result.stdout.strip()
            if not text:
                return []
            return self._parse_clipboard_table(text)
        except Exception:
            return []

    def _parse_clipboard_table(self, text: str) -> list[dict]:
        """解析剪贴板表格文本为持仓条目。"""
        entries = []
        for line in text.strip().split("\n"):
            line = line.strip()
            if not line or "\t" not in line:
                continue
            cols = line.split("\t")
            if len(cols) < 4:
                continue
            # 尝试识别：代码、名称、数量、成本...
            code = cols[0].strip()
            if not code.isdigit() or len(code) != 6:
                continue
            try:
                shares = float(cols[2].replace(",", ""))
                cost = float(cols[3].replace(",", ""))
            except (ValueError, IndexError):
                continue
            name = cols[1].strip() if len(cols) > 1 else ""
            market_value = 0.0
            pnl = 0.0
            if len(cols) > 4:
                try:
                    market_value = float(cols[4].replace(",", ""))
                except ValueError:
                    pass
            if len(cols) > 5:
                try:
                    pnl = float(cols[5].replace(",", ""))
                except ValueError:
                    pass
            entries.append({
                "code": code,
                "name": name,
                "shares": shares,
                "cost": cost,
                "market_value": market_value,
                "pnl": pnl,
            })
        return entries

    def _read_via_pywinauto(self) -> list[dict]:
        """通过 pywinauto 读取同花顺窗口控件。"""
        if not _check_pywinauto():
            return []
        try:
            from pywinauto import Desktop  # type: ignore
            from pywinauto.findwindows import ElementNotFoundError  # type: ignore

            desktop = Desktop(backend="uia")
            # 查找同花顺窗口
            ths_window = None
            for window in desktop.windows():
                title = window.window_text()
                if "同花顺" in title or "Hexin" in title or "交易" in title:
                    ths_window = window
                    break
            if ths_window is None:
                return []

            # 尝试查找持仓表格控件
            try:
                table = ths_window.child_window(auto_id="gridView", control_type="Table")
                table.wait("visible", timeout=3)
            except Exception:
                try:
                    table = ths_window.child_window(class_name="CVirtualGridCtrl")
                    table.wait("visible", timeout=3)
                except Exception:
                    return []

            rows = []
            for row in table.children():
                cells = row.children()
                if len(cells) < 4:
                    continue
                row_data = {}
                # 表头映射
                headers = ["code", "name", "shares", "cost", "price", "market_value", "pnl"]
                for i, cell in enumerate(cells):
                    if i < len(headers):
                        try:
                            row_data[headers[i]] = cell.window_text().strip()
                        except Exception:
                            row_data[headers[i]] = ""
                if row_data.get("code", "").isdigit() and len(row_data.get("code", "")) == 6:
                    rows.append(row_data)
            return rows
        except Exception:
            return []

    def sync(self) -> SyncResult:
        """执行一次只读同步。

        策略链：文件 → pywinauto → 剪贴板。
        """
        raw_entries = []

        # Strategy 1: 读取同花顺本地数据文件
        files = self._find_portfolio_files()
        for f in files:
            raw_entries = self._parse_ths_user_config(f)
            if raw_entries:
                break

        # Strategy 2: pywinauto 读取窗口
        if not raw_entries:
            raw_entries = self._read_via_pywinauto()

        # Strategy 3: 剪贴板读取
        if not raw_entries:
            raw_entries = self._read_via_clipboard()

        # 无数据 → 尝试加载上次快照
        if not raw_entries:
            last = self.load_latest_snapshot()
            if last and last.success and last.entries:
                for e in last.entries:
                    e.stale = True
                return SyncResult(
                    success=True,
                    entries=last.entries,
                    error="同花顺未运行或无法读取数据，使用上次快照（已标记过期）",
                    source=self.name,
                )
            return SyncResult(
                success=False,
                entries=[],
                error="同花顺未安装或未运行，且无历史快照可用。请安装同花顺并登录交易账户。",
                source=self.name,
            )

        # 标准化
        normalized = self._normalize_raw(raw_entries)
        entries = []
        for n in normalized:
            entries.append(PortfolioEntry(
                code=n["code"],
                name=n["name"],
                shares=float(n.get("shares", 0)),
                available_shares=float(n.get("available_shares", n.get("shares", 0))),
                cost=round(float(n.get("cost", 0)), 4),
                market_value=round(float(n.get("market_value", 0)), 2),
                pnl=round(float(n.get("pnl", 0)), 2),
                pnl_pct=round(float(n.get("pnl_pct", 0)), 2),
                source=self.name,
                stale=False,
            ))

        result = SyncResult(
            success=True,
            entries=entries,
            raw_data={"files_found": [str(f) for f in files]} if files else None,
            normalized_data={"entry_count": len(entries)},
            source=self.name,
        )
        self.save_snapshot(result)
        return result

    def _normalize_raw(self, raw: list[dict]) -> list[dict]:
        """标准化原始数据字段名。"""
        normalized = []
        for r in raw:
            n = {}
            # 尝试各种字段名
            n["code"] = r.get("code", r.get("stock_code", r.get("证券代码", "")))
            n["name"] = r.get("name", r.get("stock_name", r.get("证券名称", "")))
            n["shares"] = float(
                r.get("shares", r.get("amount", r.get("数量",
                r.get("持仓数量", r.get("持有数量", r.get("currentAmount", 0))))))
            )
            n["available_shares"] = float(
                r.get("available_shares", r.get("可用数量", r.get("enableAmount",
                r.get("可卖数量", n["shares"]))))
            )
            n["cost"] = float(
                r.get("cost", r.get("cost_price", r.get("成本价",
                r.get("均价", r.get("openCost", 0)))))
            )
            n["market_value"] = float(
                r.get("market_value", r.get("mValue", r.get("市值",
                r.get("持仓市值", r.get("currentMarketValue", 0)))))
            )
            n["pnl"] = float(
                r.get("pnl", r.get("profit", r.get("浮动盈亏",
                r.get("floatProfit", r.get("盈亏", 0)))))
            )
            # 计算盈亏百分比
            cost_total = n["cost"] * n["shares"]
            if cost_total > 0:
                n["pnl_pct"] = round(n["pnl"] / cost_total * 100, 2)
            else:
                n["pnl_pct"] = 0.0

            n["price"] = float(
                r.get("price", r.get("现价", r.get("lastPrice",
                r.get("currentPrice", 0))))
            )

            if n["code"] and str(n["code"]).isdigit():
                normalized.append(n)

        return normalized
