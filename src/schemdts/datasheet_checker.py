"""Datasheet-grounded hardware compliance checker (LLM + deterministic parser).

Reads a component datasheet excerpt (`.md`, `.txt`, or `.pdf` when `pdftotext`
is available), extracts electrical constraints (supply voltage limits, I2C
address strapping table, mandatory non-floating pins, decoupling requirements)
with exact source citations, and audits the target component inside an `.eprj3`
schematic pin-by-pin.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

from .eprj3_parser import ComponentInstance, ParsedProject
from .ir import HardwareIR, is_ground_net
from .llm import LlmConfig, openai_chat_completion as _openai_chat_completion


@dataclass
class SupplyConstraint:
    pin_name: str
    min_mv: int
    max_mv: int
    typ_mv: Optional[int] = None
    requires_decoupling: bool = False
    citation: str = ""


@dataclass
class AddressStrapRule:
    pin_name: str
    level: str  # "LOW" | "HIGH"
    address_hex: str
    citation: str = ""


@dataclass
class PinRequirement:
    pin_name: str
    must_not_float: bool = True
    description: str = ""
    citation: str = ""


@dataclass
class DatasheetSpec:
    part_number: str
    compatible: Optional[str] = None
    source_file: str = ""
    extraction_mode: str = "deterministic"  # "llm" | "deterministic"
    supply_constraints: List[SupplyConstraint] = field(default_factory=list)
    address_rules: List[AddressStrapRule] = field(default_factory=list)
    pin_requirements: List[PinRequirement] = field(default_factory=list)


@dataclass
class DatasheetViolation:
    rule_id: str  # DS-VOLT-001 | DS-PIN-001 | DS-DECAP-001 | DS-ADDR-INFO
    severity: str  # ERROR | WARNING | INFO
    component: str
    pin_name: str
    net_name: str
    message: str
    datasheet_citation: str


@dataclass
class DatasheetAuditReport:
    project_name: str
    component: str
    device_title: str
    datasheet_file: str
    extraction_mode: str
    inferred_i2c_address: Optional[str] = None
    violations: List[DatasheetViolation] = field(default_factory=list)
    passed_checks: List[str] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == "ERROR")

    @property
    def warning_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == "WARNING")


def read_datasheet_text(path: Union[str, Path]) -> str:
    """Read text from `.md`/`.txt` directly, or from `.pdf` via `pdftotext` if installed."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Datasheet file not found: {p}")
    if p.suffix.lower() == ".pdf":
        pdftotext = shutil.which("pdftotext")
        if not pdftotext:
            raise RuntimeError(
                "PDF datasheet extraction requires `pdftotext` (poppler). "
                "Install poppler or provide a `.txt`/`.md` datasheet excerpt."
            )
        proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"pdftotext failed on {p}: {proc.stderr}")
        return proc.stdout
    return p.read_text(encoding="utf-8")


