"""Tests for Case 4 ESP32-S3 cross-architecture benchmark, C pinmap.h, and stdio MCP server."""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path

from schemdts.dts_generator import generate_dtsi, generate_pinmap_header, validate_dtsi_syntax
from schemdts.eprj3_parser import parse_eprj3_project
from schemdts.ir import build_hardware_ir
from schemdts.mcp_server import handle_jsonrpc_request, serve_stdio
from schemdts.reviewer import review_hardware

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
CASE1_DIR = BENCHMARKS / "case1_android_sensor_board"
CASE2_DIR = BENCHMARKS / "case2_buggy_bringup_board"
CASE4_DIR = BENCHMARKS / "case4_esp32s3_control_board"


class Case4Esp32GeneralizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.project = parse_eprj3_project(CASE4_DIR)
        cls.ir = build_hardware_ir(cls.project)

    def test_identifies_esp32_host_and_zero_review_errors(self) -> None:
        self.assertIsNotNone(self.ir.host)
        assert self.ir.host is not None
        self.assertEqual(self.ir.host.family, "esp32")
        self.assertEqual(self.ir.host.device_title, "ESP32-S3-WROOM-1")

        # Properly crossed UART0 + pulled-up 3.3V I2C0 -> 0 errors
        report = review_hardware(self.project, self.ir)
        self.assertEqual(report.error_count, 0)

    def test_generates_valid_dtsi_and_c_pinmap_header(self) -> None:
        dts = generate_dtsi(self.ir)
        ok, errs = validate_dtsi_syntax(dts)
        self.assertTrue(ok, f"Syntax errors: {errs}")
        self.assertIn("reg = <0x69>;", dts)
        self.assertIn("reg = <0x23>;", dts)

        hdr = generate_pinmap_header(self.ir)
        self.assertIn("#define BOARD_RAIL_VCC_3V3_MV\t3300", hdr)
        self.assertIn("#define BOARD_I2C0_SCL_PIN\t9", hdr)
        self.assertIn("#define BOARD_I2C0_SDA_PIN\t8", hdr)
        self.assertIn("#define BOARD_U2_ICM_42688_P_I2C_ADDR\t0x69", hdr)
        self.assertIn("#define BOARD_U3_BH1750FVI_TR_I2C_ADDR\t0x23", hdr)
        self.assertIn("#define BOARD_IMU_INT1_GPIO\t4", hdr)
        self.assertIn("#define BOARD_SPI2_CLK_PIN\t12", hdr)
        self.assertIn("#define BOARD_SPI2_MOSI_PIN\t11", hdr)
        self.assertIn("#define BOARD_SPI2_MISO_PIN\t13", hdr)
        self.assertIn("#define BOARD_SPI2_CS0_PIN\t10", hdr)


class McpServerTests(unittest.TestCase):
    def test_mcp_initialize_list_and_call_tools(self) -> None:
        init_resp = handle_jsonrpc_request(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}}
        )
        assert init_resp is not None
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "schemdts")

        list_resp = handle_jsonrpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert list_resp is not None
        tool_names = {t["name"] for t in list_resp["result"]["tools"]}
        self.assertEqual(
            tool_names,
            {
                "schemdts_inspect",
                "schemdts_review",
                "schemdts_generate",
                "schemdts_diff",
                "schemdts_repair",
                "schemdts_datasheet_audit",
                "schemdts_co_edit",
            },
        )

        # Call schemdts_review on Case 2 over stdio loop
        requests = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "schemdts_review", "arguments": {"project_path": str(CASE2_DIR)}},
                    }
                ),
            ]
        ) + "\n"
        out_buf = io.StringIO()
        rc = serve_stdio(io.StringIO(requests), out_buf)
        self.assertEqual(rc, 0)
        lines = [ln for ln in out_buf.getvalue().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1)
        resp = json.loads(lines[0])
        self.assertEqual(resp["id"], 3)
        self.assertFalse(resp["result"]["isError"])
        payload = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(payload["error_count"], 6)


if __name__ == "__main__":
    unittest.main()
