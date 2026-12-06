# case03_mcu_min · 预期结果

## 输入
`spec.yaml`：STM32 类 MCU 最小系统 + I2C 温湿度传感器接口 + SWD 调试口。

## 预期产出
- `.eprj3` 工程：MCU、复位电路、8/16MHz 时钟、BOOT 配置、SWD、3.3V LDO、I2C 接口
- BOM、网表、Gerber
- 规格对照报告：最小系统要素齐备性核对

## 关键验收点
1. 复位、时钟、BOOT、SWD、电源五要素齐全
2. I2C 上拉与去耦正确
3. 3.3V 供电路径完整
4. ERC 无 ERROR

## 运行命令（目标，M2 后）
```bash
PYTHONPATH=src python -m wisheda.cli run-case cases/case03_mcu_min
```
