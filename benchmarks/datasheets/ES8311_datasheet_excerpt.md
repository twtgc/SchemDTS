# ES8311 Low-Power Mono Audio Codec — Datasheet Reference Excerpt

- **Manufacturer**: Everest Semiconductor
- **Part Number**: ES8311
- **Linux Compatible**: `everest,es8311`

## Recommended Operating Conditions

| Pin Name | Description | Min (V) | Typ (V) | Max (V) | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| PVDD | Digital I/O Power Supply | 1.65 | 1.8 | 3.6 | Must match host I2C logic level |
| DVDD | Digital Core Power Supply | 1.65 | 1.8 | 3.6 | Place 100nF decoupling cap close to pin |
| AVDD | Analog Power Supply | 2.7 | 3.3 | 3.6 | Requires low-noise 3.3V rail with 100nF + 1uF decoupling |

## I2C Slave Address Configuration

- Pin `CE` = `GND` (LOW) -> 7-bit I2C address `0x18`
- Pin `CE` = `VDD` (HIGH) -> 7-bit I2C address `0x19`

## Required Connections & Pin Constraints

- Pin `CCLK` (Pin 1): I2C serial clock input; MUST NOT be left floating.
- Pin `CDATA` (Pin 19): I2C serial data bidirectional; MUST NOT be left floating.
- Pin `CE` (Pin 20): I2C chip address select; MUST be tied to GND or PVDD, MUST NOT float.
- Pin `AVDD` (Pin 11): Analog power supply; MUST have a local decoupling capacitor to GND.
