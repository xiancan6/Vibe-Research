@echo off
rem A-share 5-strategy simulated accounts: one-click installer.
rem Creates a NEW folder on the Desktop; does not modify the existing ai-dianshang folder.
setlocal
set "URL=https://raw.githubusercontent.com/xiancan6/Vibe-Research/refs/heads/claude/hopeful-curie-2o10xc/a_share_5_strategies/windows/bootstrap.py"
set "BOOT=%TEMP%\a5_bootstrap.py"
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing '%URL%' -OutFile '%BOOT%'"
if errorlevel 1 (
  echo Download failed. Check the network and run again.
  pause
  exit /b 1
)
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python not found. Install Python 3.10+ from python.org and tick "Add to PATH".
  pause
  exit /b 1
)
%PY% "%BOOT%"
pause
