"""多厂商大模型适配（骨架）。

目标（M5）：同一作品、同一组测试用例，验证多家模型厂商，记录：
模型名称 + 版本、测试样例、预期结果、运行命令；实测通过越多，兼容性加分越多。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ModelProvider:
    """一个模型厂商/模型的接入描述。"""

    provider: str          # 例如 openai / anthropic / deepseek ...
    model: str             # 模型名称与版本
    base_url: str | None = None
    verified: bool = False  # 是否实测通过
    evidence: str = ""      # 运行记录路径或说明


# TODO(M5): 实现 provider 适配器与兼容性矩阵生成。
