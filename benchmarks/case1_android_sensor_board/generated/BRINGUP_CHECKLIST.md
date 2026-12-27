# Hardware Bring-up 点亮核对表 — `case1_android_sensor_board`

- **主控芯片**：`RV1106`（位号 `U1`，家族 `rockchip`，共 `73` 引脚）
- **工程规模**：1 张图页 / 12 个器件 / 17 个网络

## 1. 电源树上电核对（Power Tree）

| 电源轨 | 目标电压 | 供电来源 | 稳压器件 | 主要负载 |
| :--- | :--- | :--- | :--- | :--- |
| `VBUS_5V` | 5V | 外部供电 | 外部输入 | U6 |
| `VCC_3V3` | 3.3V | `VBUS_5V` | `U6` (AMS1117-3.3_C6186) | J1, R3, R4, U2, U4, U5, U6, U7 |
| `VDD_1V8` | 1.8V | `VCC_3V3` | `U7` (ME6211C18M5G-N) | R1, R2, U2, U3, U7 |

## 2. I2C 总线与设备探测表（`i2cdetect` 核对）

| 总线 | 总线电压 | 上拉电阻 | 位号 | 器件型号 | 7-bit 地址 | 地址依据 | Linux compatible |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `i2c1` | 1.8V | R1→VDD_1V8, R2→VDD_1V8 | `U2` | `GT911` | `0x5d` | default | `goodix,gt911` |
| `i2c1` | 1.8V | R1→VDD_1V8, R2→VDD_1V8 | `U3` | `ICM-42688-P` | `0x68` | AP_SDO/AP_AD0=GND | `invensense,icm42688p` |
| `i2c3` | 3.3V | R3→VCC_3V3, R4→VCC_3V3 | `U4` | `BH1750FVI-TR` | `0x23` | ADDR=GND | `rohm,bh1750` |

## 3. 外设中断 / 复位 / 使能 GPIO 映射表

| 外设 | 功能角色 | 网络名 | 主控焊球 | GPIO 编号 | 有效极性 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `U2` (GT911) | `irq` | `TP_INT` | `U1.N22` | `GPIO0_A2` | 高有效 (Active High) |
| `U2` (GT911) | `reset` | `TP_RST_N` | `U1.N23` | `GPIO0_A3` | 低有效 (Active Low) |
| `U3` (ICM-42688-P) | `irq` | `IMU_INT1` | `U1.N21` | `GPIO0_A4` | 高有效 (Active High) |

## 4. SPI 与 UART 接口核对

- **`spi0`**：CLK=`SPI0_CLK`, MOSI=`SPI0_MOSI`, MISO=`SPI0_MISO` → `U5` (W25Q64JVSSIQ, CS0)
- **`uart0`**：TX=`UART0_TX` (P21 (UART0_TX_M0/PWM2_M0/GPIO0_A1_d)), RX=`UART0_RX` (P22 (UART0_RX_M0/CLK_32K_IN/REF_CLK_OUT/RTC_CLK_OUT/GPIO0_A0_z)) → J1 (XH2.54-4P)
