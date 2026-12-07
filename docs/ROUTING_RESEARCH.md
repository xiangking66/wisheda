# 布线调研汇总（开源算法 + 人类习惯）

> 2026-12-07 · 来源：内部算法调研（Freerouting / OpenAutoRouter / PathFinder 源码与文档）+ 豆包调研（人类布线/布局惯例 + 开源 555 板）。

## 结论
- 已实测：**2 层通道法在同-x 焊盘上会打结**（v1/v2 DRC 均有 2 条短路）。
- 改用 **网格 A\* 迷宫（顺序布线 + 硬障碍 + 最终 DRC 门禁）**；PathFinder 协商作为兜底。

## 算法要点（可落地）
- **Freerouting**：A\* 迷宫搜索 + 逐连接批处理 + rip-up & reroute；层方向偏好逐层交替；`strict_drc` 下违规连接整条回滚；默认 `via_costs=50`（极怕过孔）。
- **OpenAutoRouter / PathFinder**：协商拥塞，资源代价 `present=1+pf·overuse`、`history+=hinc·overuse`；网格 0.05mm、clearance 0.13mm。
- **推荐最小可行**：4 网络仅 24 种顺序 → **枚举网络顺序各跑一次硬障碍 A\***，选中 DRC 干净且评分最低者；失败再有限 rip-up / 协商。
- **评分**：`score = 总长 + 12mm×过孔数 + 0.5mm×拐弯数 + 2mm×换层次数`。

## 参数（建议默认，统一换算到 mil；1mm≈39.37mil）
| 项 | 值 |
|---|---|
| 网格间距 | 5–10 mil（细间距 2mil） |
| 信号线宽 | 10 mil（0.25mm） |
| 电源线宽 | 20 mil（0.5mm） |
| 间距 clearance | 8–10 mil（0.2–0.25mm） |
| 过孔 | 12/24 mil（电源 16/32） |
| 板边距离 | 12–20 mil（0.3–0.5mm） |
| 走线角度 | 0°/45°/90°，禁止锐角 |
| 层偏好 | Top 水平 / Bottom 垂直（逆方向 ×2） |
| 过孔代价 | 等效 8–15mm 走线 |
| 转弯代价 | ×2 单格 |
| 走廊 | 3mm → 8mm → 40mm / 全板 |

## 人类拟人规则（豆包）
- 信号 0.25mm、电源 0.5mm、间距 0.25mm、过孔 0.3/0.6mm、板边 0.5mm、45° 倒角、少过孔。
- 布局：功能分区（电源→555 定时→LED 输出）、去耦电容就近电源脚 2–3mm、接口靠边、底层整片地、丝印可读、给布线留通道。
- 原理图：信号左→右、电源符号朝上/地朝下、功能块分区、跨块用网络标号。
- 开源 555 参考：<https://www.lceda.cn/CHUWANLICHUANG/bisaitu>；<https://github.com/savob/ornaments>。

## 落地顺序
1. 纯算法核心（grid_router）：障碍膨胀、8 邻域 A\*、过孔、路径→线段、网络顺序枚举与评分（纯 Python + 单测）。
2. 接入 EasyEDA：批量画 Track/Via + 板框。
3. **硬门验收：`pcb_Drc.check` = 0 违规**，再出 Gerber/STEP。

## API 核对校正（2026-12-07 实测，务必遵守）
- **DRC 统计口径（重要）**：`pcb_Drc.check(strict,false,true)` 的顶层长度是**错误类别数**，不是违规数！真实违规用 `pcb_Drc.getDrcResult()` → `{state,totalCount,violations,failedItems}`。实测通道板"类别 2" → **真实 7 条**。`getDrcResult().violations[].minDistance/clearance` 单位是 **10mil（×10=mil）**。
- **画线** `PCB_PrimitiveLine.create(net, layer, x1,y1,x2,y2, width, lock)`：坐标/线宽=**mil**；layer 用 1=TOP、2=BOTTOM；**不能**用于板框层(11)。
- **过孔** `PCB_PrimitiveVia.create(net, x, y, holeDiameter, diameter)`：mil；**没有层范围参数**，通孔默认 TOP→BOTTOM；默认约 0.305/0.610mm（12/24mil）。
- **板框** `PCB_PrimitivePolyline.create('', 11, polygon, width, lock)`，polygon 由 `pcb_MathPolygon.createPolygon([...])` 生成；**必须闭合**，否则后端静默降级为普通 Line；source 数组为 SVG 坐标(Y 向下)，PCB 坐标拼入时注意 Y 翻转。
- **设计规则** `getCurrentRuleConfiguration().config`：`Spacing['Safe Spacing'][默认].tables[layer].content[row][col]`（下三角矩阵，`max(i,j)` 行、`min` 列）；**unit 是 mm**。默认：Track 线宽 0.254mm(10mil)、Track-Track 0.102mm(4mil)、Track-SMD 0.152mm(6mil)、hole2hole 0.3mm(12mil)。
- **hole2hole 已参数化（W014）**：孔到孔由 `agent.hole_rules` 统一生成过孔禁布区（孔半径 + 净空 + 过孔孔半径），默认 5mil、下限 5mil，可读工程规则或 `--hole-rule` 覆盖；布线内部不再写死 12mil / 11.8mil。
- `getNetRules()` 的 `Track / Safe Spacing / Via Size` 是**规则名字符串**，不是数值；`'default'`/`null` 需回查 config。
- **焊盘几何**：`getAllPrimitivesByNet` 返回序列化对象；用 `defaultPadShapeAspect`（mil，如 `['ELLIPSE',63,63]`）与 `holeAspect`；`topWidth/topHeight` 是 **10mil 内部单位**，勿直接用；`layerId=12` 为通孔焊盘（两层都算）。`primitiveTypes` 过滤参数不可靠，建议省略后按 `pcbItemPrimitiveType` 自行过滤（直线是 `'Track'` 不是 `'Line'`）。