# W014：5mil 孔到孔（Hole-Hole）净空下的自动布线

## 背景：为什么 12mil 规则在真机上总差一点

- 客户端 **嘉立创EDA专业版 4.1.126**，走内置 Source API（`lceda-pro invoke`）自研布线。
- 工程默认 `Safe Spacing` 的 **hole2hole = 0.3mm（12mil）**；实测板上 THT 孔（39.37mil/1.0mm）
  与 12mil 过孔最近只有 **11.8mil**，差 0.2mil 就整板报错——这不是布线算法画错，而是**规则值写死在 12mil**。
- THT 孔 39.37mil（1.0mm）、焊盘 70.87mil（1.8mm），环宽仅 15.3mil；密集排布时铜占满通道，走线只能绕远或压间距。

结论：
1. 孔到孔必须是**参数**，不是常量；
2. 过孔落点必须是**禁布区**（孔半径 + 净空 + 过孔孔半径），不能只在 DRC 事后补救；
3. 净空需要"可收可放"：规则 12mil → 实际 11.8mil 时自动收到 11.8，**下限 5mil**；
4. 单位只在入口换算一次（mil/mm），内部不再混用。

## 实现

### 1. 纯逻辑：`src/wisheda/agent/hole_rules.py`

| 函数 | 作用 |
|---|---|
| `to_mil` / `to_mm` / `parse_length` | mil ↔ mm ↔ um ↔ in 统一换算，支持 `"5mil"`、`"0.127mm"` |
| `hole_radius` / `pad_hole_radius` | 解析 `["ROUND",12]`、`["SLOT",w,h]`、`hole_r`；SMD 焊盘返回 0 |
| `build_via_keepouts` | 过孔禁布圆：`r = 焊盘孔半径 + hole_clearance + 过孔孔半径` |
| `audit_holes` | 焊盘孔 / 过孔孔两两审计，给出实际孔距、缺口与坐标 |
| `relief_clearance` | 自适应净空：不低于 5mil 地板；低于地板判 `feasible=false` |
| `pad_relief_plan` | THT 焊盘缩环宽到 6mil 的"让位"方案（只计算，不改工程） |
| `parse_hole_rule` | 容错读取 `getCurrentRuleConfiguration().config` 中的 hole2hole（单位 mm） |

工艺档：`CLEARANCE_CLASSES = {"fine": 0.2mm(7.87mil), "standard": 0.4mm(15.75mil)}`。

### 2. 网格 A*：`src/wisheda/agent/grid_router.py`

`GridSpec` 新增：

```python
hole_clearance: float = 5.0   # 孔到孔净空（mil）
via_hole: float = 12.0        # 过孔孔径（mil）
hole_keepout: bool = True     # 是否由焊盘孔自动生成禁布区
via_keepouts: tuple = ()      # 额外显式禁布圆（如 NC/悬空焊盘的孔）
```

`build_blocked` 把"焊盘孔自动禁布区 ∪ 显式 via_keepouts"栅格化为 `via_blocked`；
`astar` 的换层分支已经在落点处检查该集合，因此**过孔不会落在孔距不达标的格点**。

### 3. 接入 EasyEDA：`src/wisheda/eda/route_grid.py`

- `fetch_pads` 增加 `holeAspect/hole` 与 `hole_r`（缺孔信息时按 THT 39.37mil 兜底）；NC/悬空焊盘同样带孔信息。
- `route_and_apply(..., unit="mil", hole_clearance=11.8, via_hole=12.0, pad_relief=False)`：
  1. `unit="mm"` 时全部长度在入口换算；
  2. 先用 `audit_holes` 量板上真实最小孔距，`relief_clearance` 自动收紧规则值（默认上限取实测 11.8mil，下限 5mil）；
  3. 把净空灌进 `GridSpec`，孤立焊盘的孔并入 `via_keepouts`；
  4. 布线后对**成品过孔**再审计一次，返回 `hole_policy` / `hole_audit`；
  5. 过孔挪位、桥接修复都读 `spec.hole_clearance`（不再有硬编码 11.8）。
