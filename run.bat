@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONPATH=%CD%\src"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m trae_chat_share --interactive
    goto :done
)

where python >nul 2>nul
if not errorlevel 1 (
    python -m trae_chat_share --interactive
    goto :done
)

where py >nul 2>nul
if not errorlevel 1 (
    py -3 -m trae_chat_share --interactive
    goto :done
)

echo.
echo 未找到 Python 3。请先安装 Python 后重新运行本工具。
echo.

:done
echo.
echo 按任意键关闭窗口...
pause >nul
