# M3 实测记录（增量改版 + 约束锁定 + ERC/DFM 复验）

日期：2026-12-06 · 客户端：`lceda-pro` 4.1.126 · 模式：ONLINE

## 已打通（实测通过）

- **读器件**：`sch_SourcePrimitiveComponent.get({..., designator})` → 返回 `primitiveId / properties / pins`
- **改值**：`sch_SourcePrimitiveComponent.update({..., primitiveId, properties:{"Value": ...}})`；实测 `R1: 22k → 33k`，回读正确
- **封装**：`update`（改名/属性/位置）、`remove`（可带连线）已封装（未在演示中破坏性使用）
- **约束锁定**：改版后校验锁定位号仍存在（实测 `U1/R1` present、missing 空）
- **ERC**：`sch_Drc.check(strict, false, true)` → 违规列表；实测 case01 有 2 条 warning（`ATTRMATCHCODE`、`CHECKFLOATPIN` 悬空脚）
- **DFM**：`pcb_Dfm.checkDfm` 在**公开客户端不可用**（返回"DFM 仅在私有化构建可用"）；回退 `pcb_Drc.check`（设计规则，作为可制造性近似）；实测 0 违规
- 演示：`scripts/m3_demo.py`（改值 + 锁定校验 + ERC 前后 + DRC）

## 关键约束

- ERC 需**当前原理图图页已打开**；DFM/DRC 需**当前 PCB 文档已打开**。
- `pcb_Dfm` 仅私有化构建可用 → 公开客户端用 **PCB DRC 作可制造性近似**。
- 改值用 `update(properties)` 实测为**合并**语义：改 Value 后 LCSC/Supplier/Manufacturer 等属性均保留（已验证）。

## 补充（2026-12-06 续）：网络级锁定 + 属性保留

- **网络级约束锁定**：新增 `eda.netlist`（`get_netlist_text / parse_nets / diff_nets / check_locked`）；
  `agent.revision.apply(..., locked_nets=[...])` 在改版前后比对网表连接。
  实测锁定 `VCC/GND/RC/LED_A`，改值后 `netlock.ok=True`、差异为空。
- **属性保留已验证**：改值后 R1 仍保留 `LCSC Part Name / Supplier Part` 等，`update(properties)` 为合并语义。
- 演示 `scripts/m3_demo.py` 现含：位号锁定 + 网络锁定 + 属性保留 + ERC + DRC，25 项单测通过。

## 仍待办

- 更多改版类型（加器件 / 改连线 / 替换型号）。
- 真正 DFM 需私有化构建或其它手段；差异报告可视化。
