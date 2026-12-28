"""Tests for Case 5 multi-page industrial board, series 0R/22R pass-through,
non-standard net discovery, Pinmux M0/M1 conflict, LDO dropout, and ADB bring-up script.
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from schemdts.bringup_script import generate_adb_bringup_script
from schemdts.dts_generator import generate_dtsi, validate_dtsi_syntax
from schemdts.eprj3_parser import parse_eprj3_project
from schemdts.ir import build_hardware_ir
from schemdts.reviewer import format_review_markdown, review_hardware

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
CASE1_DIR = BENCHMARKS / "case1_android_sensor_board"
CASE5_DIR = BENCHMARKS / "case5_complex_multipage_board"


class Case5ComplexMultiPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.project = parse_eprj3_project(CASE5_DIR)
        cls.ir = build_hardware_ir(cls.project)
        cls.report = review_hardware(cls.project, cls.ir)

    def test_parses_both_schematic_sheets_and_series_bridges(self) -> None:
        self.assertEqual(len(self.project.sheets), 2)
        self.assertIn("P1_Host_Power", self.project.sheets)
        self.assertIn("P2_Sensors_Audio", self.project.sheets)
        self.assertEqual(len(self.project.components), 18)

        # Series pass-through resistors R10 (0R) and R11 (22R) must be bridged
        bridges_blob = " ".join(self.ir.series_bridges)
        self.assertIn("R10", bridges_blob)
        self.assertIn("R11", bridges_blob)

    def test_discovers_es8311_across_sheets_via_custom_net_names_and_series_resistors(self) -> None:
        buses = {b.bus_name: b for b in self.ir.i2c_buses}
        self.assertIn("i2c3", buses, f"Expected pin-semantic discovery of i2c3, got {list(buses)}")

        i2c3 = buses["i2c3"]
        self.assertEqual(i2c3.scl_net, "AUDIO_CTRL_CLK")
        self.assertEqual(i2c3.sda_net, "AUDIO_CTRL_DAT")
        self.assertEqual(i2c3.bus_voltage_mv, 1800)  # Pull-ups R12/R13 on downstream Page 2 side!
        self.assertEqual(len(i2c3.devices), 1)

        codec = i2c3.devices[0]
        self.assertEqual(codec.designator, "U11")
        self.assertEqual(codec.compatible, "everest,es8311")
        self.assertEqual(codec.address_hex, "0x18")
        self.assertTrue(len(i2c3.series_passives) >= 2)

        dts = generate_dtsi(self.ir)
        ok, errs = validate_dtsi_syntax(dts)
        self.assertTrue(ok, f"DTS errors: {errs}")
        self.assertIn('compatible = "everest,es8311";', dts)
        self.assertIn("reg = <0x18>;", dts)

    def test_detects_pinmux_m0_m1_conflict_ldo_dropout_and_usb_esd(self) -> None:
        rule_ids = {f.rule_id for f in self.report.findings}
        self.assertIn(
            "DRV-MUX-001",
            rule_ids,
            f"Expected Pinmux M0/M1 conflict, got:\n{format_review_markdown(self.report)}",
        )
        self.assertIn(
            "DRV-PWR-003",
            rule_ids,
            f"Expected LDO dropout violation on U10, got:\n{format_review_markdown(self.report)}",
        )
        self.assertIn(
            "DRV-USB-001",
            rule_ids,
            f"Expected USB missing ESD warning, got:\n{format_review_markdown(self.report)}",
        )

        # Decoupling caps C1/C2/C3 cover VCC_3V3, VDD_1V8, VBUS_5V -> no decoupling warning on VCC_3V3/VDD_1V8
        decoupling_nets = {
            net
            for f in self.report.findings
            if f.rule_id == "DRV-PWR-004"
            for net in f.nets
        }
        self.assertNotIn("VCC_3V3", decoupling_nets)
        self.assertNotIn("VDD_1V8", decoupling_nets)
        # AVDD_3V3_AUDIO has no decoupling cap -> should be warned
        self.assertIn("AVDD_3V3_AUDIO", decoupling_nets)


class AdbBringupScriptTests(unittest.TestCase):
    def test_generates_posix_valid_adb_bringup_script(self) -> None:
        proj = parse_eprj3_project(CASE1_DIR)
        ir = build_hardware_ir(proj)
        script = generate_adb_bringup_script(ir)

        self.assertIn('check_regulator "vdd_1v8" "1800000"', script)
        self.assertIn('check_i2c_device "1" "5d" "U2 GT911" "goodix,gt911"', script)
        self.assertIn('check_i2c_device "1" "68" "U3 ICM-42688-P" "invensense,icm42688p"', script)
        self.assertIn('check_i2c_device "3" "23" "U4 BH1750FVI-TR" "rohm,bh1750"', script)
        self.assertIn('check_irq_hint "gt911"', script)

        # Verify POSIX /bin/sh syntax with `sh -n`
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=True) as tmp:
            tmp.write(script)
            tmp.flush()
            proc = subprocess.run(["/bin/sh", "-n", tmp.name], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"POSIX sh syntax error: {proc.stderr}")


if __name__ == "__main__":
    unittest.main()