def _extract_deterministic(text: str, source_file: str) -> DatasheetSpec:
    """Parse Markdown/text datasheet excerpts deterministically with line citations."""
    part_m = re.search(r"\*\*Part Number\*\*\s*:\s*([A-Za-z0-9_.-]+)", text)
    if not part_m:
        part_m = re.search(r"^#\s+([A-Za-z0-9_.-]+)", text, flags=re.MULTILINE)
    part_number = part_m.group(1) if part_m else Path(source_file).stem

    compat_m = re.search(r"\*\*Linux Compatible\*\*\s*:\s*`([^`]+)`", text)
    compatible = compat_m.group(1) if compat_m else None

    supplies: List[SupplyConstraint] = []
    addr_rules: List[AddressStrapRule] = []
    pin_reqs: List[PinRequirement] = []

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue

        # 1. Markdown voltage table row: | PVDD | desc | 1.65 | 1.8 | 3.6 | notes |
        if line.startswith("|") and not line.startswith("| :---") and not line.lower().startswith("| pin"):
            cols = [c.strip() for c in line.strip("|").split("|")]
            if len(cols) >= 5:
                pin_col = cols[0].strip("` ")
                try:
                    min_v = float(cols[2])
                    typ_v = float(cols[3]) if cols[3] not in ("-", "", "N/A") else None
                    max_v = float(cols[4])
                    notes = cols[5] if len(cols) >= 6 else ""
                    supplies.append(
                        SupplyConstraint(
                            pin_name=pin_col,
                            min_mv=int(round(min_v * 1000)),
                            max_mv=int(round(max_v * 1000)),
                            typ_mv=int(round(typ_v * 1000)) if typ_v is not None else None,
                            requires_decoupling=("decoupl" in notes.lower() or "100nf" in notes.lower()),
                            citation=f"L{lineno}: {line}",
                        )
                    )
                except ValueError:
                    pass

        # 2. I2C address strap rule: Pin `CE` = `GND` (LOW) -> ... `0x18`
        m_addr = re.search(
            r"Pin\s+`?([A-Za-z0-9_#/]+)`?\s*=\s*`?(GND|LOW|0|VDD|VCC|PVDD|HIGH|1)`?.*?`?(0x[0-9a-fA-F]{2})`?",
            line,
            flags=re.IGNORECASE,
        )
        if m_addr:
            pin_n = m_addr.group(1)
            lvl_raw = m_addr.group(2).upper()
            level = "LOW" if lvl_raw in ("GND", "LOW", "0") else "HIGH"
            addr_hex = m_addr.group(3).lower()
            addr_rules.append(
                AddressStrapRule(
                    pin_name=pin_n,
                    level=level,
                    address_hex=addr_hex,
                    citation=f"L{lineno}: {line}",
                )
            )

        # 3. Mandatory pin constraints: Pin `RSTB#` ... MUST NOT float / MUST be connected / MUST have decoupling
        m_req = re.search(r"Pin\s+`([A-Za-z0-9_#/]+)`.*?(MUST\b.*)", line)
        if m_req:
            pin_n = m_req.group(1)
            clause = m_req.group(2)
            if "decoupl" in clause.lower():
                matched_sup = next((s for s in supplies if s.pin_name.upper() == pin_n.upper()), None)
                if matched_sup:
                    matched_sup.requires_decoupling = True
                    matched_sup.citation += f" | L{lineno}"
            if any(k in clause.lower() for k in ("not float", "not be left floating", "must be connected", "must be tied")):
                pin_reqs.append(
                    PinRequirement(
                        pin_name=pin_n,
                        must_not_float=True,
                        description=clause,
                        citation=f"L{lineno}: {line}",
                    )
                )

    return DatasheetSpec(
        part_number=part_number,
        compatible=compatible,
        source_file=source_file,
        extraction_mode="deterministic",
        supply_constraints=supplies,
        address_rules=addr_rules,
        pin_requirements=pin_reqs,
    )


def extract_datasheet_spec(
    datasheet_path: Union[str, Path],
    *,
    llm_config: Optional[LlmConfig] = None,
    chat_fn: Optional[Callable[[LlmConfig, List[Dict[str, Any]], Optional[List[Dict[str, Any]]]], Dict[str, Any]]] = None,
) -> DatasheetSpec:
    """Extract electrical & pin constraints from a datasheet via LLM (with deterministic fallback)."""
    text = read_datasheet_text(datasheet_path)
    cfg = llm_config if llm_config is not None else LlmConfig.from_env()
    if cfg is None:
        return _extract_deterministic(text, str(datasheet_path))

    prompt = (
        "Extract hardware electrical constraints from the following IC datasheet excerpt. "
        "Return ONLY valid JSON with keys:\n"
        '  "part_number": string,\n'
        '  "compatible": string or null,\n'
        '  "supply_constraints": [{"pin_name": str, "min_mv": int, "max_mv": int, "typ_mv": int|null, "requires_decoupling": bool, "citation": str}],\n'
        '  "address_rules": [{"pin_name": str, "level": "LOW"|"HIGH", "address_hex": "0x..", "citation": str}],\n'
        '  "pin_requirements": [{"pin_name": str, "must_not_float": bool, "description": str, "citation": str}]\n\n'
        "Datasheet excerpt:\n"
        f"{text[:12000]}"
    )
    fn = chat_fn or _openai_chat_completion
    resp = fn(
        cfg,
        [
            {"role": "system", "content": "You are a hardware datasheet parser. Output strict JSON only."},
            {"role": "user", "content": prompt},
        ],
        None,
    )
    raw = resp["choices"][0]["message"]["content"].strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL)
    try:
        data = json.loads(raw)
        return DatasheetSpec(
            part_number=str(data.get("part_number") or Path(datasheet_path).stem),
            compatible=data.get("compatible"),
            source_file=str(datasheet_path),
            extraction_mode="llm",
            supply_constraints=[SupplyConstraint(**item) for item in data.get("supply_constraints", [])],
            address_rules=[AddressStrapRule(**item) for item in data.get("address_rules", [])],
            pin_requirements=[PinRequirement(**item) for item in data.get("pin_requirements", [])],
        )
    except (json.JSONDecodeError, TypeError, KeyError):
        return _extract_deterministic(text, str(datasheet_path))


