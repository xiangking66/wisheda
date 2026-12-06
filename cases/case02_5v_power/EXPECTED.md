# case02_5v_power · 预期结果

## 输入
`spec.yaml`：12V 输入，5V/2A 与 3.3V/0.5A 双路输出的 DC-DC 电源板。

## 预期产出
- `.eprj3` 工程：主降压（Buck）+ 第二级（LDO 或 Buck）+ 输入保护 + 输出指示
- BOM、网表、Gerber
- 规格对照报告：效率估算、热估算、输出能力核对

## 关键验收点
1. 5V/2A 与 3.3V/0.5A 输出路径完整、去耦与反馈网络正确
2. 满载效率估算 >= 85%（报告中给出依据）
3. 输入反接保护器件到位
4. ERC 无 ERROR

## 运行命令（目标，M2 后）
```bash
PYTHONPATH=src python -m wisheda.cli run-case cases/case02_5v_power
```
