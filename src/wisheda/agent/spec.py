"""需求 → 设计规格 的数据模型与解析（骨架）。"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


@dataclass
class DesignSpec:
    """结构化的设计规格。"""

    name: str
    goal: str = ""
    functional: list = field(default_factory=list)   # 功能指标
    interfaces: list = field(default_factory=list)   # 接口需求
    power: dict = field(default_factory=dict)         # 供电需求
    constraints: dict = field(default_factory=dict)   # 成本/结构约束
    raw: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "goal": self.goal,
            "functional": self.functional,
            "interfaces": self.interfaces,
            "power": self.power,
            "constraints": self.constraints,
        }


def load_spec(path: str) -> DesignSpec:
    """从 spec.json / spec.yaml 读取设计规格。

    `.yaml` 需要可选依赖 pyyaml；`.json` 开箱可用。
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    elif ext in (".yaml", ".yml"):
        try:
            import yaml  # 可选依赖
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "读取 .yaml 需要 pyyaml：pip install pyyaml，或改用 .json"
            ) from exc
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    else:
        raise ValueError(f"不支持的规格文件: {path}")

    data = data or {}
    return DesignSpec(
        name=data.get("name", ""),
        goal=data.get("goal", ""),
        functional=data.get("functional", []),
        interfaces=data.get("interfaces", []),
        power=data.get("power", {}),
        constraints=data.get("constraints", {}),
        raw=data,
    )


def parse_text(text: str) -> DesignSpec:
    """TODO(M2): 用大模型把自然语言需求解析为 DesignSpec。

    当前仅做占位：把整段文本放进 goal。
    """
    return DesignSpec(name="untitled", goal=(text or "").strip(), raw={"text": text})
