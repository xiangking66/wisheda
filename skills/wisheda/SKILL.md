---
name: wisheda
description: >-
  许愿式硬件开发 Agent（WishEDA）。把一句自然语言产品构想，通过嘉立创EDA专业版 CLI
  （lceda-pro）与 .eprj3 工程，端到端生成可编辑原理图、BOM、网表与制造文件；
  支持需求变更后的增量改版、约束锁定与 ERC/DFM 闭环复验。
  触发场景：用户给出硬件产品构想、要求生成/修改原理图、检查电气规则或可制造性、
  或要求从需求到 BOM/制造文件的端到端流程。
---

# WishEDA Agent Skill

## 何时使用

- 用户用一句话描述硬件产品（如"锂电池供电的 555 呼吸灯板，Type-C 充电"），希望直接得到可编辑工程
- 用户要求在已有 `.eprj3` 工程上做需求变更（增量改版），并保留已锁定的设计约束
- 用户要求做电气规则检查（ERC）或基础可制造性检查（DFM）
- 用户要求从需求产出 BOM / 网表 / Gerber / STEP

## 前置条件

- 安装嘉立创EDA专业版桌面客户端 v4.1.70+（CLI 随客户端提供）
- 确认 `lceda-pro` 可用：`PYTHONPATH=src python -m wisheda.cli detect`
- 读写工程时需打开对应工程所在会话（`eda.session.open_session`）

## 可用能力（原子工具）

| 能力 | 入口 | 状态 |
|---|---|---|
| 检测客户端/CLI | `wisheda detect` | 可用 |
| 探测编辑器桥接 | `wisheda doctor` | 可用 |
| 查询运行模式 | `wisheda mode` | 可用 |
| 列出验证案例 | `wisheda cases` | 可用 |
| 会话管理 | `wisheda.eda.session` | 骨架（M1） |
| 原理图读写 | `wisheda.eda.schematic` | 骨架（M1） |
| 导出 BOM/网表/Gerber/STEP | `wisheda.eda.export` | 骨架（M1） |
| 需求→规格→选型→生成 | `wisheda.agent.*` | 骨架（M2） |
| 增量改版 + 约束锁定 | `wisheda.agent.revision` | 骨架（M3） |
| ERC / DFM 复验 | `wisheda.verify.*` | 骨架（M3） |
| MCP 服务 | `python -m mcp_server.server` | 骨架 |

## 典型用法

1. **环境自检**：`PYTHONPATH=src python -m wisheda.cli detect`，确认 `ok:true` 与版本
2. **加载案例**：读取 `cases/case01_555_breath/spec.yaml`
3. **解析规格**：`wisheda.agent.spec.load_spec(path)` → `DesignSpec`
4. **选型**：`wisheda.agent.selection.select(spec)` → BOM
5. **生成原理图**：`wisheda.agent.generator.generate(spec, bom, page)`（M2）
6. **改版**：`wisheda.agent.revision.apply_revision(spec, change, locked=[...])`（M3）
7. **复验**：`wisheda.verify.erc.run_erc(project)` / `wisheda.verify.dfm.run_dfm(project)`（M3）

## 设计约束（务必遵守）

- **Source API 优先**：原理图通过 `sch_SourcePrimitive*` 读写，按 `{projectId, schematicName, pageName}` 寻址
- **等待屏障**：写后读磁盘用 `waitForPersistReady`，读网表/DRC 用 `waitForAllDocsConsistent`
- **PCB 为 alpha**：PCB 布局走画布 `PCB_Primitive*` 或导出路径兜底，不要假设 PCB Source 可用
- **写入范围**：只在 `SYS_FileSystem.getProjectsPaths()` 返回目录内写；路径用正斜杠
- **不虚构**：做不到的能力如实说明，不要编造已完成
