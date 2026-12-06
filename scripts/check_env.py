"""环境自检脚本：检测嘉立创EDA客户端与 CLI。

用法（在仓库根目录）：
    PYTHONPATH=src python scripts/check_env.py
"""
from __future__ import annotations

import json
import sys

from wisheda.eda import client


def main() -> int:
    info = client.detect()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if info.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
