"""会话管理：一个编辑器窗口 = 一个 session（骨架）。

对应 CLI：`open` / `session list` / `session close --session <id> --destroy`。
自建会话结束时务必 `--destroy`，避免窗口堆积。
"""
from __future__ import annotations

from .client import Envelope, run


def open_session(path: str | None = None, headless: bool = True, *, exe: str | None = None) -> dict:
    """打开一个编辑器会话，返回 {sessionId, renderId, path, headless}。"""
    argv = ["open"]
    if path:
        argv += ["--path", path]
    argv += ["--headless", "true" if headless else "false"]
    env = run(argv, exe=exe)
    return env.value or {}


def list_sessions(*, exe: str | None = None) -> list:
    """列出所有会话（含 origin=cli/user、项目 path、title）。"""
    env = run(["session", "list"], exe=exe, check=False)
    value = env.value
    if isinstance(value, dict):
        return value.get("sessions", [])
    return value or []


def close_session(session_id: str, *, exe: str | None = None) -> Envelope:
    """关闭会话并销毁窗口（只会关闭 cli 自建会话）。"""
    return run(
        ["session", "close", "--session", session_id, "--destroy"], exe=exe, check=False
    )
