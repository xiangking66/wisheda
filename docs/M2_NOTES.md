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

## 连线 + 精确选型（2026-12-06 续，M2 基本完成）

- **精确选型**：`lib_Device.getByLcscIds` 实测可按立创编号精确取器件；也可按 exact 名称 / 封装包含筛选。
  case01 命中 NE555(C504549)、10kΩ 0603(C25804)、100nF(C9900015256)、LED0603(C9900002572)，BOM 带价格。
- **放置**：4/4 成功，designator 指定 U1/R1/C1/D1。
- **连线/网标**：`sch_SourcePin.getGeometry` 给出每个引脚绝对连接点 (x,y,side)；
  `sch_SourcePrimitiveWire.add` + `sch_SourcePrimitiveAttribute.addNetLabel` 拉短线 + 打同名网标即可建立连接。
  case01 连线 13 条成功，网表出现 `VCC/GND/RC/LED_A` 真实网络。
- **导出**：BOM 874B（4 器件含立创料号+价格）、网表 3252B（PROTEL NETLIST 2.0，含全部器件与网络）。
- 单测 21 项通过。

### 仍待办

- LED 引脚以数字 `1/2` 为主（`A/K` 命名不适用），LED **极性需按器件核对**。
- 布局仍为网格；555 拓扑为演示级，**电气正确性需评审**（Gerber/STEP 已接入，见下节）。
- 每次运行新建工程会在账号留残留（`deleteProject` 受权限限制），需定期手动清理。

## Gerber / STEP 导出（2026-12-06 续，M2 收尾）

- 新增 `eda.pcb`：`create_pcb / create_board / sync_schematic_to_pcb`（openDocument → pcb_Document.importChanges）。
- 新增 `eda.export.get_gerber / get_step`（File→base64→落盘）。
- 实测（case01 工程）：PCB 同步 `imported=true`；导出 `case01_Gerber.zip` 4326B、`case01_3D.step` 1633B（文件头 `ISO-10303-21;`，合法 STEP）。
- `scripts/gerber_demo.py` 演示；`scripts/case01_run.py` 已接上 PCB + Gerber/STEP。
- 说明：当前 Gerber 为**未布局/未布线**的初始 PCB（仅有导入的封装焊盘），布线质量属于后续 PCB 阶段；STEP 为板+元件模型的基础几何。
- **干净结构要点**：`createProject` 模板已自带 `Board1（Schematic1 + PCB1）`，**直接复用该 PCB 做 importChanges 即可**，不要额外 `createPcb/createBoard`，否则会产生多余 Board（Board1_1 等）。