def _match_component_pin(comp: ComponentInstance, target_pin_name: str):
    tu = target_pin_name.upper()
    for p in comp.pins:
        if p.pin_name.upper() == tu:
            return p
    for p in comp.pins:
        tokens = [tok.strip() for tok in re.split(r"[/,\s]+", p.pin_name.upper()) if tok.strip()]
        if tu in tokens:
            return p
    return None


def audit_component_with_datasheet(
    project: ParsedProject,
    ir: HardwareIR,
    datasheet_path: Union[str, Path],
    *,
    component_designator: Optional[str] = None,
    llm_config: Optional[LlmConfig] = None,
    chat_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> DatasheetAuditReport:
    """Audit a schematic component pin-by-pin against constraints extracted from its datasheet."""
    spec = extract_datasheet_spec(datasheet_path, llm_config=llm_config, chat_fn=chat_fn)

    comp: Optional[ComponentInstance] = None
    if component_designator:
        comp = project.component_by_designator(component_designator)
    else:
        # Auto-match component by part number substring
        for c in project.components.values():
            if spec.part_number.upper() in c.device_title.upper():
                comp = c
                break

    if comp is None:
        raise ValueError(
            f"Component `{component_designator or spec.part_number}` not found in project `{project.name}`."
        )

    violations: List[DatasheetViolation] = []
    passed: List[str] = []

    # 1. Supply voltage & decoupling checks
    for sc in spec.supply_constraints:
        pin = _match_component_pin(comp, sc.pin_name)
        if not pin:
            continue
        net = project.net_for_pin(comp.designator, pin.pin_number)
        if not net:
            violations.append(
                DatasheetViolation(
                    rule_id="DS-PIN-001",
                    severity="ERROR",
                    component=comp.designator,
                    pin_name=f"{pin.pin_name} (Pin {pin.pin_number})",
                    net_name="(UNCONNECTED)",
                    message=f"电源引脚 `{pin.pin_name}` 悬空未连接，规格书要求供电范围 [{sc.min_mv/1000:g}V, {sc.max_mv/1000:g}V]。",
                    datasheet_citation=sc.citation,
                )
            )
            continue

        rail = ir.power_rails.get(net)
        vmv = rail.voltage_mv if rail else None
        if vmv is not None:
            if vmv < sc.min_mv or vmv > sc.max_mv:
                violations.append(
                    DatasheetViolation(
                        rule_id="DS-VOLT-001",
                        severity="ERROR",
                        component=comp.designator,
                        pin_name=f"{pin.pin_name} (Pin {pin.pin_number})",
                        net_name=net,
                        message=(
                            f"引脚 `{pin.pin_name}` 接入 `{net}` ({vmv/1000:g}V)，"
                            f"超出规格书允许范围 [{sc.min_mv/1000:g}V, {sc.max_mv/1000:g}V]！"
                        ),
                        datasheet_citation=sc.citation,
                    )
                )
            else:
                passed.append(
                    f"供电引脚 `{pin.pin_name}` → `{net}` ({vmv/1000:g}V) 符合规格书 [{sc.min_mv/1000:g}V, {sc.max_mv/1000:g}V]"
                )

        if sc.requires_decoupling and rail and not rail.decoupling_caps:
            violations.append(
                DatasheetViolation(
                    rule_id="DS-DECAP-001",
                    severity="WARNING",
                    component=comp.designator,
                    pin_name=f"{pin.pin_name} (Pin {pin.pin_number})",
                    net_name=net,
                    message=f"规格书明确要求 `{pin.pin_name}` 所在电源轨 `{net}` 配备去耦电容，但原理图中未检出跨接至 GND 的电容。",
                    datasheet_citation=sc.citation,
                )
            )
        elif sc.requires_decoupling and rail and rail.decoupling_caps:
            passed.append(
                f"去耦检查 `{pin.pin_name}` (`{net}`) 已配备电容 {', '.join(rail.decoupling_caps)}"
            )

    # 2. Mandatory non-floating pin requirements
    for req in spec.pin_requirements:
        pin = _match_component_pin(comp, req.pin_name)
        if not pin:
            continue
        net = project.net_for_pin(comp.designator, pin.pin_number)
        if req.must_not_float and not net:
            violations.append(
                DatasheetViolation(
                    rule_id="DS-PIN-001",
                    severity="ERROR",
                    component=comp.designator,
                    pin_name=f"{pin.pin_name} (Pin {pin.pin_number})",
                    net_name="(FLOATING)",
                    message=f"引脚 `{pin.pin_name}` 悬空！违反规格书强制约束：{req.description}",
                    datasheet_citation=req.citation,
                )
            )
        elif net:
            passed.append(f"强制引脚 `{pin.pin_name}` 已可靠连接至网络 `{net}`")

    # 3. I2C address strap evaluation
    inferred_addr: Optional[str] = None
    for rule in spec.address_rules:
        pin = _match_component_pin(comp, rule.pin_name)
        if not pin:
            continue
        net = project.net_for_pin(comp.designator, pin.pin_number)
        if not net:
            continue
        actual_level = "LOW" if is_ground_net(net) else "HIGH"
        if actual_level == rule.level:
            inferred_addr = rule.address_hex
            passed.append(
                f"I2C 地址核对：`{pin.pin_name}`={net} ({actual_level}) → 确定 7-bit 地址 `{inferred_addr}`（依据 {rule.citation}）"
            )
            break

    return DatasheetAuditReport(
        project_name=project.name,
        component=comp.designator,
        device_title=comp.device_title,
        datasheet_file=str(datasheet_path),
        extraction_mode=spec.extraction_mode,
        inferred_i2c_address=inferred_addr,
        violations=violations,
        passed_checks=passed,
    )


def format_datasheet_audit_markdown(report: DatasheetAuditReport) -> str:
    """Render a DatasheetAuditReport with exact datasheet citations."""
    lines: List[str] = [
        f"# Datasheet 逐引脚合规审查报告 — `{report.component}` ({report.device_title})",
        "",
        f"- **工程**：`{report.project_name}`",
        f"- **规格书来源**：`{Path(report.datasheet_file).name}`（抽取模式：`{report.extraction_mode}`）",
        f"- **严重违规 (ERROR)**：`{report.error_count}` ｜ **警告 (WARNING)**：`{report.warning_count}`",
    ]
    if report.inferred_i2c_address:
        lines.append(f"- **规格书推导 I2C 地址**：`{report.inferred_i2c_address}`")
    lines.append("")

    if report.violations:
        lines.append("## 检出违规项（附 Datasheet 原文依据）")
        lines.append("")
        for idx, v in enumerate(report.violations, start=1):
            icon = "🔴" if v.severity == "ERROR" else "🟡"
            lines.extend(
                [
                    f"### {idx}. {icon} [{v.rule_id}] `{v.component}.{v.pin_name}` → `{v.net_name}`",
                    f"- **问题描述**：{v.message}",
                    f"- **Datasheet 依据**：`{v.datasheet_citation}`",
                    "",
                ]
            )
    else:
        lines.append("✅ 未检出违反 Datasheet 约束的引脚连接。")
        lines.append("")

    if report.passed_checks:
        lines.append("## 通过核验项")
        lines.append("")
        for item in report.passed_checks:
            lines.append(f"- ✅ {item}")
        lines.append("")

    return "\n".join(lines)
