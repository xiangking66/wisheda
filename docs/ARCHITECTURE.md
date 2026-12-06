# 架构与数据流

## 总览

WishEDA 由三层组成：

1. **EDA 接入层 `wisheda.eda`** —— 把嘉立创EDA专业版 CLI 封装为稳定的 Python 接口
2. **Agent 核心层 `wisheda.agent`** —— 需求 → 规格 → 选型 → 生成 → 改版
3. **复验层 `wisheda.verify`** —— ERC / DFM / 指标复算

对外暴露两种形态：**CLI**（`wisheda`）与 **MCP 服务**（`mcp_server/`），配合 `skills/wisheda/SKILL.md` 供任意 Agent 宿主调用。

## 数据流

```text
自然语言需求 (spec.yaml / 文本)
    │
    ▼  agent.spec.parse()
设计规格 Spec (功能指标 / 接口 / 供电 / 成本 / 结构约束)
    │
    ▼  agent.selection.select()
器件清单 (型号 / 参数 / 参考价 / 封装)
    │
    ▼  agent.generator.generate()
eda.schematic (Source API)  ──►  .eprj3 原生工程 (可编辑)
    │                                   │
    │                                   ▼  eda.export
    │                              BOM / 网表 / Gerber / STEP
    ▼  agent.revision.apply()
差异改版 + 约束锁定 (locked nets/components)
    │
    ▼  verify.erc / verify.dfm
复验报告 (差异 / 违规 / 受影响指标)
```

## EDA 接入层要点

- **CLI 调用**：`lceda-pro` 子进程；每条命令返回统一 JSON envelope `{ok, value, error, logs, durationMs}`。`client.py` 负责定位可执行文件、调用、解析，并在 `ok:false` 时抛出结构化异常。
- **Source API 优先**：原理图读写走 `eda.sch_SourcePrimitive*`（`invoke` 内），按 `{projectId, schematicName, pageName}` 身份寻址，不依赖页面打开，速度快。
- **等待屏障**（保证可复现）：
  - 写后读磁盘 / 交接 → `SCH_SourceDocument.waitForPersistReady`
  - 写后读网表 / DRC / 区域 → `SCH_Document.waitForAllDocsConsistent`
- **版本门槛**（本机 4.1.126 均满足）：Source 创建/更新 ≥4.1.83；`waitForPersistReady` ≥4.1.106；`waitForAllDocsConsistent` ≥4.1.118。
- **PCB 边界**：`PCB_Source*` 仍为 alpha，默认走画布 `PCB_Primitive*` 或导出路径兜底。
- **写入范围**：只在 `SYS_FileSystem.getProjectsPaths()` 返回的工程根目录内写；路径统一用正斜杠。

## 目录职责

| 模块 | 职责 | 当前状态 |
|---|---|---|
| `eda/client.py` | 子进程调用 + envelope 解析 + 环境检测 + `invoke` | 可用 |
| `eda/project.py` | 工程 create/open/read + 默认图页解析 | 可用（建工程需账号会话） |
| `eda/session.py` | 会话 open/list/close | 可用 |
| `eda/schematic.py` | 文档 open/ready/close、原理图列表；建图/建页 | open/close/list 可用；create 实验性 |
| `eda/export.py` | BOM/网表导出（File→base64→落盘）；Gerber/STEP 待补 | BOM/网表可用 |
| `agent/spec.py` | 需求→规格数据模型 | 骨架 |
| `agent/selection.py` | 器件选型 | 关键词搜索占位（选型质量待改进） |
| `agent/generator.py` | 器件清单→放置到图页 | 器件放置可用；连线待补 |
| `agent/revision.py` | 增量改版 + 约束锁定 | 骨架 |
| `verify/erc.py` / `dfm.py` | 复验 | 骨架 |

> "骨架"= 接口与数据模型已定义、内部实现为最小可用/待填充，随里程碑逐步落地。
