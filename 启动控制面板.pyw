# -*- coding: utf-8 -*-
"""
LibreTV 控制面板 - 无控制台启动器
双击运行：使用 pythonw.exe，不弹出命令行黑框。
若启动出错，错误信息会写入同目录的 gui_error.log。
"""
import os
import sys
import traceback

# 确保脚本所在目录在搜索路径中（双击时工作目录可能不是脚本目录）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

try:
    from libretv_gui import main
    main()
except Exception:
    log_path = os.path.join(BASE_DIR, "gui_error.log")
    try:
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(traceback.format_exc())
    except Exception:
        pass
    sys.exit(1)
