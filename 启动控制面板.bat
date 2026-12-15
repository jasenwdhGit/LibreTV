@echo off
cd /d "%~dp0"
python libretv_gui.py
if errorlevel 1 (
    echo.
    echo 启动失败，请确认已安装 PyQt5：python -m pip install PyQt5
    pause
)
