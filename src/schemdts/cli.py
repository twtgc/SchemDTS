"""Command-line interface for SchemDTS."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .drift_checker import compare_schematic_vs_dtsi, format_drift_markdown
from .dts_generator import generate_bringup_checklist, generate_dtsi, validate_dtsi_syntax
from .eda_client import EdaClient, EdaClientError
from .eprj3_parser import parse_eprj3_project
from .ir import build_hardware_ir
from .reviewer import format_review_markdown, review_hardware


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="schemdts",
        description="SchemDTS: JLCEDA Pro (.eprj3) <-> Linux/Android Device Tree (.dtsi) co-design CLI.",
    )
    parser.add_argument("--version", action="version", version=f"schemdts {__version__}")
    parser.add_argument(
        "--eda-bin",
        default=None,
        help="Path to LCEDA-Pro / EasyEDA-Pro executable (auto-detected if omitted).",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check JLCEDA Pro CLI installation and local bridge health.")
    sub.add_parser("sessions", help="List active JLCEDA Pro editor sessions.")

    p_validate = sub.add_parser("validate", help="Validate an eprj3 source file (.esch2/.epcb2).")
    p_validate.add_argument("--file", required=True, help="Path to eprj3 source text file.")
    p_validate.add_argument("--lenient", action="store_true", help="Downgrade missing required fields to warnings.")

    p_inspect = sub.add_parser("inspect", help="Parse an eprj3 project and dump Hardware IR JSON.")
    p_inspect.add_argument("project", help="Path to .eprj3 project directory or .eprj3 manifest file.")

    p_gen = sub.add_parser("generate", help="Generate Linux/Android .dtsi and Bring-up checklist from an eprj3 project.")
    p_gen.add_argument("project", help="Path to .eprj3 project directory or .eprj3 manifest file.")
    p_gen.add_argument("--out-dts", default=None, help="Output path for generated .dtsi file (prints to stdout if omitted).")
    p_gen.add_argument("--out-checklist", default=None, help="Output path for Markdown Bring-up checklist.")

    p_rev = sub.add_parser("review", help="Run driver-grade hardware review (ERC++) on an eprj3 project.")
    p_rev.add_argument("project", help="Path to .eprj3 project directory or .eprj3 manifest file.")
    p_rev.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    p_rev.add_argument("--out", default=None, help="Write review report to file instead of stdout.")

    p_diff = sub.add_parser("diff", help="Compare an eprj3 schematic against an existing .dtsi to detect Pin Drift.")
    p_diff.add_argument("project", help="Path to .eprj3 project directory or .eprj3 manifest file.")
    p_diff.add_argument("--dts", required=True, help="Path to baseline .dtsi file.")
    p_diff.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    p_diff.add_argument("--out-report", default=None, help="Write Pin Drift report to file.")
    p_diff.add_argument("--out-patch", default=None, help="Write unified diff .patch file.")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    ns = parser.parse_args(argv)

    try:
        if ns.command == "inspect":
            project = parse_eprj3_project(ns.project)
            ir = build_hardware_ir(project)
            print(json.dumps(dataclasses.asdict(ir), ensure_ascii=False, indent=2))
            return 0

        if ns.command == "generate":
            project = parse_eprj3_project(ns.project)
            ir = build_hardware_ir(project)
            dts_text = generate_dtsi(ir)
            ok, syntax_errors = validate_dtsi_syntax(dts_text)
            if not ok:
                print(
                    json.dumps({"ok": False, "syntaxErrors": syntax_errors}, ensure_ascii=False, indent=2),
                    file=sys.stderr,
                )
                return 1

            if ns.out_dts:
                out_dts = Path(ns.out_dts)
                out_dts.parent.mkdir(parents=True, exist_ok=True)
                out_dts.write_text(dts_text, encoding="utf-8")
            else:
                print(dts_text)

            if ns.out_checklist:
                checklist = generate_bringup_checklist(ir)
                out_md = Path(ns.out_checklist)
                out_md.parent.mkdir(parents=True, exist_ok=True)
                out_md.write_text(checklist, encoding="utf-8")

            return 0

        if ns.command == "review":
            project = parse_eprj3_project(ns.project)
            ir = build_hardware_ir(project)
            report = review_hardware(project, ir)
            rendered = (
                json.dumps(dataclasses.asdict(report), ensure_ascii=False, indent=2)
                if ns.format == "json"
                else format_review_markdown(report)
            )
            if ns.out:
                out_path = Path(ns.out)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(rendered, encoding="utf-8")
            else:
                print(rendered)
            return 0

        if ns.command == "diff":
            project = parse_eprj3_project(ns.project)
            ir = build_hardware_ir(project)
            baseline_path = Path(ns.dts)
            baseline_text = baseline_path.read_text(encoding="utf-8")
            report = compare_schematic_vs_dtsi(ir, baseline_text, baseline_name=baseline_path.name)
            rendered = (
                json.dumps(dataclasses.asdict(report), ensure_ascii=False, indent=2)
                if ns.format == "json"
                else format_drift_markdown(report)
            )
            if ns.out_report:
                out_path = Path(ns.out_report)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(rendered, encoding="utf-8")
            else:
                print(rendered)
            if ns.out_patch:
                patch_path = Path(ns.out_patch)
                patch_path.parent.mkdir(parents=True, exist_ok=True)
                patch_path.write_text(report.unified_patch, encoding="utf-8")
            return 0

        client = EdaClient(binary_path=ns.eda_bin)
        if ns.command == "doctor":
            banner = client.version_banner()
            health = client.doctor()
            output = {
                "ok": True,
                "binary": str(client.binary_path),
                "versionBanner": banner,
                "bridge": health,
            }
            print(json.dumps(output, ensure_ascii=False, indent=2))
            return 0

        if ns.command == "sessions":
            sessions = [s.__dict__ for s in client.list_sessions()]
            print(json.dumps({"ok": True, "sessions": sessions}, ensure_ascii=False, indent=2))
            return 0

        if ns.command == "validate":
            result = client.validate_file(ns.file, lenient=ns.lenient)
            print(
                json.dumps(
                    {
                        "ok": result.ok,
                        "value": result.value,
                        "error": result.error,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0 if result.ok else 1

    except (EdaClientError, FileNotFoundError) as exc:
        print(
            json.dumps(
                {"ok": False, "error": str(exc), "code": getattr(exc, "code", "IO_ERROR")},
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
