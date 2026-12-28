#!/usr/bin/env python3
"""Build Case 4 benchmark eprj3 project: ESP32-S3 General Embedded Sensor Control Board.

Demonstrates cross-architecture generalization beyond Rockchip Linux SoCs:
- U1: ESP32-S3-WROOM-1 (MCU Host)
- U2: ICM-42688-P (I2C0 @ 3.3V, AD0=VCC_3V3 -> 0x69, INT1 -> IO4)
- U3: BH1750FVI-TR (I2C0 @ 3.3V, ADDR=GND -> 0x23)
- U4: W25Q64JVSSIQ (SPI2 NOR Flash @ 3.3V)
- U5: CH340C (UART0 USB-Serial bridge, properly crossed TX<->RX)
- U6: AMS1117-3.3_C6186 (VBUS_5V -> VCC_3V3)
- R1, R2: 4.7k I2C0 pull-ups to VCC_3V3
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_case2_and_case3_benchmarks import build_project  # noqa: E402
from schemdts.eda_client import EdaClient  # noqa: E402

CASE4_DIR = ROOT / "benchmarks" / "case4_esp32s3_control_board"

CASE4_SPECS: List[Dict[str, Any]] = [
    {
        "designator": "U1",
        "device": "ESP32-S3-WROOM-1",
        "x": 400,
        "y": 900,
        "pins": {
            "2": "VCC_3V3",
            "3": "VCC_3V3",   # EN pulled high
            "1": "GND",
            "40": "GND",
            # I2C0 (default ESP32-S3 IO8/IO9)
            "12": "I2C0_SDA",
            "17": "I2C0_SCL",
            # IMU Interrupt
            "4": "IMU_INT1",
            # SPI2 (default FSPI IO10~13)
            "18": "SPI2_CS0_N",
            "19": "SPI2_MOSI",
            "20": "SPI2_CLK",
            "21": "SPI2_MISO",
            # UART0
            "37": "UART0_TX",
            "36": "UART0_RX",
        },
    },
    {
        "designator": "U2",
        "device": "ICM-42688-P",
        "x": 1100,
        "y": 1150,
        "pins": {
            "13": "I2C0_SCL",
            "14": "I2C0_SDA",
            "4": "IMU_INT1",
            "1": "VCC_3V3",   # AD0=HIGH -> I2C address 0x69
            "12": "VCC_3V3",  # CS=HIGH -> I2C mode
            "5": "VCC_3V3",
            "8": "VCC_3V3",
            "6": "GND",
        },
    },
    {
        "designator": "U3",
        "device": "BH1750FVI-TR",
        "x": 1100,
        "y": 850,
        "pins": {
            "6": "I2C0_SCL",
            "4": "I2C0_SDA",
            "2": "GND",       # ADDR=GND -> I2C address 0x23
            "1": "VCC_3V3",
            "3": "GND",
        },
    },
    {
        "designator": "U4",
        "device": "W25Q64JVSSIQ",
        "x": 1100,
        "y": 550,
        "pins": {
            "1": "SPI2_CS0_N",
            "6": "SPI2_CLK",
            "5": "SPI2_MOSI",
            "2": "SPI2_MISO",
            "3": "VCC_3V3",
            "7": "VCC_3V3",
            "8": "VCC_3V3",
            "4": "GND",
        },
    },
    {
        # Properly crossed UART0: ESP32 TXD0 -> CH340C RXD, ESP32 RXD0 -> CH340C TXD
        "designator": "U5",
        "device": "CH340C",
        "x": 1600,
        "y": 550,
        "pinsByName": {
            "RXD": "UART0_TX",
            "TXD": "UART0_RX",
            "VCC": "VCC_3V3",
            "GND": "GND",
        },
    },
    {
        "designator": "U6",
        "device": "AMS1117-3.3_C6186",
        "x": 1600,
        "y": 1150,
        "pins": {"3": "VBUS_5V", "2": "VCC_3V3", "1": "GND"},
    },
    {
        "designator": "R1",
        "device": "0402WGF4701TCE",
        "x": 1600,
        "y": 900,
        "pins": {"1": "VCC_3V3", "2": "I2C0_SCL"},
    },
    {
        "designator": "R2",
        "device": "0402WGF4701TCE",
        "x": 1600,
        "y": 800,
        "pins": {"1": "VCC_3V3", "2": "I2C0_SDA"},
    },
]


def main() -> int:
    client = EdaClient()
    build_project(client, CASE4_DIR, "case4_esp32s3_control_board", CASE4_SPECS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
