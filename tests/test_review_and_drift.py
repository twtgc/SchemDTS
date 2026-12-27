"""Benchmark tests for driver-grade hardware review (Case 1 & Case 2) and Pin Drift (Case 3)."""

from __future__ import annotations

import unittest
from pathlib import Path

from schemdts.drift_checker import compare_schematic_vs_dtsi, format_drift_markdown, parse_dtsi
from schemdts.eprj3_parser import parse_eprj3_project
from schemdts.ir import build_hardware_ir
from schemdts.reviewer import format_review_markdown, review_hardware

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
CASE1_DIR = BENCHMARKS / "case1_android_sensor_board"
CASE2_DIR = BENCHMARKS / "case2_buggy_bringup_board"
CASE3_DIR = BENCHMARKS / "case3_rev2_pin_drift"


class DriverReviewBenchmarkTests(unittest.TestCase):
    def test_case1_healthy_board_has_zero_errors(self) -> None:
        project = parse_eprj3_project(CASE1_DIR)
        ir = build_hardware_ir(project)
        report = review_hardware(project, ir)
        self.assertEqual(
            report.error_count,
            0,
            f"Healthy Case 1 board should have 0 errors, got:\n{format_review_markdown(report)}",
        )

    def test_case2_buggy_board_detects_all_6_injected_defects(self) -> None:
        project = parse_eprj3_project(CASE2_DIR)
        ir = build_hardware_ir(project)
        report = review_hardware(project, ir)

        rule_ids = {f.rule_id for f in report.findings}
        expected_rules = {
            "DRV-I2C-001",   # I2C1 missing pull-ups
            "DRV-I2C-002",   # I2C3 3.3V pull-up vs GT911 1.8V VDDIO mismatch
            "DRV-I2C-003",   # I2C1 duplicate address 0x68 (U3 & U8)
            "DRV-UART-001",  # UART0 TX-TX / RX-RX not crossed (U1 & U9)
            "DRV-GPIO-001",  # GT911 RSTB# floating
            "DRV-PWR-001",   # VDD_2V8 undriven rail
        }
        self.assertTrue(
            expected_rules.issubset(rule_ids),
            f"Missing expected rules: {expected_rules - rule_ids}\nGot:\n{format_review_markdown(report)}",
        )
        # Ensure automated repair actions are attached for CLI repairer
        repair_kinds = {f.repair_action.kind for f in report.findings if f.repair_action}
        self.assertIn("add_i2c_pullup", repair_kinds)
        self.assertIn("swap_uart_nets", repair_kinds)
        self.assertIn("annotate_component", repair_kinds)


class PinDriftBenchmarkTests(unittest.TestCase):
    def test_case1_against_own_dtsi_has_zero_drift(self) -> None:
        project = parse_eprj3_project(CASE1_DIR)
        ir = build_hardware_ir(project)
        v1_dts = (CASE1_DIR / "generated" / "rv1106-sensor-board.dtsi").read_text(encoding="utf-8")
        report = compare_schematic_vs_dtsi(ir, v1_dts, baseline_name="rv1106-sensor-board.dtsi")
        self.assertFalse(report.has_drift, f"Unexpected drift:\n{format_drift_markdown(report)}")

    def test_case3_rev2_detects_all_3_hardware_revision_drifts(self) -> None:
        project = parse_eprj3_project(CASE3_DIR)
        ir = build_hardware_ir(project)
        v1_dts = (CASE1_DIR / "generated" / "rv1106-sensor-board.dtsi").read_text(encoding="utf-8")

        parsed_v1 = parse_dtsi(v1_dts)
        self.assertEqual(len(parsed_v1.devices), 4)

        report = compare_schematic_vs_dtsi(ir, v1_dts, baseline_name="rv1106-sensor-board-v1.dtsi")
        self.assertTrue(report.has_drift)

        drift_pairs = {(item.kind, item.compatible) for item in report.items}
        self.assertIn(("GPIO_PIN_DRIFT", "goodix,gt911"), drift_pairs)
        self.assertIn(("I2C_ADDR_CHANGE", "invensense,icm42688p"), drift_pairs)
        self.assertIn(("BUS_MIGRATION", "rohm,bh1750"), drift_pairs)

        # Verify unified diff patch contains exact new values
        self.assertIn("RK_PA2 GPIO_ACTIVE_LOW", report.unified_patch)
        self.assertIn("reg = <0x69>;", report.unified_patch)
        md = format_drift_markdown(report)
        self.assertIn("GPIO_PIN_DRIFT", md)
        self.assertIn("BUS_MIGRATION", md)


if __name__ == "__main__":
    unittest.main()
