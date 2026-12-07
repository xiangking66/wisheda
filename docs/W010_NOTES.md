# W010：DRC 反馈闭环 + A* 连通修复

## 背景
M4 网格 A* 首版在真机上 DRC = **7 条**：**1× Safe Spacing + 6× No Connection（开路）**。
根因不是"没有画线"，而是**画出的铜与焊盘/已有铜没真正接上**（网格量化导致端点落在焊盘内缘之外、
桥线自身悬空），以及个别走线因栅格量化贴近相邻 SMD 焊盘（5.98 < 6mil）。

## 方案（oracle 驱动，而非盲目补线）
把嘉立创 EDA 的 `pcb_Drc` 当作**验收 oracle**，形成闭环：

1. `pcb_Drc.check(true,false,true)` + `pcb_Drc.getDrcResult()` 取**真实违规**（`totalErrors`，兼容 `totalCount`）。
2. 解析 `errorType === "No Connection"` 的违规，取 `obj1`/`obj2` 的 primitive id；
   用 `pcb_Net.getAllPrimitivesByNet(net)` 建 **id → {net, type, 坐标, 层}** 索引。
3. 对每条开路，取两端最近铜点做锚点，用 `agent.grid_router.astar_world`（**端点精确吸附**到焊盘中心/
   走线端点，跨层自动打孔）在"排除本网络、避让其它网络"的硬障碍下补桥。
4. 每轮应用后**重新跑 DRC**，最多 4 轮，直到 `totalErrors == 0`（且 No Connection == 0）。
5. A* 的阻塞栅格加安全余量（`clearance + 0.5×pitch`），全局布线再加 `max(clearance, 6 + 0.75×pitch)`，
   预防量化的 Safe Spacing。

## 代码
- 新增 `src/wisheda/eda/conn_repair.py`
  - 纯逻辑（可单测，不依赖 EDA）：`normalize_drc` / `is_no_connection` / `evaluate_gate` /
    `primitive_feature` / `index_primitives` / `net_components` / `plan_bridges` /
    `plan_violation_bridges`。
  - JS 桥：`fetch_drc` / `fetch_primitives` / `drc_gate` / `repair_until_clean`。
- `src/wisheda/eda/route_grid.py`
  - `route_and_apply(..., verify_drc=True, drc_rounds=4)`：应用初始布线后调用
    `conn_repair.repair_until_clean`，并在返回值里给出 `drc` 报告。
  - 布线 clearance 增加量化安全余量。
- `src/wisheda/agent/grid_router.py`
  - 新增 `astar_world(start_world, goal_world, blocked, spec, layer)`：世界坐标端点精确吸附的 A*。
- `scripts/m4_route_repair.py`：真机一键跑布线 + 修复 + DRC 门禁（退出码 0 = DRC 清零）。

## 运行 / 验收
```
PYTHONPATH=src python -m compileall -q src tests
PYTHONPATH=src python -m unittest discover -s tests
# 真机（已打开并登录嘉立创 EDA，且当前 PCB 为待布线板）：
PYTHONPATH=src python scripts/m4_route_repair.py
```
`scripts/m4_route_repair.py` 打印的 `DRC gate.passed == true` 即表示
`totalErrors == 0`、`No Connection == 0`。