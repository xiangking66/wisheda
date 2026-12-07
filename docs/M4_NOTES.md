# M4 实测记录（PCB：板框 + AI 布线）

日期：2026-12-07 · 客户端：`lceda-pro` 4.1.126 · 用用户已登录窗口会话

## 已打通（实测）

- **器件上板**：`pcb_Document.importChanges(schUuid, true)` + `pcb_Document.save()`；Pick&Place 确认器件在板。
- **板框（关键突破）**：板框层必须用 **`pcb_PrimitivePolyline.create('', 11, polygon, width, lock)`**（`PrimitiveLine`/`PrimitiveRegion` 在板框层会报 `primitiveId` 错）。
  实测建框成功，Gerber 的 `GKO` 由空 → 有真实 BoardOutline 内容（627→783/905B）。
- **AI 布线（机制）**：`pcb_Net.getAllPrimitivesByNet(net)` 取每网络焊盘坐标；`pcb_PrimitiveLine.create(net, 1, x1,y1,x2,y2, 10, false)` 画铜线。
  单网实测：VCC 两焊盘连线后 `pcb_Net.getNetLength('VCC')` 由 0→132.31。
  多网基线（4 网络）：全部连通（RC/GND/LED_A/VCC 的 netlength 均 >0），GKO 905B、GTL 1626B。

## 未达标（必须解决）

- **DRC 报 Clearance Error 2 条（Track-to-Track）**：单层 L 形基线布线会交叉短路，**不满足零缺陷**。
  => 真正无冲突布线需要 **2 层 + 过孔避让的迷宫布线算法**（工作量较大），或使用成熟布线器。
- **干净工程 importChanges 后 `getAllNets` 为空**（焊盘未真正进 PCB），需单独排查导入条件。
- 内置 `autoRouting()` 仍 0/4（不采用）；`open-auto-router` 扩展已装但其 CLI 函数调不动、bridge `edaConnected:false`。

## 结论

"板框 + 能画线连通"成立；"多网络无短路、可下单"尚未成立。下一步二选一：
1. 自研 2 层迷宫布线（真·AI 布线，风险高、周期长）；
2. 接入 `open-auto-router` 成熟布线器（可靠，但属"自动布线"）。

## 网格 A* 集成首跑（2026-12-07，用户已选"自研2层"）
- 新建 `WishEDA_g1` 工程，4 网络；`eda.route_grid` 接入 `agent.grid_router`：**19 段 + 2 过孔、18.3s、route_all failed=[]**。
- DRC 用正确口径 `getDrcResult().totalCount` = **7 条**：**1× Safe Spacing + 6× No Connection（开路）**。
- 结论：网格 A* 几何布线跑通，但**路径端点与焊盘/逃逸段未对齐** → 开路；另有 1 处间距。
- 下一步：①每条连接从**焊盘中心加 escape stub** 到网格点；②逐网络校验连通（`getNetLength`>0 且无未连接焊盘）；③用真实焊盘几何 + 8mil 间距；④再以 **DRC=0** 门禁。

## 并查集连通诊断（2026-12-07，已加 escape 段后）
- 加入焊盘逃逸段后（28 段、2 过孔），DRC 仍 **7（1 Safe Spacing + 6 No Connection）**。
- 端点并非根因（每焊盘到最近走线端点 1.9–2.0mil，均在焊盘内）。
- **并查集实测铜岛**：RC 3 个、GND 2 个、LED_A 2 个、VCC 3 个"pad-components" → `route_all` 的 MST 跨岛连接没有真正把焊盘连起来（未报 failed），这是 6 条开路的根因。另有 1 条走线压到相邻 SMD 焊盘（间距 5.98 < 6mil）。
- 下一步：**连通修复桥接**——对每个网络的多个铜岛，在硬障碍下用 A* 选择最近焊盘/端点补桥（必要时加过孔），复测直到 `getDrcResult().totalCount === 0`。

