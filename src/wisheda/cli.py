"""WishEDA 命令行入口（零第三方依赖，仅标准库）。"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__
from .config import CASES_DIR
from .eda import client


def _print(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_detect(args) -> int:
    _print(client.detect(exe=args.exe))
    return 0


def cmd_doctor(args) -> int:
    env = client.doctor(exe=args.exe)
    _print({"ok": env.ok, "value": env.value, "error": env.error})
    return 0 if env.ok else 1


def cmd_mode(args) -> int:
    env = client.mode_query(exe=args.exe)
    _print({"ok": env.ok, "value": env.value, "error": env.error})
    return 0 if env.ok else 1


def cmd_cases(args) -> int:
    items = []
    if os.path.isdir(CASES_DIR):
        for name in sorted(os.listdir(CASES_DIR)):
            if os.path.isdir(os.path.join(CASES_DIR, name)):
                items.append(name)
    _print({"cases_dir": CASES_DIR, "cases": items})
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wisheda", description="许愿式硬件开发 Agent")
    parser.add_argument("--version", action="version", version=f"wisheda {__version__}")
    sub = parser.add_subparsers(dest="command")

    specs = [
        ("detect", "检测嘉立创EDA客户端与CLI是否可用", cmd_detect),
        ("doctor", "探测运行中的编辑器桥接", cmd_doctor),
        ("mode", "查询运行模式（ONLINE/OFFLINE/HALF_OFFLINE）", cmd_mode),
        ("cases", "列出可用验证案例", cmd_cases),
    ]
    for name, help_, func in specs:
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("--exe", default=None, help="CLI 可执行文件路径（默认自动检测）")
        sp.set_defaults(func=func)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except client.EdaError as exc:
        _print({"ok": False, "error": {"code": exc.code, "message": str(exc)}})
        return 1


if __name__ == "__main__":
    sys.exit(main())
