"""Deterministic embedded & Android peripheral IC knowledge base (40+ common parts).

Covers Touch controllers, IMUs, Ambient Light / ToF sensors, Audio Codecs & PAs,
PMICs, Chargers, Fuel Gauges, USB-PD controllers, SPI Flash, EEPROMs, OLEDs,
IO Expanders, RTCs, LDO/Buck regulators (with dropout voltage), and Level Shifters.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

# 40+ common I2C peripheral ICs used across Android/Linux SBCs and MCU boards.
KNOWN_I2C_CHIPS: Dict[str, Dict[str, Any]] = {
    # --- Touch Controllers ---
    "GT911": {
        "compatible": "goodix,gt911",
        "node_prefix": "touchscreen",
        "default_addr": "0x5d",
        "alt_addr": "0x14",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "GT9271": {
        "compatible": "goodix,gt9271",
        "node_prefix": "touchscreen",
        "default_addr": "0x5d",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "FT6336": {
        "compatible": "focaltech,ft6336u",
        "node_prefix": "touchscreen",
        "default_addr": "0x38",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "FT5436": {
        "compatible": "edt,edt-ft5406",
        "node_prefix": "touchscreen",
        "default_addr": "0x38",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "CST816": {
        "compatible": "hynitron,cst816s",
        "node_prefix": "touchscreen",
        "default_addr": "0x15",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    # --- IMUs / Accelerometers / Magnetometers / Barometers ---
    "ICM-42688": {
        "compatible": "invensense,icm42688p",
        "node_prefix": "imu",
        "addr_pin_keywords": ("AD0", "SDO"),
        "addr_low": "0x68",
        "addr_high": "0x69",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 3600,
    },
    "ICM42688": {
        "compatible": "invensense,icm42688p",
        "node_prefix": "imu",
        "addr_pin_keywords": ("AD0", "SDO"),
        "addr_low": "0x68",
        "addr_high": "0x69",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 3600,
    },
    "ICM-20948": {
        "compatible": "invensense,icm20948",
        "node_prefix": "imu",
        "addr_pin_keywords": ("AD0", "SDO"),
        "addr_low": "0x68",
        "addr_high": "0x69",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 1950,
    },
    "MPU6050": {
        "compatible": "invensense,mpu6050",
        "node_prefix": "imu",
        "addr_pin_keywords": ("AD0",),
        "addr_low": "0x68",
        "addr_high": "0x69",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3460,
    },
    "MPU-6050": {
        "compatible": "invensense,mpu6050",
        "node_prefix": "imu",
        "addr_pin_keywords": ("AD0",),
        "addr_low": "0x68",
        "addr_high": "0x69",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3460,
    },
    "LSM6DS3": {
        "compatible": "st,lsm6ds3",
        "node_prefix": "imu",
        "addr_pin_keywords": ("SA0", "SDO"),
        "addr_low": "0x6a",
        "addr_high": "0x6b",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 3600,
    },
    "LSM6DSO": {
        "compatible": "st,lsm6dso",
        "node_prefix": "imu",
        "addr_pin_keywords": ("SA0", "SDO"),
        "addr_low": "0x6a",
        "addr_high": "0x6b",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 3600,
    },
    "BMI270": {
        "compatible": "bosch,bmi270",
        "node_prefix": "imu",
        "addr_pin_keywords": ("SDO",),
        "addr_low": "0x68",
        "addr_high": "0x69",
        "io_v_min_mv": 1200,
        "io_v_max_mv": 3600,
    },
    "QMI8658": {
        "compatible": "qst,qmi8658",
        "node_prefix": "imu",
        "addr_pin_keywords": ("SA0", "SDO"),
        "addr_low": "0x6b",
        "addr_high": "0x6a",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 3600,
    },
    "BMP280": {
        "compatible": "bosch,bmp280",
        "node_prefix": "pressure",
        "addr_pin_keywords": ("SDO",),
        "addr_low": "0x76",
        "addr_high": "0x77",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 3600,
    },
    "BME280": {
        "compatible": "bosch,bme280",
        "node_prefix": "pressure",
        "addr_pin_keywords": ("SDO",),
        "addr_low": "0x76",
        "addr_high": "0x77",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 3600,
    },
    "QMC5883": {
        "compatible": "qst,qmc5883l",
        "node_prefix": "magnetometer",
        "default_addr": "0x0d",
        "io_v_min_mv": 2160,
        "io_v_max_mv": 3600,
    },
    # --- Ambient Light / Proximity / ToF Sensors ---
    "BH1750": {
        "compatible": "rohm,bh1750",
        "node_prefix": "light-sensor",
        "addr_pin_keywords": ("ADDR",),
        "addr_low": "0x23",
        "addr_high": "0x5c",
        "io_v_min_mv": 2400,
        "io_v_max_mv": 3600,
    },
    "STK3311": {
        "compatible": "sensortek,stk3311",
        "node_prefix": "light-sensor",
        "default_addr": "0x48",
        "io_v_min_mv": 1700,
        "io_v_max_mv": 3600,
    },
    "AP3216": {
        "compatible": "liteon,ap3216c",
        "node_prefix": "light-sensor",
        "default_addr": "0x1e",
        "io_v_min_mv": 2400,
        "io_v_max_mv": 3600,
    },
    "LTR-553": {
        "compatible": "liteon,ltr553",
        "node_prefix": "light-sensor",
        "default_addr": "0x23",
        "io_v_min_mv": 2400,
        "io_v_max_mv": 3600,
    },
    "VEML7700": {
        "compatible": "vishay,veml7700",
        "node_prefix": "light-sensor",
        "default_addr": "0x10",
        "io_v_min_mv": 2500,
        "io_v_max_mv": 3600,
    },
    "VL53L0X": {
        "compatible": "st,vl53l0x",
        "node_prefix": "proximity",
        "default_addr": "0x29",
        "io_v_min_mv": 2600,
        "io_v_max_mv": 3500,
    },
    "VL53L1X": {
        "compatible": "st,vl53l1x",
        "node_prefix": "proximity",
        "default_addr": "0x29",
        "io_v_min_mv": 2600,
        "io_v_max_mv": 3500,
    },
    # --- Audio Codecs & Smart PAs ---
    "ES8311": {
        "compatible": "everest,es8311",
        "node_prefix": "audio-codec",
        "addr_pin_keywords": ("CE", "AD0"),
        "addr_low": "0x18",
        "addr_high": "0x19",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "ES8388": {
        "compatible": "everest,es8388",
        "node_prefix": "audio-codec",
        "addr_pin_keywords": ("AD0", "CE"),
        "addr_low": "0x10",
        "addr_high": "0x11",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "WM8960": {
        "compatible": "wlf,wm8960",
        "node_prefix": "audio-codec",
        "default_addr": "0x1a",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3600,
    },
    "AW88261": {
        "compatible": "awinic,aw88261",
        "node_prefix": "audio-amp",
        "addr_pin_keywords": ("AD0", "AD1"),
        "addr_low": "0x34",
        "addr_high": "0x35",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    # --- PMICs / Chargers / Fuel Gauges / Power Monitors / USB-PD ---
    "RK809": {
        "compatible": "rockchip,rk809",
        "node_prefix": "pmic",
        "default_addr": "0x20",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "AXP2101": {
        "compatible": "x-powers,axp2101",
        "node_prefix": "pmic",
        "default_addr": "0x34",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "BQ25895": {
        "compatible": "ti,bq25895",
        "node_prefix": "charger",
        "default_addr": "0x6a",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3600,
    },
    "CW2015": {
        "compatible": "cellwise,cw2015",
        "node_prefix": "battery",
        "default_addr": "0x62",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3600,
    },
    "MAX17048": {
        "compatible": "maxim,max17048",
        "node_prefix": "fuel-gauge",
        "default_addr": "0x36",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3600,
    },
    "INA219": {
        "compatible": "ti,ina219",
        "node_prefix": "power-monitor",
        "addr_pin_keywords": ("A0",),
        "addr_low": "0x40",
        "addr_high": "0x41",
        "io_v_min_mv": 3000,
        "io_v_max_mv": 5500,
    },
    "INA226": {
        "compatible": "ti,ina226",
        "node_prefix": "power-monitor",
        "addr_pin_keywords": ("A0",),
        "addr_low": "0x40",
        "addr_high": "0x41",
        "io_v_min_mv": 2700,
        "io_v_max_mv": 5500,
    },
    "FUSB302": {
        "compatible": "fcs,fusb302",
        "node_prefix": "typec-portc",
        "default_addr": "0x22",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3600,
    },
    # --- EEPROM / OLED / IO Expanders / RTC / Haptics ---
    "AT24C": {
        "compatible": "atmel,24c02",
        "node_prefix": "eeprom",
        "default_addr": "0x50",
        "io_v_min_mv": 1700,
        "io_v_max_mv": 5500,
    },
    "SSD1306": {
        "compatible": "solomon,ssd1306fb-i2c",
        "node_prefix": "oled",
        "addr_pin_keywords": ("SA0", "DC"),
        "addr_low": "0x3c",
        "addr_high": "0x3d",
        "io_v_min_mv": 1650,
        "io_v_max_mv": 3300,
    },
    "PCA9555": {
        "compatible": "nxp,pca9555",
        "node_prefix": "gpio-expander",
        "default_addr": "0x20",
        "io_v_min_mv": 2300,
        "io_v_max_mv": 5500,
    },
    "TCA9539": {
        "compatible": "ti,tca9539",
        "node_prefix": "gpio-expander",
        "default_addr": "0x74",
        "io_v_min_mv": 1650,
        "io_v_max_mv": 5500,
    },
    "PCF8563": {
        "compatible": "nxp,pcf8563",
        "node_prefix": "rtc",
        "default_addr": "0x51",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 5500,
    },
    "DS3231": {
        "compatible": "maxim,ds3231",
        "node_prefix": "rtc",
        "default_addr": "0x68",
        "io_v_min_mv": 2300,
        "io_v_max_mv": 5500,
    },
    "AW8624": {
        "compatible": "awinic,aw8624",
        "node_prefix": "haptics",
        "default_addr": "0x5a",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "OV5640": {
        "compatible": "ovti,ov5640",
        "node_prefix": "camera",
        "default_addr": "0x3c",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 2800,
    },
}

KNOWN_SPI_CHIPS: Dict[str, Dict[str, Any]] = {
    "W25Q64": {
        "compatible": "winbond,w25q64",
        "fallback_compatible": "jedec,spi-nor",
        "node_prefix": "flash",
        "max_freq_hz": 50000000,
    },
    "W25Q128": {
        "compatible": "winbond,w25q128",
        "fallback_compatible": "jedec,spi-nor",
        "node_prefix": "flash",
        "max_freq_hz": 50000000,
    },
    "W25Q256": {
        "compatible": "winbond,w25q256",
        "fallback_compatible": "jedec,spi-nor",
        "node_prefix": "flash",
        "max_freq_hz": 50000000,
    },
    "GD25Q128": {
        "compatible": "gigadevice,gd25q128",
        "fallback_compatible": "jedec,spi-nor",
        "node_prefix": "flash",
        "max_freq_hz": 50000000,
    },
    "ST7789": {
        "compatible": "sitronix,st7789v",
        "node_prefix": "display",
        "max_freq_hz": 40000000,
    },
    "ILI9341": {
        "compatible": "ilitek,ili9341",
        "node_prefix": "display",
        "max_freq_hz": 32000000,
    },
}

# Known voltage regulators with nominal output (mV) and minimum dropout (mV).
KNOWN_REGULATORS: Dict[str, Dict[str, int]] = {
    "AMS1117-3.3": {"vout_mv": 3300, "dropout_mv": 1100},
    "AMS1117-1.8": {"vout_mv": 1800, "dropout_mv": 1100},
    "AMS1117-2.5": {"vout_mv": 2500, "dropout_mv": 1100},
    "AMS1117-5.0": {"vout_mv": 5000, "dropout_mv": 1100},
    "ME6211C18": {"vout_mv": 1800, "dropout_mv": 200},
    "ME6211C28": {"vout_mv": 2800, "dropout_mv": 200},
    "ME6211C33": {"vout_mv": 3300, "dropout_mv": 200},
    "RT9193-18": {"vout_mv": 1800, "dropout_mv": 220},
    "RT9193-28": {"vout_mv": 2800, "dropout_mv": 220},
    "RT9193-33": {"vout_mv": 3300, "dropout_mv": 220},
    "XC6206P18": {"vout_mv": 1800, "dropout_mv": 250},
    "XC6206P33": {"vout_mv": 3300, "dropout_mv": 250},
    "SY8089": {"vout_mv": 3300, "dropout_mv": 300},
    "MP1584": {"vout_mv": 3300, "dropout_mv": 500},
}

# Known bidirectional I2C/GPIO level shifters (used to suppress false voltage mismatch).
KNOWN_LEVEL_SHIFTERS = ("TXS0102", "TXS0104", "TXS0108", "PCA9306", "TCA9406", "TXB0104", "TXB0108")

# Known ESD / TVS diode protection parts.
KNOWN_ESD_KEYWORDS = ("USBLC6", "SRV05", "ESD", "TVS", "TPD2E", "TPD4E", "PESD", "SM712", "PRTR5V")


def lookup_regulator_spec(device_title: str) -> Optional[Dict[str, int]]:
    upper = device_title.upper()
    for key, spec in KNOWN_REGULATORS.items():
        if key in upper:
            return spec
    return None
