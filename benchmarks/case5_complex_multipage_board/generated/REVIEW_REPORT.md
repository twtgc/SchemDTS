# SchemDTS 驱动级「防炸板」审查报告 — `case5_complex_multipage_board`

- **严重错误 (ERROR)**：`2`
- **警告 (WARNING)**：`2`
- **支持 CLI 自动修复/标注**：`2`

## 1. 🔴 [DRV-MUX-001] SoC Pinmux 复用组不匹配：`I2C1_SCL_M0` 与 `I2C1_SDA_M1` 无法组合
- **级别 / 类别**：`ERROR` / `PINMUX`
- **涉及器件**：`U1`
- **涉及网络**：`I2C1_SCL`, `I2C1_SDA`
- **证据链**：总线 `i2c1` 在主控 `U1` 上：SCL 连接至 `M23 (I2C1_SCL_M0/UART1_RTS_M0/PWM5_M0/GPIO0_A5_d)` (I2C1_SCL_M0)，SDA 连接至 `B16 (UART0_TX_M1/I2C1_SDA_M1/VO_LCDC_D17/PWM6_M1/GPIO2_B1_d)` (I2C1_SDA_M1)。Linux pinctrl 控制器不支持将同一路 I2C 拆分跨不同控制器编号或 M0/M1 复用组，打板后驱动无法初始化该总线。
- **修复建议**：将 SCL 与 SDA 调整至同一 I2C 控制器的同一复用组（例如统一使用 `I2C1_SCL_M0` 与 `I2C1_SDA_M0`）。
- **自动修复动作**：`annotate_component` — 在主控 U1 旁标注 Pinmux 复用组冲突 (I2C1_SCL_M0 vs I2C1_SDA_M1)

## 2. 🔴 [DRV-PWR-003] 稳压器 `U10` (AMS1117-3.3_C6186) 输入压差不足
- **级别 / 类别**：`ERROR` / `POWER`
- **涉及器件**：`U10`
- **涉及网络**：`VCC_3V3`, `AVDD_3V3_AUDIO`
- **证据链**：`U10` 输出 `AVDD_3V3_AUDIO` (3.3V)，最小压差 (Dropout) 为 1.1V，要求输入电压 ≥ 4.4V；但当前上游输入 `VCC_3V3` 仅为 3.3V，无法正常稳压。
- **修复建议**：将 `U10` 替换为低压差 LDO（如 ME6211 / RT9193，压差 ~0.2V），或将其输入改接至更高上游电源轨（如 `VBUS_5V`）。
- **自动修复动作**：`annotate_component` — 在稳压器 U10 旁标注压差不足风险

## 3. 🟡 [DRV-PWR-004] 电源轨 `AVDD_3V3_AUDIO` 缺少去耦电容
- **级别 / 类别**：`WARNING` / `POWER`
- **涉及器件**：`U10`, `U11`
- **涉及网络**：`AVDD_3V3_AUDIO`
- **证据链**：电源轨 `AVDD_3V3_AUDIO` 为 2 颗芯片（U10, U11）供电，但未检测到跨接至 GND 的去耦电容（如 100nF / 1uF）。
- **修复建议**：在每颗芯片的 `AVDD_3V3_AUDIO` 电源引脚附近放置 100nF (0402) 陶瓷去耦电容并就近接地。

## 4. 🟡 [DRV-USB-001] USB 差分接口 `usb` 缺少 ESD / TVS 静电保护器件
- **级别 / 类别**：`WARNING` / `ESD`
- **涉及器件**：无
- **涉及网络**：`USB_DP`, `USB_DM`
- **证据链**：检测到差分信号 `USB_DP` / `USB_DM`，但未发现并联的 ESD/TVS 保护芯片（如 USBLC6-2SC6 / SRV05-4）。
- **修复建议**：在 `USB_DP` 与 `USB_DM` 靠近连接器端增加低结电容（<1pF）ESD 保护器件。
