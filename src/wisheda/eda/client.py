"""嘉立创EDA专业版 CLI 封装。

通过子进程调用 `lceda-pro` / `easyeda-pro`，统一解析 JSON envelope：

    {"ok": true,  "value": {...}, "logs": [], "durationMs": 12}
    {"ok": false, "error": {"code": "...", "message": "..."}}

编码提示：该 CLI 在部分环境下输出的中文为 GBK、部分为 UTF-8，本模块统一按
「先 UTF-8，失败再 GBK」解码，保证中文工程名等不出现乱码。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

from ..config import CLI_CANDIDATES

_OK = True


class EdaError(RuntimeError):
    """CLI 返回 ok:false 或调用失败时抛出。"""

    def __init__(self, message: str, *, code: Optional[str] = None, raw: Optional[dict] = None):
        super().__init__(message)
        self.code = code
        self.raw = raw or {}


def _decode(data: bytes) -> str:
    """CLI 输出解码：优先 UTF-8，失败回退 GBK，最后容错。"""
    if not data:
        return ""
    for enc in ("utf-8", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


@dataclass
class Envelope:
    """CLI 统一返回信封。"""

    ok: bool
    value: Any = None
    error: Optional[dict] = None
    logs: list = field(default_factory=list)
    duration_ms: Optional[int] = None
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_stdout(cls, text: str) -> "Envelope":
        text = (text or "").strip()
        if not text:
            raise EdaError("CLI 输出为空", code="EMPTY_OUTPUT")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise EdaError(f"CLI 输出不是合法 JSON: {text[:200]!r}", code="INVALID_JSON") from exc
        return cls(
            ok=bool(data.get("ok")),
            value=data.get("value"),
            error=data.get("error"),
            logs=data.get("logs") or [],
            duration_ms=data.get("durationMs"),
            raw=data,
        )


def find_executable() -> Optional[str]:
    """在 PATH 上查找 CLI 可执行文件（国内版优先）。"""
    for name in CLI_CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    return None


def _run_bytes(cmd: Sequence[str], timeout: int) -> "subprocess.CompletedProcess":
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


def run(argv: Sequence[str], *, exe: Optional[str] = None, timeout: int = 120, check: bool = True) -> Envelope:
    """调用 CLI 并解析返回信封。`check=True` 时 ok:false 抛 EdaError。"""
    exe = exe or find_executable()
    if not exe:
        raise EdaError(
            "未找到 lceda-pro / easyeda-pro，请先安装嘉立创EDA专业版 v4.1.70+",
            code="CLI_NOT_FOUND",
        )
    cmd = [exe, *argv]
    try:
        proc = _run_bytes(cmd, timeout)
    except subprocess.TimeoutExpired as exc:
        raise EdaError(f"命令超时({timeout}s): {cmd}", code="TIMEOUT") from exc

    out = _decode(proc.stdout)
    errout = _decode(proc.stderr)
    try:
        env = Envelope.from_stdout(out)
    except EdaError:
        raise EdaError(
            f"CLI 返回无法解析（rc={proc.returncode}）: stdout={out[:200]!r} stderr={errout[:200]!r}",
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


def invoke(
    session_id: str,
    code: str,
    *,
    args: Optional[dict] = None,
    timeout: int = 120,
    exe: Optional[str] = None,
    check: bool = True,
) -> Envelope:
    """在指定会话里执行一段 JS（async 函数体）。代码经临时文件传入，避免命令行长度限制。

    `check=True` 只在 CLI 层面 ok:false（脚本执行报错）时抛出；脚本内部业务失败需自行返回。
    """
    fd, path = tempfile.mkstemp(suffix=".js", prefix="wisheda_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(code)
        argv = [
            "invoke",
            "--session",
            session_id,
            "--code-file",
            path,
            "--timeout",
            str(int(timeout * 1000)),
        ]
        if args is not None:
            argv += ["--args", json.dumps(args, ensure_ascii=False)]
        return run(argv, exe=exe, timeout=timeout + 30, check=check)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def invoke_value(
    session_id: str,
    code: str,
    *,
    args: Optional[dict] = None,
    timeout: int = 120,
    exe: Optional[str] = None,
) -> Any:
    """invoke 的便捷封装：执行失败抛 EdaError，成功返回 `value`。"""
    env = invoke(session_id, code, args=args, timeout=timeout, exe=exe)
    if not env.ok:
        err = env.error or {}
        raise EdaError(
            f"{err.get('code', 'EXECUTION_ERROR')}: {err.get('message', '')}",
            code=err.get("code"),
            raw=env.raw,
        )
    return env.value


def detect(exe: Optional[str] = None) -> dict:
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
        proc = _run_bytes([exe, "--help"], 30)
        raw = _decode(proc.stdout) or _decode(proc.stderr)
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


def doctor(exe: Optional[str] = None) -> Envelope:
    """探测运行中的编辑器桥接（需要客户端已打开）。"""
    return run(["doctor"], exe=exe, check=False)


def mode_query(exe: Optional[str] = None) -> Envelope:
    """查询运行模式：ONLINE / OFFLINE / HALF_OFFLINE。"""
    return run(["mode", "query"], exe=exe, check=False)
