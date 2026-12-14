# -*- coding: utf-8 -*-
"""Windows 一键安装（由 install_windows.bat 下载并运行）。

做的事（全部只在桌面新建的「A股五策略模拟账户」文件夹里写文件，不改 ai电商 里的任何东西）：
  1. 在桌面新建「A股五策略模拟账户」，从 GitHub 下载五策略程序
  2. 安装/升级 akshare、pandas
  3. 检查数据接口
  4. 找到原有「a股模拟账户」的每日更新程序（只读取路径，不改动）
  5. 生成「每日运行.bat」：先跑原每日更新程序，再跑 5 个策略
  6. 在任务计划程序建「A股虚拟账户每日更新」：周一到周五 17:30（错过会在开机后补跑）
  7. 补跑 12-14（原程序 + 5 个策略），再跑回测、写对比报告并打开
"""
import ctypes
import json
import os
import subprocess
import sys
import urllib.request

REPO_RAW = "https://raw.githubusercontent.com/xiancan6/Vibe-Research/refs/heads/claude/hopeful-curie-2o10xc/a_share_5_strategies/"
FOLDER_NAME = "A股五策略模拟账户"
TASK_NAME = "A股虚拟账户每日更新"
FILES = [
    "run.py",
    "README.md",
    "five_strategies/__init__.py",
    "five_strategies/config.py",
    "five_strategies/data.py",
    "five_strategies/market.py",
    "five_strategies/fundamentals.py",
    "five_strategies/account.py",
    "five_strategies/engine.py",
    "five_strategies/loader.py",
    "five_strategies/report.py",
    "five_strategies/backtest.py",
    "five_strategies/daily.py",
    "five_strategies/strategies/__init__.py",
    "five_strategies/strategies/s1_tail.py",
    "five_strategies/strategies/s2_qulla.py",
    "five_strategies/strategies/s3_minervini.py",
    "five_strategies/strategies/s4_canslim.py",
    "five_strategies/strategies/s5_magic.py",
    "windows/bootstrap.py",
]
KEEP_USER_FILES = ("five_strategies/config.py",)   # 已存在时不覆盖（保留你改过的阈值）


def say(*a):
    print(*a, flush=True)


def desktop():
    try:
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY
        if buf.value and os.path.isdir(buf.value):
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def download(home):
    say(f"[1/7] 下载程序到 {home}")
    for rel in FILES:
        dst = os.path.join(home, *rel.split("/"))
        if rel in KEEP_USER_FILES and os.path.exists(dst):
            new = dst + ".new"
            urllib.request.urlretrieve(REPO_RAW + rel, new)
            say(f"      保留你现有的 {rel}，新版另存为 {os.path.basename(new)}")
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        urllib.request.urlretrieve(REPO_RAW + rel, dst)
    say(f"      共 {len(FILES)} 个文件")


def pip_install():
    say("[2/7] 安装/升级 akshare、pandas（数据接口经常更新，每次安装都升级）")
    subprocess.call([sys.executable, "-m", "pip", "install", "-U", "-q", "akshare", "pandas"])


def find_existing():
    """在常见位置找 ai电商\\a股模拟账户。"""
    roots = [desktop(), os.path.expanduser("~"), os.path.join(os.path.expanduser("~"), "Documents")]
    for drv in "CDEFG":
        if os.path.exists(f"{drv}:\\"):
            roots.append(f"{drv}:\\")
    seen = set()
    hits = []
    for root in roots:
        for cur, dirs, _ in os.walk(root):
            depth = cur[len(root):].count(os.sep)
            if depth >= 4:
                dirs[:] = []
            dirs[:] = [d for d in dirs if not d.startswith((".", "$")) and d not in
                       ("Windows", "Program Files", "Program Files (x86)", "AppData", "node_modules", FOLDER_NAME)]
            if os.path.basename(cur).lower() == "a股模拟账户" and "ai电商" in cur:
                rp = os.path.realpath(cur)
                if rp not in seen:
                    seen.add(rp)
                    hits.append(cur)
                dirs[:] = []
    return hits


def pick_daily_script(folder):
    pys = [f for f in os.listdir(folder) if f.lower().endswith(".py")]
    keys = ("daily", "每日", "update", "更新", "日更")
    cands = [f for f in pys if any(k in f.lower() for k in keys) and "回测" not in f and "backtest" not in f.lower()]
    if len(cands) == 1:
        return cands[0]
    lst = cands or pys
    if not lst:
        return None
    say("      在原文件夹里找到这些 Python 程序，请输入「每日更新」程序的编号（直接回车=不运行原程序）：")
    for k, f in enumerate(lst, 1):
        say(f"        {k}. {f}")
    ans = input("      编号：").strip()
    return lst[int(ans) - 1] if ans.isdigit() and 1 <= int(ans) <= len(lst) else None


