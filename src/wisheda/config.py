"""运行配置：路径与常量。"""
from __future__ import annotations

import os

_HERE = os.path.dirname(os.path.abspath(__file__))  # .../src/wisheda
_SRC = os.path.dirname(_HERE)                       # .../src
REPO_ROOT = os.path.dirname(_SRC)                   # .../wisheda

CASES_DIR = os.path.join(REPO_ROOT, "cases")
OUT_DIR = os.path.join(REPO_ROOT, "out")
EXPORT_DIR = os.path.join(REPO_ROOT, "exports")

# 支持的两版 CLI（国内版 / 国际版）
CLI_CANDIDATES = ("lceda-pro", "easyeda-pro")
