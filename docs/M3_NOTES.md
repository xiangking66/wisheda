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
- 改值用 `update(properties)` 是替换属性表，**是否保留 LCSC 等其它属性需进一步验证**（可改 `updateAttribute` 或合并属性）。

## 待办

- **网络级约束锁定**：改版前后网表比对（当前只做了位号级）。
- 属性保留验证；更多改版类型（加器件 / 改连线 / 替换型号）。
- 真正 DFM 需私有化构建或其它手段；差异报告可视化。
