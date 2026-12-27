"""Command-line interface for SchemDTS."""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from . import __version__
from .eda_client import EdaClient, EdaClientError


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

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    ns = parser.parse_args(argv)

    try:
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

    except EdaClientError as exc:
        print(
            json.dumps(
                {"ok": False, "error": str(exc), "code": exc.code},
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
