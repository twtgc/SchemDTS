# GT911 5-Point Capacitive Touch Controller — Datasheet Reference Excerpt

- **Manufacturer**: Goodix
- **Part Number**: GT911
- **Linux Compatible**: `goodix,gt911`

## Recommended Operating Conditions

| Pin Name | Description | Min (V) | Typ (V) | Max (V) | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| VDDIO | Digital I/O Voltage Supply | 1.71 | 1.8 | 3.3 | Must match host I2C/INT/RST IO domain |
| AVDD28 | Analog Power Supply | 2.66 | 2.8 | 3.47 | Must be driven by clean 2.8V or 3.3V LDO |
| AVDD18 | Internal Analog Supply | 1.71 | 1.8 | 1.98 | 1.8V analog domain |

## I2C Slave Address Configuration

- Default 7-bit I2C address `0x5d` (selected via INT/RSTB# power-on sequence)
- Alternate 7-bit I2C address `0x14`

## Required Connections & Pin Constraints

- Pin `I2C_SCL` (Pin 20): I2C clock; MUST NOT be left floating.
- Pin `I2C_SDA` (Pin 19): I2C data; MUST NOT be left floating.
- Pin `RSTB#` (Pin 22): Active-low reset input; MUST be connected to host GPIO for power-on address strapping, MUST NOT float.
- Pin `INT` (Pin 16): Interrupt output / address strap pin; MUST be connected to host GPIO.
