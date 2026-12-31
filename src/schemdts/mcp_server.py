"""Zero-dependency MCP (Model Context Protocol) server over stdio for SchemDTS.

Exposes SchemDTS co-design tools directly to Claude Code, Cursor, Antigravity,
and any MCP-compliant AI client via JSON-RPC 2.0 over stdin/stdout.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from typing import Any, Dict, IO, List, Optional

from . import __version__
from .bringup_script import generate_adb_bringup_script
from .co_edit import execute_co_edit, format_co_edit_markdown
from .datasheet_checker import audit_component_with_datasheet, format_datasheet_audit_markdown
from .drift_checker import compare_schematic_vs_dtsi, format_drift_markdown
from .dts_generator import (
    generate_bringup_checklist,
    generate_dtsi,
    generate_pinmap_header,
    validate_dtsi_syntax,
)
from .eda_client import EdaClient
from .eprj3_parser import parse_eprj3_project
from .ir import build_hardware_ir
from .repairer import format_repair_markdown, repair_eprj3_project
from .reviewer import format_review_markdown, review_hardware


MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "schemdts_inspect",
        "description": "Parse a JLCEDA Pro (.eprj3) project and extract Hardware IR (host SoC/MCU, power tree, I2C/SPI/UART buses, GPIOs).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "Path to .eprj3 folder or manifest file."}
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "schemdts_review",
        "description": "Run driver-grade hardware review (ERC++) on an .eprj3 project to detect missing pull-ups, I2C address conflicts, cross-voltage mismatches, uncrossed UART, floating resets, and undriven power rails.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "Path to .eprj3 folder or manifest file."}
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "schemdts_generate",
        "description": "Generate Linux/Android Device Tree (.dtsi), C board_pinmap.h header, and Markdown Bring-up checklist from an .eprj3 schematic.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "Path to .eprj3 folder or manifest file."},
                "include_header": {"type": "boolean", "description": "Also return C board_pinmap.h content."},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "schemdts_diff",
        "description": "Compare a revised .eprj3 schematic against a baseline .dtsi file to detect Pin Drift and produce a unified diff patch.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "Path to revised .eprj3 project."},
                "baseline_dts_path": {"type": "string", "description": "Path to baseline .dtsi file."},
            },
            "required": ["project_path", "baseline_dts_path"],
        },
    },
    {
        "name": "schemdts_repair",
        "description": "Auto-repair an .eprj3 schematic via JLCEDA Pro CLI Source APIs (add pull-ups, swap uncrossed UART, annotate risks), run LCEDA format validate, and re-review.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "Source .eprj3 project path."},
                "output_project_dir": {"type": "string", "description": "Cloned output .eprj3 directory."},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "schemdts_datasheet_audit",
        "description": "Extract electrical/pin constraints from a component Datasheet (.md/.txt/.pdf) and audit the component pin-by-pin inside an .eprj3 schematic with exact datasheet citations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string"},
                "datasheet_path": {"type": "string"},
                "component": {"type": "string", "description": "Optional designator like U11; auto-matched if omitted."},
            },
            "required": ["project_path", "datasheet_path"],
        },
    },
    {
        "name": "schemdts_co_edit",
        "description": "Execute a natural-language hardware-software revision instruction (rewire/move pins via JLCEDA CLI Source APIs, run format validate, re-review, and produce synced .dtsi diff patch).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string"},
                "instruction": {"type": "string"},
                "output_project_dir": {"type": "string"},
            },
            "required": ["project_path", "instruction"],
        },
    },
]


def _call_tool(
    name: str,
    arguments: Dict[str, Any],
    *,
    eda_client: Optional[EdaClient] = None,
) -> Dict[str, Any]:
    if name == "schemdts_inspect":
        proj = parse_eprj3_project(arguments["project_path"])
        ir = build_hardware_ir(proj)
        return dataclasses.asdict(ir)

    if name == "schemdts_review":
        proj = parse_eprj3_project(arguments["project_path"])
        ir = build_hardware_ir(proj)
        report = review_hardware(proj, ir)
        return {
            "error_count": report.error_count,
            "warning_count": report.warning_count,
            "findings": [dataclasses.asdict(f) for f in report.findings],
            "markdown": format_review_markdown(report),
        }

    if name == "schemdts_generate":
        proj = parse_eprj3_project(arguments["project_path"])
        ir = build_hardware_ir(proj)
        dts = generate_dtsi(ir)
        ok, errs = validate_dtsi_syntax(dts)
        result: Dict[str, Any] = {
            "syntax_ok": ok,
            "syntax_errors": errs,
            "dtsi": dts,
            "checklist": generate_bringup_checklist(ir),
            "adb_bringup_script": generate_adb_bringup_script(ir),
        }
        if arguments.get("include_header", True):
            result["pinmap_header"] = generate_pinmap_header(ir)
        return result

    if name == "schemdts_diff":
        proj = parse_eprj3_project(arguments["project_path"])
        ir = build_hardware_ir(proj)
        base = Path(arguments["baseline_dts_path"])
        report = compare_schematic_vs_dtsi(ir, base.read_text(encoding="utf-8"), baseline_name=base.name)
        return {
            "has_drift": report.has_drift,
            "items": [dataclasses.asdict(i) for i in report.items],
            "unified_patch": report.unified_patch,
            "markdown": format_drift_markdown(report),
        }

    if name == "schemdts_repair":
        summary = repair_eprj3_project(
            arguments["project_path"],
            output_project_dir=arguments.get("output_project_dir"),
            client=eda_client,
        )
        return {
            **dataclasses.asdict(summary),
            "markdown": format_repair_markdown(summary),
        }

    if name == "schemdts_datasheet_audit":
        proj = parse_eprj3_project(arguments["project_path"])
        ir = build_hardware_ir(proj)
        report = audit_component_with_datasheet(
            proj, ir, arguments["datasheet_path"], component_designator=arguments.get("component")
        )
        return {
            **dataclasses.asdict(report),
            "markdown": format_datasheet_audit_markdown(report),
        }

    if name == "schemdts_co_edit":
        res = execute_co_edit(
            arguments["project_path"],
            arguments["instruction"],
            output_project_dir=arguments.get("output_project_dir"),
            client=eda_client,
        )
        return {
            **dataclasses.asdict(res),
            "markdown": format_co_edit_markdown(res),
        }

    raise ValueError(f"Unknown MCP tool: {name}")


def handle_jsonrpc_request(
    msg: Dict[str, Any],
    *,
    eda_client: Optional[EdaClient] = None,
) -> Optional[Dict[str, Any]]:
    """Process a single JSON-RPC 2.0 MCP message and return a response dict (or None for notifications)."""
    method = msg.get("method", "")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "schemdts", "version": __version__},
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": MCP_TOOLS},
        }

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            payload = _call_tool(tool_name, arguments, eda_client=eda_client)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}
                    ],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Tool error: {exc}"}],
                    "isError": True,
                },
            }

    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(
    in_stream: Optional[IO[str]] = None,
    out_stream: Optional[IO[str]] = None,
    *,
    eda_client: Optional[EdaClient] = None,
) -> int:
    """Run line-delimited JSON-RPC 2.0 MCP server loop over stdio."""
    reader = in_stream or sys.stdin
    writer = out_stream or sys.stdout

    for raw_line in reader:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            writer.write(json.dumps(err, ensure_ascii=False) + "\n")
            writer.flush()
            continue

        resp = handle_jsonrpc_request(msg, eda_client=eda_client)
        if resp is not None:
            writer.write(json.dumps(resp, ensure_ascii=False) + "\n")
            writer.flush()
    return 0
