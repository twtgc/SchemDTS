"""Linux/Android `.dtsi` parser and Schematic <-> DTSI Pin Drift diff engine."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .dts_generator import generate_dtsi
from .ir import HardwareIR


@dataclass
class DtsDeviceEntry:
    bus: str  # e.g. "i2c1", "spi0"
    node_name: str  # e.g. "touchscreen@5d"
    compatible: str  # primary compatible string
    reg: Optional[str] = None  # normalized lowercase hex or int string, e.g. "0x5d"
    reset_gpios: Optional[str] = None
    irq_gpios: Optional[str] = None
    interrupt_parent: Optional[str] = None
    interrupts: Optional[str] = None
    supplies: Dict[str, str] = field(default_factory=dict)


@dataclass
class ParsedDtsi:
    devices: List[DtsDeviceEntry] = field(default_factory=list)
    enabled_uarts: List[str] = field(default_factory=list)
    regulators: Dict[str, int] = field(default_factory=dict)  # label -> microvolt


@dataclass
class DriftItem:
    kind: str  # BUS_MIGRATION | I2C_ADDR_CHANGE | GPIO_PIN_DRIFT | SUPPLY_CHANGE | DEVICE_ADDED | DEVICE_REMOVED
    severity: str  # ERROR | WARNING | INFO
    compatible: str
    summary: str
    old_value: str
    new_value: str
    driver_impact: str


@dataclass
class DriftReport:
    project_name: str
    baseline_dts_name: str
    items: List[DriftItem] = field(default_factory=list)
    unified_patch: str = ""
    updated_dtsi: str = ""

    @property
    def has_drift(self) -> bool:
        return len(self.items) > 0


def _strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//.*", "", text)
    return text


def _extract_brace_blocks(text: str, header_pattern: str) -> List[Tuple[str, str]]:
    """Find top-level blocks matching header_pattern followed by `{ ... };`."""
    results: List[Tuple[str, str]] = []
    for m in re.finditer(header_pattern, text):
        header = m.group(1).strip()
        start = m.end()
        # Locate opening brace
        brace_pos = text.find("{", start - 1)
        if brace_pos == -1:
            continue
        depth = 0
        end = brace_pos
        for idx in range(brace_pos, len(text)):
            ch = text[idx]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = idx
                    break
        if end > brace_pos:
            results.append((header, text[brace_pos + 1 : end]))
    return results


def _normalize_ws(val: str) -> str:
    return re.sub(r"\s+", " ", val.strip())


def parse_dtsi(dts_text: str) -> ParsedDtsi:
    """Parse bus nodes, peripheral child nodes, and regulators from a `.dtsi` file."""
    clean = _strip_comments(dts_text)
    parsed = ParsedDtsi()

    # 1. Regulators inside `/ { ... };`
    for reg_match in re.finditer(
        r"(\w+)\s*:\s*[\w-]+\s*\{([^{}]*regulator-fixed[^{}]*)\}\s*;",
        clean,
        flags=re.DOTALL,
    ):
        label = reg_match.group(1)
        body = reg_match.group(2)
        uv_m = re.search(r"regulator-min-microvolt\s*=\s*<(\d+)>", body)
        if uv_m:
            parsed.regulators[label] = int(uv_m.group(1))

    # 2. Bus overlays: &i2c1 { ... }; &spi0 { ... }; &uart0 { ... };
    for bus_name, bus_body in _extract_brace_blocks(clean, r"&((?:i2c|spi|uart)\d*)\s*\{"):
        if bus_name.startswith("uart"):
            if re.search(r'status\s*=\s*"okay"', bus_body):
                parsed.enabled_uarts.append(bus_name)
            continue

        # Child nodes inside bus_body: `node@addr { ... };`
        for child_name, child_body in _extract_brace_blocks(bus_body, r"([a-zA-Z0-9,._-]+@[0-9a-fA-F]+)\s*\{"):
            compat_m = re.search(r'compatible\s*=\s*"([^"]+)"', child_body)
            if not compat_m:
                continue
            compatible = compat_m.group(1)

            reg_m = re.search(r"reg\s*=\s*<([^>]+)>", child_body)
            reg_val = _normalize_ws(reg_m.group(1)).lower() if reg_m else None

            rst_m = re.search(r"reset-gpios\s*=\s*(<[^>]+>)", child_body)
            irq_m = re.search(r"irq-gpios\s*=\s*(<[^>]+>)", child_body)
            ip_m = re.search(r"interrupt-parent\s*=\s*<&([^>]+)>", child_body)
            intr_m = re.search(r"interrupts\s*=\s*(<[^>]+>)", child_body)

            supplies: Dict[str, str] = {}
            for sup_m in re.finditer(r"([\w-]+-supply)\s*=\s*<&([^>]+)>", child_body):
                supplies[sup_m.group(1)] = sup_m.group(2).strip()

            parsed.devices.append(
                DtsDeviceEntry(
                    bus=bus_name,
                    node_name=child_name,
                    compatible=compatible,
                    reg=reg_val,
                    reset_gpios=_normalize_ws(rst_m.group(1)) if rst_m else None,
                    irq_gpios=_normalize_ws(irq_m.group(1)) if irq_m else None,
                    interrupt_parent=ip_m.group(1).strip() if ip_m else None,
                    interrupts=_normalize_ws(intr_m.group(1)) if intr_m else None,
                    supplies=supplies,
                )
            )

    return parsed


def compare_schematic_vs_dtsi(
    ir: HardwareIR,
    baseline_dts_text: str,
    *,
    baseline_name: str = "baseline.dtsi",
) -> DriftReport:
    """Compare a schematic's HardwareIR against an existing `.dtsi` file and detect Pin Drift."""
    updated_dts_text = generate_dtsi(ir)
    old_dts = parse_dtsi(baseline_dts_text)
    new_dts = parse_dtsi(updated_dts_text)

    old_by_compat: Dict[str, List[DtsDeviceEntry]] = {}
    new_by_compat: Dict[str, List[DtsDeviceEntry]] = {}
    for d in old_dts.devices:
        old_by_compat.setdefault(d.compatible, []).append(d)
    for d in new_dts.devices:
        new_by_compat.setdefault(d.compatible, []).append(d)

    items: List[DriftItem] = []

    all_compats = sorted(set(old_by_compat) | set(new_by_compat))
    for compat in all_compats:
        old_list = old_by_compat.get(compat, [])
        new_list = new_by_compat.get(compat, [])

        if not old_list:
            for nd in new_list:
                items.append(
                    DriftItem(
                        kind="DEVICE_ADDED",
                        severity="WARNING",
                        compatible=compat,
                        summary=f"新增外设 `{compat}` 挂载于 `&{nd.bus}` ({nd.reg})",
                        old_value="(未在原 DTSI 中声明)",
                        new_value=f"&{nd.bus} / {nd.node_name} (reg={nd.reg})",
                        driver_impact="需在内核配置中启用对应驱动并合入新设备树子节点。",
                    )
                )
            continue

        if not new_list:
            for od in old_list:
                items.append(
                    DriftItem(
                        kind="DEVICE_REMOVED",
                        severity="WARNING",
                        compatible=compat,
                        summary=f"原理图已移除外设 `{compat}`（原位于 `&{od.bus}`）",
                        old_value=f"&{od.bus} / {od.node_name}",
                        new_value="(原理图中不存在)",
                        driver_impact="若不删除残留节点，开机 probe 将反复报错/拖慢启动。",
                    )
                )
            continue

        # Pair corresponding instances
        for od, nd in zip(old_list, new_list):
            if od.bus != nd.bus:
                items.append(
                    DriftItem(
                        kind="BUS_MIGRATION",
                        severity="ERROR",
                        compatible=compat,
                        summary=f"外设 `{compat}` 发生总线迁移：`&{od.bus}` → `&{nd.bus}`",
                        old_value=f"&{od.bus}",
                        new_value=f"&{nd.bus}",
                        driver_impact=f"驱动将继续在 `{od.bus}` 上探测并失败（NACK），必须将子节点迁移至 `&{nd.bus}`。",
                    )
                )

            if od.reg != nd.reg:
                items.append(
                    DriftItem(
                        kind="I2C_ADDR_CHANGE",
                        severity="ERROR",
                        compatible=compat,
                        summary=f"外设 `{compat}` 地址变更：`{od.reg}` → `{nd.reg}`",
                        old_value=str(od.reg),
                        new_value=str(nd.reg),
                        driver_impact="I2C/SPI 从机地址不匹配，probe 时通信无应答 (ENXIO/ETIMEDOUT)。",
                    )
                )

            if od.reset_gpios != nd.reset_gpios:
                items.append(
                    DriftItem(
                        kind="GPIO_PIN_DRIFT",
                        severity="ERROR",
                        compatible=compat,
                        summary=f"外设 `{compat}` 复位引脚 (`reset-gpios`) 发生漂移",
                        old_value=str(od.reset_gpios),
                        new_value=str(nd.reset_gpios),
                        driver_impact="驱动操作错误 GPIO 复位脚，可能导致外设无法唤醒或误拉低其他模块引脚。",
                    )
                )

            if od.irq_gpios != nd.irq_gpios or (od.interrupt_parent, od.interrupts) != (nd.interrupt_parent, nd.interrupts):
                old_irq = f"{od.interrupt_parent} {od.interrupts} / {od.irq_gpios}"
                new_irq = f"{nd.interrupt_parent} {nd.interrupts} / {nd.irq_gpios}"
                items.append(
                    DriftItem(
                        kind="GPIO_PIN_DRIFT",
                        severity="ERROR",
                        compatible=compat,
                        summary=f"外设 `{compat}` 中断引脚 (`interrupts`/`irq-gpios`) 发生漂移",
                        old_value=old_irq,
                        new_value=new_irq,
                        driver_impact="中断无法触发，触控/传感器无事件上报。",
                    )
                )

            if od.supplies != nd.supplies:
                items.append(
                    DriftItem(
                        kind="SUPPLY_CHANGE",
                        severity="WARNING",
                        compatible=compat,
                        summary=f"外设 `{compat}` 供电轨绑定变化",
                        old_value=str(od.supplies),
                        new_value=str(nd.supplies),
                        driver_impact="Regulator 开关控制对象变化，休眠唤醒时可能漏关/误关供电。",
                    )
                )

    patch_lines = list(
        difflib.unified_diff(
            baseline_dts_text.splitlines(keepends=True),
            updated_dts_text.splitlines(keepends=True),
            fromfile=f"a/{baseline_name}",
            tofile=f"b/{ir.project_name}.dtsi",
        )
    )
    return DriftReport(
        project_name=ir.project_name,
        baseline_dts_name=baseline_name,
        items=items,
        unified_patch="".join(patch_lines),
        updated_dtsi=updated_dts_text,
    )


