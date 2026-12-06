# WishEDA · 许愿式硬件开发 Agent

> 用一句产品构想，端到端生成**可编辑**的原理图、BOM 与制造文件，并支持**增量改版**与**闭环复验**。
>
> 参赛：嘉立创EDA「AI 驱动硬件开发工具生态热身赛」 — **AI Agent 赛道**
> 统一参赛话题：`#嘉立创EDA AI生态热身赛`

---

## 这是什么

WishEDA 是一个面向硬件**方案设计前端**的 AI Agent：用户用自然语言描述一个产品构想，它自动完成需求拆解、器件选型、原理图生成、BOM/网表/制造文件导出；当需求变更时，在原工程上做差异化改版，锁定已确认的设计约束，并自动重跑电气规则（ERC）与可制造性（DFM）检查、复算受影响的关键指标。

底座是**嘉立创EDA专业版内置 CLI（`lceda-pro`）** 与 **`.eprj3` 工程文件**。通过 CLI 的 `invoke` 调用 **Source API** 直接读写工程原理图数据，产物是原生 `.eprj3` 工程，可被嘉立创EDA直接打开与继续编辑。

**差异点**：不做"从零生成一次性 demo"，而是「可编辑 + 可增量改版 + 约束保留 + 闭环复验」的工程化闭环，直接对应真实工程里最耗时的**改版与复验**环节。

## 目标用户与产品形态

- **目标用户**：零基础硬件小白 / 大众——不懂电子、不会 PCB 的人也能画板子。
- **产品形态**：嘉立创EDA 专业版**内置 AI 助手面板**（自然语言对话）；底层由 Agent 能力层 + EDA 驱动层（CLI/MCP）支撑。
- **两条主线**：①**无痛画板**（说需求 → 原理图 → PCB 布局/布线 → 制造文件）；②**已有板体检**（导入 `.eprj3` → ERC/DRC → 白话报告 + 建议/确认修复）。
- **交付产物**：`.eprj3` 工程 + BOM + **Gerber/STEP**；**制造环节只导出 Gerber，用户自行去嘉立创下单**（不接自动下单）。
- 详见 [docs/PRODUCT_FORM.md](docs/PRODUCT_FORM.md)。

## 核心能力（目标）

- 需求 → 功能指标 / 接口 / 供电 / 成本与结构约束的自动拆解
- 器件选型与方案生成
- 生成**可编辑原理图**（`.eprj3`），导出 BOM、网表、Gerber、STEP
- **增量改版**：需求追加/变更后在原工程精准修改，锁定已确认约束
- **闭环复验**：ERC + 基础 DFM + 受影响指标复算，输出差异报告
- **多模型兼容**：同一作品接入多家大模型，在同一组测试用例下逐一验证

## 目录结构

```text
wisheda/
├── README.md                 # 本文件（含参赛话题）
├── LICENSE                   # MIT
├── pyproject.toml            # Python 包定义（核心零依赖，仅用标准库）
├── docs/
│   ├── 立项.md               # 立项四问正式答案
│   ├── 目标验收表.md         # 目标验收表（能力 → 验收标准 → 验证方式）
│   ├── ARCHITECTURE.md       # 架构与数据流
│   ├── ROADMAP.md            # 里程碑与时间线
│   └── COMPETITION.md        # 赛事规则摘要
├── src/wisheda/
│   ├── cli.py                # 命令行入口（detect / doctor / mode / cases ...）
│   ├── config.py             # 路径与运行配置
│   ├── eda/                  # 嘉立创EDA CLI 封装
│   │   ├── client.py         #   子进程调用 + JSON envelope 解析
│   │   ├── session.py        #   会话管理（open / list / close）
│   │   ├── schematic.py      #   Source API 读写原理图（骨架）
│   │   └── export.py         #   导出 BOM / 网表 / Gerber / STEP
│   ├── agent/                # Agent 核心
│   │   ├── spec.py           #   需求 → 设计规格（数据模型）
│   │   ├── selection.py      #   器件选型
│   │   ├── generator.py      #   原理图生成（规格 → Source API 写入）
│   │   └── revision.py       #   增量改版 + 约束锁定
│   ├── verify/               # 闭环复验
│   │   ├── erc.py            #   电气规则检查
│   │   └── dfm.py            #   可制造性检查
│   └── models/               # 多厂商模型适配
├── skills/wisheda/SKILL.md   # Agent Skill 描述（供 Claude Code 等宿主调用）
├── mcp_server/server.py      # MCP 服务（把原子能力暴露为工具）
├── cases/                    # 可运行验证案例（目标 ≥3 个）
│   ├── case01_555_breath/    #   锂电池供电 555 呼吸灯板（Type-C 充电）
│   ├── case02_5v_power/      #   DC-DC 电源板
│   └── case03_mcu_min/       #   MCU 最小系统 + 传感器接口
├── tests/                    # 单元测试与冒烟测试
└── scripts/                  # 环境自检等辅助脚本
```

## 快速开始

前置：安装**嘉立创EDA专业版桌面客户端 v4.1.70+**（CLI 随客户端提供），并确保 `lceda-pro` 在 PATH 上或可被检测到。

```bash
# 1) 环境自检：检测客户端、版本、CLI 是否可用
PYTHONPATH=src python -m wisheda.cli detect

# 2) 探测运行中的编辑器桥接（需要客户端已打开）
PYTHONPATH=src python -m wisheda.cli doctor

# 3) 查看可用验证案例
PYTHONPATH=src python -m wisheda.cli cases

# 4) 运行单元测试
PYTHONPATH=src python -m unittest discover -s tests -v
```

安装为可执行入口（可选）：

```bash
pip install -e .
wisheda detect
```

## 验证案例

仓库提供至少 3 个可运行案例，`cases/<case>/` 内含 `spec.yaml`（输入需求）与 `EXPECTED.md`（预期结果与运行命令）。详见 [cases](cases)。

| 案例 | 描述 | 复杂度 |
|---|---|---|
| case01_555_breath | 锂电池供电、Type-C 充电的 555 呼吸灯板（官方示例） | 入门 |
| case02_5v_power | DC-DC 降压电源板（5V/3.3V 输出） | 中等 |
| case03_mcu_min | MCU 最小系统 + 传感器接口板 | 中等 |

## 架构

```text
 自然语言需求
      │
      ▼
 [agent.spec] ──► 设计规格(Spec) ──► [agent.selection] ──► 器件清单(BOM)
      │                                                        │
      ▼                                                        ▼
 [agent.generator] ──► eda.schematic (Source API) ──► .eprj3 工程
      │                                   │
      ▼                                   ▼
 [agent.revision] ──► 差异改版 + 约束锁定   [eda.export] ──► BOM/网表/Gerber/STEP
      │
      ▼
 [verify.erc / verify.dfm] ──► 复验报告（闭环）
```

细节见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 开发状态

> 当前为**项目框架（M0）**阶段：仓库骨架、CLI 封装与文档已就位，Agent 核心能力逐步实现。
> 里程碑与时间线见 [docs/ROADMAP.md](docs/ROADMAP.md)，验收口径见 [docs/目标验收表.md](docs/目标验收表.md)。

## 合规与提交

- 本项目为赛事期间新立项、新建 GitHub 公开仓库，保留从立项起的连续开发记录。
- README 与演示视频均保留统一话题 `#嘉立创EDA AI生态热身赛`。
- 提供中文 README、目标验收表、可运行测试案例与演示视频。

## License

MIT，见 [LICENSE](LICENSE)。
