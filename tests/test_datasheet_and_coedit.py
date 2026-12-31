"""Unit tests for Datasheet-grounded compliance checker and natural-language co-edit planner."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from schemdts.agent import LlmConfig
from schemdts.co_edit import plan_co_edit_operations
from schemdts.datasheet_checker import (
    audit_component_with_datasheet,
    extract_datasheet_spec,
    format_datasheet_audit_markdown,
)
from schemdts.eprj3_parser import parse_eprj3_project
from schemdts.ir import build_hardware_ir
from schemdts.mcp_server import handle_jsonrpc_request

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
CASE2_DIR = BENCHMARKS / "case2_buggy_bringup_board"
CASE5_DIR = BENCHMARKS / "case5_complex_multipage_board"
DS_DIR = BENCHMARKS / "datasheets"


class DatasheetCheckerTests(unittest.TestCase):
    def test_es8311_audit_on_case5_extracts_address_and_detects_missing_avdd_decap(self) -> None:
        proj = parse_eprj3_project(CASE5_DIR)
        ir = build_hardware_ir(proj)
        report = audit_component_with_datasheet(
            proj, ir, DS_DIR / "ES8311_datasheet_excerpt.md"
        )
        self.assertEqual(report.component, "U11")
        self.assertEqual(report.inferred_i2c_address, "0x18")
        self.assertEqual(report.error_count, 0)
        # AVDD is on AVDD_3V3_AUDIO which lacks decoupling cap -> DS-DECAP-001 warning with datasheet citation
        rule_ids = {v.rule_id for v in report.violations}
        self.assertIn("DS-DECAP-001", rule_ids)
        md = format_datasheet_audit_markdown(report)
        self.assertIn("ES8311_datasheet_excerpt.md", md)
        self.assertIn("0x18", md)

    def test_gt911_audit_on_case2_catches_floating_rstb_with_citation(self) -> None:
        proj = parse_eprj3_project(CASE2_DIR)
        ir = build_hardware_ir(proj)
        report = audit_component_with_datasheet(
            proj, ir, DS_DIR / "GT911_datasheet_excerpt.md", component_designator="U2"
        )
        self.assertEqual(report.component, "U2")
        self.assertGreaterEqual(report.error_count, 1)
        rst_violations = [v for v in report.violations if "RSTB#" in v.pin_name]
        self.assertEqual(len(rst_violations), 1)
        self.assertIn("MUST", rst_violations[0].datasheet_citation)

    def test_llm_datasheet_extraction_path(self) -> None:
        cfg = LlmConfig(api_key="test", base_url="https://fake/v1", model="fake-llm")

        def fake_chat(_cfg, _msgs, _tools):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "part_number": "ES8311",
                                    "compatible": "everest,es8311",
                                    "supply_constraints": [
                                        {
                                            "pin_name": "PVDD",
                                            "min_mv": 1650,
                                            "max_mv": 3600,
                                            "typ_mv": 1800,
                                            "requires_decoupling": False,
                                            "citation": "Table 1 PVDD 1.65V-3.6V",
                                        }
                                    ],
                                    "address_rules": [
                                        {
                                            "pin_name": "CE",
                                            "level": "LOW",
                                            "address_hex": "0x18",
                                            "citation": "Section 4.1 CE=GND -> 0x18",
                                        }
                                    ],
                                    "pin_requirements": [],
                                }
                            )
                        }
                    }
                ]
            }

        spec = extract_datasheet_spec(
            DS_DIR / "ES8311_datasheet_excerpt.md", llm_config=cfg, chat_fn=fake_chat
        )
        self.assertEqual(spec.extraction_mode, "llm")
        self.assertEqual(spec.compatible, "everest,es8311")
        self.assertEqual(spec.address_rules[0].address_hex, "0x18")


class CoEditPlannerTests(unittest.TestCase):
    def test_deterministic_planner_parses_chinese_pin_move_and_rewire(self) -> None:
        proj = parse_eprj3_project(CASE5_DIR)
        ops, mode = plan_co_edit_operations(
            "把 U1 的 I2C1_SDA 从 B16 改接到 M22 修复 Pinmux 冲突",
            proj,
            llm_config=None,
        )
        self.assertEqual(mode, "deterministic")
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0].kind, "move_net_pin")
        self.assertEqual(ops[0].component, "U1")
        self.assertEqual(ops[0].from_pin, "B16")
        self.assertEqual(ops[0].to_pin, "M22")
        self.assertEqual(ops[0].net_name, "I2C1_SDA")

        ops2, _ = plan_co_edit_operations(
            "把 U8 的 pin 1 从 GND 改接到 VDD_1V8 解决地址冲突",
            proj,
            llm_config=None,
        )
        self.assertEqual(len(ops2), 1)
        self.assertEqual(ops2[0].kind, "rewire_pin_net")
        self.assertEqual(ops2[0].component, "U8")
        self.assertEqual(ops2[0].to_pin, "1")
        self.assertEqual(ops2[0].net_name, "VDD_1V8")

    def test_mcp_exposes_new_datasheet_and_co_edit_tools(self) -> None:
        resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 99, "method": "tools/list"})
        assert resp is not None
        names = {t["name"] for t in resp["result"]["tools"]}
        self.assertIn("schemdts_datasheet_audit", names)
        self.assertIn("schemdts_co_edit", names)


if __name__ == "__main__":
    unittest.main()
