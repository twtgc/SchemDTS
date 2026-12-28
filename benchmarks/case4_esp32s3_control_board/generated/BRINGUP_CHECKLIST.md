# Hardware Bring-up 点亮核对表 — `case4_esp32s3_control_board`

- **主控芯片**：`ESP32-S3-WROOM-1`（位号 `U1`，家族 `esp32`，共 `41` 引脚）
- **工程规模**：1 张图页 / 8 个器件 / 12 个网络

## 1. 电源树上电核对（Power Tree）

| 电源轨 | 目标电压 | 供电来源 | 稳压器件 | 主要负载 |
| :--- | :--- | :--- | :--- | :--- |
| `VBUS_5V` | 5V | 外部供电 | 外部输入 | U6 |
| `VCC_3V3` | 3.3V | `VBUS_5V` | `U6` (AMS1117-3.3_C6186) | R1, R2, U1, U2, U3, U4, U5, U6 |

## 2. I2C 总线与设备探测表（`i2cdetect` 核对）

| 总线 | 总线电压 | 上拉电阻 | 位号 | 器件型号 | 7-bit 地址 | 地址依据 | Linux compatible |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `i2c0` | 3.3V | R1→VCC_3V3, R2→VCC_3V3 | `U2` | `ICM-42688-P` | `0x69` | AP_SDO/AP_AD0=VCC_3V3 | `invensense,icm42688p` |
| `i2c0` | 3.3V | R1→VCC_3V3, R2→VCC_3V3 | `U3` | `BH1750FVI-TR` | `0x23` | ADDR=GND | `rohm,bh1750` |

## 3. 外设中断 / 复位 / 使能 GPIO 映射表

| 外设 | 功能角色 | 网络名 | 主控焊球 | GPIO 编号 | 有效极性 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `U2` (ICM-42688-P) | `irq` | `IMU_INT1` | `U1.4` | `GPIO4` | 高有效 (Active High) |

## 4. SPI 与 UART 接口核对

- **`spi2`**：CLK=`SPI2_CLK`, MOSI=`SPI2_MOSI`, MISO=`SPI2_MISO` → `U4` (W25Q64JVSSIQ, CS0)
- **`uart0`**：TX=`UART0_TX` (37 (TXD0)), RX=`UART0_RX` (36 (RXD0)) → U5 (CH340C)
