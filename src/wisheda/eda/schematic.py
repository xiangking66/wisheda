"""原理图读写（Source API 封装，骨架）。

真实调用在 CLI 的 `invoke` 内执行 JavaScript，例如：

    const res = await eda.sch_SourcePrimitiveComponent.add({ ...identity, ...opts });
    if (!res.ok) throw new Error(`${res.error.code}: ${res.error.message}`);
    await eda.sch_SourceDocument.waitForPersistReady({ projectId });
    await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });

身份三元组：{ projectId, schematicName, pageName }，均可从
`eda.dmt_Schematic.getAllSchematicsInfo()` / `getAllSchematicPagesInfo()` 读取。

本模块目前只提供数据模型与接口签名，M1 阶段实现真正的 invoke 调用。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass
class PageRef:
    """原理图页面身份三元组。"""

    project_id: str
    schematic_name: str
    page_name: str

    def as_dict(self) -> dict:
        return {
            "projectId": self.project_id,
            "schematicName": self.schematic_name,
            "pageName": self.page_name,
        }


def add_component(ref: PageRef, component: dict, *, exe: str | None = None) -> dict:
    """TODO(M1): 通过 invoke 调用 sch_SourcePrimitiveComponent.add。"""
    raise NotImplementedError("Source API 写入将在 M1 实现")


def add_wire(ref: PageRef, line: Sequence[Sequence[float]], net: str | None = None, *, exe: str | None = None) -> dict:
    """TODO(M1): 通过 invoke 调用 sch_SourcePrimitiveWire.add。"""
    raise NotImplementedError("Source API 写入将在 M1 实现")


def add_net_label(ref: PageRef, name: str, position: Sequence[float], *, exe: str | None = None) -> dict:
    """TODO(M1): 通过 invoke 调用 sch_SourcePrimitiveAttribute.addNetLabel。"""
    raise NotImplementedError("Source API 写入将在 M1 实现")