## 连通修复后仍不达标（2026-12-07）
- 加连通修复后：92 段、10 过孔，Safe Spacing 消掉，但 **No Connection 仍 6 条**。
- 以 EasyEDA **回读坐标**做并查集：焊盘仍分 2–3 个铜岛；修复加的桥线段**自身悬空**（如 GND 一条 y=-509.9 的横线两端不挨焊盘；VCC 一条 5mil 孤线）。
- 结论：自研网格布线卡在"连通性最后一公里"——桥接必须**以焊盘/已有铜为端点**并做连接图修复，工程量更大。三条路待用户定：①继续自研到 DRC=0；②接 `open-auto-router` 扩展作布线引擎；③比赛 MVP 暂不含 PCB 布线。

## 框架与铺铜修复尝试（2026-12-07，据用户截图反馈）
- 用户指出截图问题：**元件没在板框内、没有铺铜**。
- 查明：模板自带一个**带 net 的层 11 Polyline 板框**，按空 net 删除删不到 → 之前留下它且我们没重建；已改为 `getAll(undefined,11)` 全删再建**唯一**大框（边距 120 > 布线边界 100，扣住焊盘+走线）。
- 已建底层 `PCB_PrimitivePour.create('GND',2,polygon)` 铺铜 border 1 个（id 有）。
- **但**：`pcb_PrimitivePoured.getAll()` = 0，Gerber 底层 GBL 仅 1131B → **铺铜未真正填充**；DRC 反升到 **41**（疑铺铜边框/开路叠加）。截图 API `getCurrentRenderedAreaImage` 在本机不可用。
- 下一步：①找"重填铺铜"的正确方式（GUI 重建或正确 API，`PCB_PrimitivePoured` 仅 create/delete/get）；②**布局**（元件在框内散开）；③连通修复到 `getDrcResult().totalCount===0`。

## 板框 Y 轴修正 + 铺铜填充限制（2026-12-07）
- **板框"在器件下方"根因**：Polyline/Pour 矩形多边形源码用 **SVG 坐标系（Y 向下）**，`'R'` 的高度朝**负 PCB Y** 方向延伸。之前起点写 `miny` → 框落到器件下方；改为起点 **`maxy`** 后，Gerber GKO 实测 **Y -269..269 / X -60..1214**，正确包住 y≈0 的器件行。已修 `pcb_router.create_outline` 与 `layout` 的两处。
- **铺铜**：`pcb_PrimitivePour.create('GND',2,poly,EPCB_PrimitivePourFillMethod.SOLID)` 成功建**边框**，但 `Poured` 始终 0、Gerber 底层 GBL 仅 686B → **未填充**；`zoomToBoardOutline` 渲染也不触发；`PCB_PrimitivePoured.create` 为底层建图元接口，非重填；API 未暴露"重建铺铜"。=> 纯 API 无法在 4.1.126 填充铺铜，需 **GUI 重建铜皮** 或铺铜类扩展（如 open-auto-router 的 Ground pour）。

## 铺铜自动化突破（2026-12-07，已实跑）
- 读 `open-auto-router` 源码 `src/eda/pour.ts` 发现关键：`PCB_PrimitivePour.create(...)` 后必须调用 **`pour.rebuildCopperRegion()`** 才真正填充。
- 实测 `WishEDA_lay`：`rebuilt: true`；`Poured` 0→**1**；Gerber 底层 GBL **686B→3021B**。
- 已封装 `eda/pour.py: create_gnd_pour()`（含 delete/建框/SOLID/rebuild/save），并接入 `route_grid` 布线末尾自动铺铜。=> **铺铜全自动，无需 GUI**，符合"人只负责派发/核验"。

## 全自动链路 DRC=0 里程碑（2026-12-07，g34）
- 全新工程全自动：导入 → 自动布局（移件）→ **鼠线重算** → 网格 A* 布线 → DRC 修复环 → 过孔-走线间距挪位 → GND 铺铜 → 门禁。
- 真机 `WishEDA_g34`：**DRC total=0 / state=passed**（独立双复查确认）；`hole_audit` 0 违规（min_gap 38mil）；Gerber 21,308B、STEP 5,471,579B 导出。
- 关键修复：①移件后必须 `startCalculatingRatline`，否则 DRC 首读假报开路；②已有过孔障碍半径用真实 12mil；③画线前按真实规则把过孔推离异网走线并同步线段端点；④DRC 门禁先重算鼠线、再稳定重读。
- 107 单测通过。
