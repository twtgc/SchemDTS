"""End-to-end tests for eprj3 parsing, Hardware IR extraction, and DTS generation."""

from __future__ import annotations

import unittest
from pathlib import Path

from schemdts.dts_generator import (
    generate_bringup_checklist,
    generate_dtsi,
    validate_dtsi_syntax,
)
from schemdts.eprj3_parser import parse_eprj3_project
from schemdts.ir import build_hardware_ir

CASE1_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "case1_android_sensor_board"


class Case1AndroidSensorBoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.project = parse_eprj3_project(CASE1_DIR)
        cls.ir = build_hardware_ir(cls.project)

    def test_parses_all_components_and_nets(self) -> None:
        self.assertEqual(self.project.name, "case1_android_sensor_board")
        self.assertEqual(len(self.project.components), 12)
        for des in ("U1", "U2", "U3", "U4", "U5", "U6", "U7", "R1", "R2", "R3", "R4", "J1"):
            self.assertIsNotNone(self.project.component_by_designator(des), f"Missing {des}")

        for expected_net in (
            "I2C1_SCL",
            "I2C1_SDA",
            "I2C3_SCL",
            "I2C3_SDA",
            "TP_INT",
            "TP_RST_N",
            "IMU_INT1",
            "SPI0_CLK",
            "SPI0_MOSI",
            "SPI0_MISO",
            "SPI0_CS0_N",
            "UART0_TX",
            "UART0_RX",
            "VBUS_5V",
            "VCC_3V3",
            "VDD_1V8",
            "GND",
        ):
            self.assertIn(expected_net, self.project.nets, f"Missing net {expected_net}")

    def test_identifies_rockchip_host_and_power_tree(self) -> None:
        self.assertIsNotNone(self.ir.host)
        assert self.ir.host is not None
        self.assertEqual(self.ir.host.designator, "U1")
        self.assertEqual(self.ir.host.device_title, "RV1106")
        self.assertEqual(self.ir.host.family, "rockchip")

        # Power tree: VBUS_5V -> U6 (AMS1117-3.3) -> VCC_3V3 -> U7 (ME6211C18) -> VDD_1V8
        self.assertEqual(self.ir.power_rails["VCC_3V3"].voltage_mv, 3300)
        self.assertEqual(self.ir.power_rails["VCC_3V3"].regulator_designator, "U6")
        self.assertEqual(self.ir.power_rails["VCC_3V3"].source_rail, "VBUS_5V")

        self.assertEqual(self.ir.power_rails["VDD_1V8"].voltage_mv, 1800)
        self.assertEqual(self.ir.power_rails["VDD_1V8"].regulator_designator, "U7")
        self.assertEqual(self.ir.power_rails["VDD_1V8"].source_rail, "VCC_3V3")

    def test_extracts_i2c_buses_addresses_pullups_and_gpios(self) -> None:
        buses = {b.bus_name: b for b in self.ir.i2c_buses}
        self.assertIn("i2c1", buses)
        self.assertIn("i2c3", buses)

        i2c1 = buses["i2c1"]
        self.assertEqual(i2c1.bus_voltage_mv, 1800)
        self.assertEqual(len(i2c1.scl_pullups), 1)
        self.assertEqual(len(i2c1.sda_pullups), 1)
        self.assertEqual({d.designator for d in i2c1.devices}, {"U2", "U3"})

        dev_map = {d.designator: d for d in i2c1.devices}
        gt911 = dev_map["U2"]
        self.assertEqual(gt911.compatible, "goodix,gt911")
        self.assertEqual(gt911.address_hex, "0x5d")
        gpio_roles = {g.role: g for g in gt911.gpios}
        self.assertIn("irq", gpio_roles)
        self.assertEqual(gpio_roles["irq"].gpio_label, "GPIO0_A2")
        self.assertIn("reset", gpio_roles)
        self.assertEqual(gpio_roles["reset"].gpio_label, "GPIO0_A3")
        self.assertTrue(gpio_roles["reset"].active_low)

        imu = dev_map["U3"]
        self.assertEqual(imu.compatible, "invensense,icm42688p")
        self.assertEqual(imu.address_hex, "0x68")
        self.assertEqual(imu.gpios[0].gpio_label, "GPIO0_A4")

        i2c3 = buses["i2c3"]
        self.assertEqual(i2c3.bus_voltage_mv, 3300)
        self.assertEqual(len(i2c3.devices), 1)
        self.assertEqual(i2c3.devices[0].compatible, "rohm,bh1750")
        self.assertEqual(i2c3.devices[0].address_hex, "0x23")

    def test_extracts_spi_and_uart(self) -> None:
        self.assertEqual(len(self.ir.spi_buses), 1)
        spi0 = self.ir.spi_buses[0]
        self.assertEqual(spi0.bus_name, "spi0")
        self.assertEqual(spi0.devices[0].designator, "U5")
        self.assertIn("jedec,spi-nor", spi0.devices[0].compatible)

        self.assertEqual(len(self.ir.uart_buses), 1)
        uart0 = self.ir.uart_buses[0]
        self.assertEqual(uart0.bus_name, "uart0")
        self.assertEqual(uart0.tx_net, "UART0_TX")
        self.assertEqual(uart0.rx_net, "UART0_RX")

    def test_generates_valid_dtsi_and_checklist(self) -> None:
        dtsi = generate_dtsi(self.ir)
        ok, errs = validate_dtsi_syntax(dtsi)
        self.assertTrue(ok, f"DTS syntax errors: {errs}\n{dtsi}")
        self.assertIn('compatible = "goodix,gt911";', dtsi)
        self.assertIn("reg = <0x5d>;", dtsi)
        self.assertIn("reset-gpios = <&gpio0 RK_PA3 GPIO_ACTIVE_LOW>;", dtsi)
        self.assertIn('compatible = "invensense,icm42688p";', dtsi)
        self.assertIn("reg = <0x68>;", dtsi)
        self.assertIn('compatible = "rohm,bh1750";', dtsi)
        self.assertIn("reg = <0x23>;", dtsi)
        self.assertIn("vin-supply = <&vbus_5v>;", dtsi)
        self.assertIn("vin-supply = <&vcc_3v3>;", dtsi)

        checklist = generate_bringup_checklist(self.ir)
        self.assertIn("VDD_1V8", checklist)
        self.assertIn("0x68", checklist)
        self.assertIn("GPIO0_A2", checklist)


if __name__ == "__main__":
    unittest.main()