def format_drift_markdown(report: DriftReport) -> str:
    """Format a Pin Drift report as a driver-friendly Markdown impact summary."""
    lines: List[str] = [
        f"# 硬件改版 ↔ 设备树 Pin Drift 影响报告 — `{report.project_name}`",
        "",
        f"- **基线设备树**：`{report.baseline_dts_name}`",
        f"- **检出漂移项总数**：`{len(report.items)}`",
        "",
    ]
    if not report.items:
        lines.append("✅ 原理图与基线 `.dtsi` 完全一致，未发现引脚、地址或总线漂移。")
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| # | 类型 | 级别 | 外设 (`compatible`) | 基线 (Old) | 新原理图 (New) | 对驱动的影响 |",
            "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    for idx, item in enumerate(report.items, start=1):
        lines.append(
            f"| {idx} | `{item.kind}` | `{item.severity}` | `{item.compatible}` | "
            f"`{item.old_value}` | `{item.new_value}` | {item.driver_impact} |"
        )

    if report.unified_patch:
        lines.extend(
            [
                "",
                "## 自动生成的 `.dtsi` Patch（Unified Diff）",
                "",
                "```diff",
                report.unified_patch.rstrip(),
                "```",
            ]
        )
    lines.append("")
    return "\n".join(lines)
