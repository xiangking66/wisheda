"""Agent 核心层：需求 → 规格 → 选型 → 生成 → 改版。"""
from .spec import DesignSpec, load_spec, parse_text

__all__ = ["DesignSpec", "load_spec", "parse_text"]