def locate_existing(home):
    say("[4/7] 查找原有「ai电商\\a股模拟账户」的每日更新程序（只读取，不修改）")
    cfg_path = os.path.join(home, "本机设置.json")
    if os.path.exists(cfg_path):
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        if cfg.get("existing_script") and os.path.exists(cfg["existing_script"]):
            say(f"      沿用上次设置：{cfg['existing_script']}")
            return cfg["existing_script"]
    hits = find_existing()
    folder = None
    if len(hits) == 1:
        folder = hits[0]
    elif len(hits) > 1:
        for k, h in enumerate(hits, 1):
            say(f"        {k}. {h}")
        ans = input("      找到多个，输入编号：").strip()
        folder = hits[int(ans) - 1] if ans.isdigit() and 1 <= int(ans) <= len(hits) else None
    if not folder:
        p = input("      没自动找到。请把「a股模拟账户」文件夹拖进这个窗口后回车（直接回车=跳过原程序）：").strip().strip('"')
        folder = p if p and os.path.isdir(p) else None
    script = None
    if folder:
        name = pick_daily_script(folder)
        script = os.path.join(folder, name) if name else None
    say(f"      原每日更新程序：{script or '（不运行）'}")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump({"existing_script": script}, f, ensure_ascii=False, indent=1)
    return script


def write_runner(home, script):
    say("[5/7] 生成「每日运行.bat」")
    py = sys.executable
    lines = ["@echo off"]
    if script:
        lines += [f'cd /d "{os.path.dirname(script)}"',
                  f'echo ===== %date% %time% 原每日更新程序 =====>> "{home}\\logs\\原程序每日更新.log"',
                  f'"{py}" "{script}" >> "{home}\\logs\\原程序每日更新.log" 2>&1']
    lines += [f'cd /d "{home}"', f'"{py}" run.py daily']
    path = os.path.join(home, "每日运行.bat")
    os.makedirs(os.path.join(home, "logs"), exist_ok=True)
    with open(path, "w", encoding="mbcs") as f:   # 中文 Windows 的 bat 需 ANSI(GBK) 编码
        f.write("\r\n".join(lines) + "\r\n")
    return path


def register_task(bat):
    say(f"[6/7] 建计划任务「{TASK_NAME}」：周一至周五 17:30（节假日程序自动识别跳过，错过会在开机后补跑）")
    ps = (
        f"$a=New-ScheduledTaskAction -Execute '{bat}';"
        "$t=New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 17:30;"
        "$s=New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 4) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries;"
        f"Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $a -Trigger $t -Settings $s -Force | Out-Null"
    )
    r = subprocess.call(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps])
    if r != 0:
        r = subprocess.call(["schtasks", "/Create", "/F", "/TN", TASK_NAME, "/SC", "WEEKLY",
                             "/D", "MON,TUE,WED,THU,FRI", "/ST", "17:30", "/TR", f'"{bat}"'])
    say("      任务已建好" if r == 0 else "      建任务失败，请右键 install_windows.bat「以管理员身份运行」后重试")
    return r == 0


def main():
    home = os.path.join(desktop(), FOLDER_NAME)
    os.makedirs(home, exist_ok=True)
    download(home)
    pip_install()
    say("[3/7] 检查数据接口")
    subprocess.call([sys.executable, "run.py", "check"], cwd=home)
    script = locate_existing(home)
    bat = write_runner(home, script)
    register_task(bat)
    say("[7/7] 补跑 12-14（原程序 + 5 个策略），再跑回测、写对比报告。第一次要下载全市场行情和财报，约 30–60 分钟，请勿关闭窗口")
    say("      回测：上周 5 个策略 + 中长线近 6 个月")
    subprocess.call([sys.executable, "run.py", "backtest"], cwd=home)
    say("      每日：原每日更新程序 + 5 个策略（自动从 12-14 补到最近收盘日）")
    subprocess.call(["cmd", "/c", bat], cwd=home)
    rep = os.path.join(home, "reports", "五策略对比报告.md")
    daily = os.path.join(home, "reports", "最新日报.md")
    say("\n完成。文件都在：" + home)
    for p in (rep, daily):
        if os.path.exists(p):
            say("  " + p)
            try:
                os.startfile(p)
            except Exception:
                pass


if __name__ == "__main__":
    main()
