"""Unit tests for the LLM Agent orchestration layer and repairer planning logic."""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from schemdts.agent import LlmConfig, SchemDtsAgent
from schemdts.eprj3_parser import parse_eprj3_project
from schemdts.ir import build_hardware_ir
from schemdts.repairer import _next_resistor_designators
from schemdts.reviewer import review_hardware

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
CASE1_DIR = BENCHMARKS / "case1_android_sensor_board"
CASE2_REPAIRED_DIR = BENCHMARKS / "case2_buggy_bringup_board_repaired"
CASE3_DIR = BENCHMARKS / "case3_rev2_pin_drift"


class RepairHelperTests(unittest.TestCase):
    def test_next_resistor_designators_avoids_collisions(self) -> None:
        existing = {"U1", "R1", "R3", "R4"}
        allocated = _next_resistor_designators(existing, 2)
        self.assertEqual(allocated, ["R5", "R6"])

    def test_repaired_case2_project_clears_pullup_and_uart_errors(self) -> None:
        proj = parse_eprj3_project(CASE2_REPAIRED_DIR)
        # Newly placed pull-up resistors R5 & R6 exist on disk
        self.assertIsNotNone(proj.component_by_designator("R5"))
        self.assertIsNotNone(proj.component_by_designator("R6"))
        ir = build_hardware_ir(proj)
        report = review_hardware(proj, ir)
        remaining_rules = {f.rule_id for f in report.findings}
        self.assertNotIn("DRV-I2C-001", remaining_rules)
        self.assertNotIn("DRV-UART-001", remaining_rules)
        self.assertEqual(report.error_count, 4)


class AgentLayerTests(unittest.TestCase):
    def test_deterministic_fallback_runs_without_api_key(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            agent = SchemDtsAgent(llm_config=None)
            res = agent.run(
                "对比改版差异并生成最新 dtsi",
                project_path=str(CASE3_DIR),
                baseline_dts=str(CASE1_DIR / "generated" / "rv1106-sensor-board.dtsi"),
            )
        self.assertEqual(res.mode, "deterministic_fallback")
        tools_used = [t["tool"] for t in res.tool_calls]
        self.assertIn("review_project", tools_used)
        self.assertIn("diff_dtsi", tools_used)
        self.assertIn("generate_dtsi_and_checklist", tools_used)
        self.assertIn("GPIO_PIN_DRIFT", res.final_answer)

    def test_llm_tool_calling_loop_executes_real_tools(self) -> None:
        cfg = LlmConfig(api_key="test-key", base_url="https://fake.llm/v1", model="fake-model")
        turn = {"count": 0}

        def fake_chat(_cfg, messages, tools):
            turn["count"] += 1
            if turn["count"] == 1:
                return {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "review_project",
                                            "arguments": json.dumps({"project_path": str(CASE1_DIR)}),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                }
            # Second turn: verify tool result arrived and return final Chinese summary
            tool_msg = messages[-1]
            self.assertEqual(tool_msg["role"], "tool")
            payload = json.loads(tool_msg["content"])
            self.assertEqual(payload["error_count"], 0)
            return {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "审查完成：Case 1 工程 0 个错误，可进入打样阶段。",
                        }
                    }
                ]
            }

        agent = SchemDtsAgent(llm_config=cfg, chat_fn=fake_chat)
        res = agent.run("帮我审查 Case 1 工程", project_path=str(CASE1_DIR))
        self.assertEqual(res.mode, "llm")
        self.assertEqual(res.model, "fake-model")
        self.assertEqual(len(res.tool_calls), 1)
        self.assertEqual(res.tool_calls[0]["tool"], "review_project")
        self.assertIn("0 个错误", res.final_answer)

    def test_infer_unknown_chip_profile_parses_json(self) -> None:
        cfg = LlmConfig(api_key="test-key", base_url="https://fake.llm/v1", model="fake-model")

        def fake_chat(_cfg, _messages, _tools):
            return {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "compatible": "everest,es8311",
                                    "node_prefix": "audio-codec",
                                    "default_addr": "0x18",
                                    "io_v_min_mv": 1800,
                                    "io_v_max_mv": 3300,
                                }
                            ),
                        }
                    }
                ]
            }

        agent = SchemDtsAgent(llm_config=cfg, chat_fn=fake_chat)
        prof = agent.infer_unknown_chip_profile("ES8311", ["SCLK", "SDA", "MCLK", "DVDD", "PVDD"])
        self.assertIsNotNone(prof)
        assert prof is not None
        self.assertEqual(prof["compatible"], "everest,es8311")
        self.assertEqual(prof["default_addr"], "0x18")


if __name__ == "__main__":
    unittest.main()
