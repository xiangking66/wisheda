# case01_555_breath · 预期结果

## 输入
`spec.yaml`：锂电池供电、Type-C 充电的 555 呼吸灯板。

## 预期产出
- 一个可被嘉立创EDA专业版打开的 `.eprj3` 工程，含：
  - 555 定时器 + RC 网络 + LED 驱动
  - Type-C 接口 + 锂电充电管理（充电/充满指示）
  - 电源开关与必要的去耦
- 导出的 `BOM`（器件、型号、数量、参考价）、`网表`、`Gerber` zip
- 一份规格对照报告（实际实现的指标 vs `spec.yaml`）

## 关键验收点
1. 工程能在嘉立创EDA打开，ERC 无 ERROR（警告可接受并列出）
2. LED 呼吸周期约 2 秒（由 RC 参数推导，报告中给出计算）
3. 充电输入、电池、负载三条电源路径连通
4. BOM 成本满足 <= 15 元约束（不含电池）

## 运行命令（目标，M2 后可用）
```bash
PYTHONPATH=src python -m wisheda.cli run-case cases/case01_555_breath
```

> M0/M1 阶段此命令尚为占位；当前可先用 `wisheda cases` 确认案例存在。
