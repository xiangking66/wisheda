"""WishEDA MCP 服务（骨架）。

把 EDA 原子能力暴露为 MCP 工具，供任意 Agent 宿主调用。

依赖（可选）：`pip install -e .[mcp]`
运行：在仓库根目录 `PYTHONPATH=src python -m mcp_server.server`

注意：本文件当前只暴露环境类工具；原理图/导出/复验等工具随 M1–M3 补齐。
"""
from __future__ import annotations

try:  # 可选依赖：未安装时不影响包导入
    from mcp.server.fastmcp import FastMCP  # type: ignore
except Exception:  # pragma: no cover
    FastMCP = None  # type: ignore


def build_server():
    """构建并返回 MCP 服务实例。"""
    if FastMCP is None:
        raise RuntimeError("未安装 mcp：先执行 `pip install -e .[mcp]`")

    from wisheda.eda import client

    mcp = FastMCP("wisheda")

    @mcp.tool()
    def detect_eda() -> dict:
        """检测嘉立创EDA客户端与 CLI 是否可用（版本、可执行文件）。"""
        return client.detect()

    @mcp.tool()
    def eda_doctor() -> dict:
        """探测运行中的编辑器桥接状态。"""
        env = client.doctor()
        return {"ok": env.ok, "value": env.value, "error": env.error}

    @mcp.tool()
    def eda_mode() -> dict:
        """查询编辑器运行模式（ONLINE / OFFLINE / HALF_OFFLINE）。"""
        env = client.mode_query()
        return {"ok": env.ok, "value": env.value, "error": env.error}

    # TODO(M1+): session_open / schematic_add_component / export_bom / run_erc 等工具
    return mcp


def main() -> None:
    build_server().run()


if __name__ == "__main__":
    main()