- `pad_relief=True` 额外返回缩环宽方案（`pad_relief`），不擅自改工程。

### 4. 过孔挪位修复

`conn_repair._nudge_bridge_vias` 原来只沿单一方向试挪，焊盘 escape stub 会被跳过，过孔永远挪不动。
现改为"所有相接端点一起移动 + 沿走线与 8 方向按步长搜索"，保证挪位后铜仍连通、且孔距达标。

## 关键数字（mil / mm 对照）

| 项 | mil | mm |
|---|---|---|
| 孔到孔（目标下限） | 5 | 0.127 |
| 孔到孔（本板实测） | 11.8 | 0.300 |
| 工程默认 hole2hole | 12 | 0.305 |
| 过孔孔 / 盘 | 12 / 24 | 0.305 / 0.610 |
| THT 孔 / 盘 | 39.37 / 70.87 | 1.000 / 1.800 |
| 最小环宽 | 6 | 0.152 |
| 细间距档 | 7.87 | 0.200 |
| 常规档 | 15.75 | 0.400 |

## 运行

```powershell
# 离线演示（无需 EDA，默认）
$env:PYTHONPATH='src'; python scripts/w014_hole_spacing.py

# 真机：读规则 → 审计 → 布线（--hole-rule 控制 5/11.8mil）→ DRC 门禁
$env:PYTHONPATH='src'; python scripts/w014_hole_spacing.py --live

# 只审计现有板，不动铜
$env:PYTHONPATH='src'; python scripts/w014_hole_spacing.py --live --audit-only

# 覆盖规则值（工程规则没改也能先验证算法）
$env:PYTHONPATH='src'; python scripts/w014_hole_spacing.py --live --hole-rule 0.127mm
```

离线报告写 `exports/w014_hole_demo.json`，真机报告写 `exports/w014_hole_live.json`。

## 验收（2026-12-07 实跑）

```
python -m unittest discover -s tests   # 107 tests OK
python scripts/w014_hole_spacing.py    # exit 0
```

离线演示结果：

| 场景 | 12mil 规则 | 5mil 规则 |
|---|---|---|
| 11.8mil 孔距（THT 孔 ↔ 过孔） | 1 条违规（缺 0.2mil） | 0 条 |
| 过孔禁布半径（39.37mil 孔 / 70.87mil 盘） | 37.685mil | 30.685mil |
| 引出段过孔挪位 | 37.485 → 40.485mil | 不动 |
| 3 网络布线（含换层） | 1 过孔，最小孔距 20.63mil | 1 过孔，最小孔距 10.63mil |

## API 事实与限制（4.1.126 实测/沿用）

- `getCurrentRuleConfiguration().config` 的 `Spacing['Safe Spacing']` **单位是 mm**；
  `getDrcResult().violations[].minDistance/clearance` 是 **10mil 内部单位**（×10 = mil）。
- 本仓库目前只**读**规则；未找到写入工程规则的稳定 API。要真正把工程规则改成 5mil，
  请在 GUI「设计规则 → 安全间距 → 孔到孔」改，或先用 `--hole-rule` 验证算法。
- 通孔焊盘缩径（70.87 → 51.37mil）在 API 侧没有稳定的 resize 入口；`pad_relief` 只给方案，
  实际落地改封装或在 GUI 里改。**不要**只把布线器的障碍半径改小——那会让 DRC 继续按真实铜报错。
- 5mil 孔距属于偏紧档，量产前按目标板厂工艺确认；本项目的 5mil 是"算法可配置下限"，不是默认推荐。

## 文件

- `src/wisheda/agent/hole_rules.py`（新增，纯逻辑）
- `src/wisheda/agent/grid_router.py`（GridSpec + 自动禁布区）
- `src/wisheda/eda/route_grid.py`（单位 / 净空 / 审计 / 让位）
- `src/wisheda/eda/conn_repair.py`（去掉 11.8 魔法数 + 挪位方向修复）
- `scripts/w014_hole_spacing.py`（离线演示 + 真机）
- `tests/test_hole_rules.py`、`tests/test_conn_repair.py`（新增用例）
