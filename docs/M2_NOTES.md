# M2 实测记录（端到端生成 · 器件放置 + 导出）

日期：2026-12-06 · 客户端：`lceda-pro` 4.1.126 · 模式：ONLINE

## 已打通（实测通过）

- **搜器件**：`lib_Device.search(key)` 检索系统器件库，返回 `name / libraryUuid / footprintName / uuid`
- **放器件**：`sch_SourcePrimitiveComponent.add({ projectId, schematicName, pageName, libraryUuid, name, x, y })`
  - Source API 按**名称**寻址，不需要页面打开
  - 省略 designator 时自动分配
- **批量放置**：`agent.generator.generate(parts)` 网格排版 — 实测 4 个器件全部成功（NE555 / 100nF / 10k / LED）
- **导出**：BOM `906 B`（含全部器件 + 立创料号/价格）、网表 `4037 B`
- **测试**：19 项单测通过；`scripts/m2_demo.py` 实测放置 + 导出 + BOM 命中核对

## 关键约束

- 放器件可不开页面；但**导出 BOM/网表前必须 `openDocument` + `waitForDocumentReady`**，写后最好 `waitForAllDocsConsistent` 再导出，否则可能拿到旧结果。
- designator 自动分配实测按 `U1,U2...` 顺序，**不区分 R/C/D 前缀**。

## 待改进（M2 → M3）

1. **选型质量**：关键词搜索取第一条不可靠（`100nF`→某电容型号、`10k`→`PX9210K` 电源模块）。
   M3 改为精确型号 / 立创编号（`getByLcscIds`）+ 分类与参数约束。
2. **连线**：尚未放导线/网络标号。需用 `sch_SourcePrimitiveWire.add` + 引脚几何（`sch_SourcePin.getGeometry`），产出真实 nets。
3. **布局**：当前网格 naive，需按电路结构分区。
4. **Gerber/STEP**：尚未接入导出。
