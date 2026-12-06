"""嘉立创EDA专业版 CLI 封装。

通过子进程调用 `lceda-pro` / `easyeda-pro`，统一解析 JSON envelope：

    {"ok": true,  "value": {...}, "logs": [], "durationMs": 12}
    {"ok": false, "error": {"code": "...", "message": "..."}}

注意：PowerShell 无法直接捕获该程序 stdout，本模块用 Python 的 subprocess
capture_output 读取，工作正常；推荐在 Git Bash / Python 子进程中运行。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any, Sequence

from ..config import CLI_CANDIDATES


class EdaError(RuntimeError):
    """CLI 返回 ok:false 或调用失败时抛出。"""

    def __init__(self, message: str, *, code: str | None = None, raw: dict | None = None):
        super().__init__(message)
        self.code = code
        self.raw = raw or {}


@dataclass
class Envelope:
    """CLI 统一返回信封。"""

    ok: bool
    value: Any = None
    error: dict | None = None
    logs: list = field(default_factory=list)
    duration_ms: int | None = None
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_stdout(cls, text: str) -> "Envelope":
        text = (text or "").strip()
        if not text:
            raise EdaError("CLI 输出为空", code="EMPTY_OUTPUT")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise EdaError(
                f"CLI 输出不是合法 JSON: {text[:200]!r}", code="INVALID_JSON"
            ) from exc
        return cls(
            ok=bool(data.get("ok")),
            value=data.get("value"),
            error=data.get("error"),
            logs=data.get("logs") or [],
            duration_ms=data.get("durationMs"),
            raw=data,
        )


def find_executable() -> str | None:
    """在 PATH 上查找 CLI 可执行文件（国内版优先）。"""
    for name in CLI_CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    return None


def run(argv: Sequence[str], *, exe: str | None = None, timeout: int = 120, check: bool = True) -> Envelope:
    """调用 CLI 并解析返回信封。`check=True` 时 ok:false 抛 EdaError。"""
    exe = exe or find_executable()
    if not exe:
        raise EdaError(
            "未找到 lceda-pro / easyeda-pro，请先安装嘉立创EDA专业版 v4.1.70+",
            code="CLI_NOT_FOUND",
        )
    cmd = [exe, *argv]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise EdaError(f"命令超时({timeout}s): {cmd}", code="TIMEOUT") from exc

    try:
        env = Envelope.from_stdout(proc.stdout)
    except EdaError:
        # 非 JSON 输出：把 stderr 一并带出来便于排查
        raise EdaError(
            f"CLI 返回无法解析（rc={proc.returncode}）: stdout={proc.stdout[:200]!r} stderr={proc.stderr[:200]!r}",
            code="UNPARSEABLE_OUTPUT",
        )

    if check and not env.ok:
        err = env.error or {}
        raise EdaError(
            f"{err.get('code', 'CLI_ERROR')}: {err.get('message', '')}",
            code=err.get("code"),
            raw=env.raw,
        )
    return env


def detect(exe: str | None = None) -> dict:
    """检测客户端信息（不依赖运行中的编辑器）。"""
    exe = exe or find_executable()
    if not exe:
        return {
            "ok": False,
            "executable": None,
            "error": "CLI_NOT_FOUND",
            "hint": "安装嘉立创EDA专业版 v4.1.70+，并确保 lceda-pro 在 PATH 上",
        }
    try:
        proc = subprocess.run(
            [exe, "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        raw = proc.stdout or proc.stderr or ""
        lines = [ln for ln in raw.splitlines() if ln.strip()]
        header = lines[0] if lines else ""
        m = re.search(r"\d+\.\d+\.\d+(?:\.\w+)?", raw)
        version = m.group(0) if m else None
        return {
            "ok": proc.returncode == 0,
            "executable": exe,
            "version": version,
            "header": header,
            "returncode": proc.returncode,
        }
    except Exception as exc:  # noqa: BLE001 - 检测失败要如实上报
        return {"ok": False, "executable": exe, "error": str(exc)}


def doctor(exe: str | None = None) -> Envelope:
    """探测运行中的编辑器桥接（需要客户端已打开）。"""
    return run(["doctor"], exe=exe, check=False)


def mode_query(exe: str | None = None) -> Envelope:
    """查询运行模式：ONLINE / OFFLINE / HALF_OFFLINE。"""
    return run(["mode", "query"], exe=exe, check=False)
