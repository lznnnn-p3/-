# -*- coding: utf-8 -*-
"""PyInstaller 打包脚本：生成单文件 exe。

用法：python build_exe.py
产物：dist/书海阁小说爬虫.exe
"""
import subprocess
import sys

cmd = [
    sys.executable, "-m", "PyInstaller",
    "--onefile",                # 单文件 exe
    "--windowed",               # 不显示控制台窗口
    "--name", "书海阁小说爬虫",
    "--clean",
    "--noconfirm",
    # 排除用不到的大模块，减小体积
    "--exclude-module", "PySide6.WebEngine",
    "--exclude-module", "PySide6.WebEngineCore",
    "--exclude-module", "PySide6.WebEngineWidgets",
    "--exclude-module", "PySide6.QtWebEngine",
    "--exclude-module", "PySide6.QtWebEngineCore",
    "--exclude-module", "PySide6.QtWebEngineWidgets",
    "--exclude-module", "PySide6.QtQml",
    "--exclude-module", "PySide6.QtQuick",
    "--exclude-module", "PySide6.Qt3DCore",
    "--exclude-module", "PySide6.QtMultimedia",
    "--exclude-module", "PySide6.QtPdf",
    "--exclude-module", "matplotlib",
    "--exclude-module", "numpy",
    "app_gui.py",
]

print("执行打包:", " ".join(cmd))
result = subprocess.run(cmd)
sys.exit(result.returncode)
