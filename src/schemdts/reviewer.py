"""Driver-grade hardware review engine (ERC++) for embedded / Android bring-up.

Detects protocol-, power-domain-, and pin-level defects that traditional EDA ERC
misses, and attaches structured RepairAction payloads for automated CLI fixing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from .eprj3_parser import ComponentInstance, ParsedProject
from .ir import HardwareIR, KNOWN_I2C_CHIPS, _lookup_known_chip


@dataclass
class RepairAction:
    """Machine-executable repair instruction consumed by the CLI repairer."""

    kind: str  # e.g. "add_i2c_pullup", "swap_uart_nets", "annotate_component"
    auto_fixable: bool
    summary: str
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ReviewFinding:
    rule_id: str
    severity: str  # "ERROR" | "WARNING"
    category: str  # "I2C" | "UART" | "GPIO" | "POWER"
    title: str
    evidence: str
    recommendation: str
    components: List[str] = field(default_factory=list)
    nets: List[str] = field(default_factory=list)
    repair_action: Optional[RepairAction] = None


@dataclass
class ReviewReport:
    project_name: str
    findings: List[ReviewFinding] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "ERROR")

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "WARNING")

    @property
    def auto_fixable_count(self) -> int:
        return sum(1 for f in self.findings if f.repair_action and f.repair_action.auto_fixable)


EXTERNAL_INPUT_RAIL_HINTS = ("VBUS", "VBAT", "VIN", "VSYS", "DC_IN", "PWR_IN", "5V", "12V", "24V")


def _fmt_v(mv: Optional[int]) -> str:
    if mv is None:
        return "unknown"
    return f"{mv / 1000.0:g}V"


def _check_i2c_rules(project: ParsedProject, ir: HardwareIR) -> List[ReviewFinding]:
    findings: List[ReviewFinding] = []

    for bus in ir.i2c_buses:
        # 1. DRV-I2C-001: Missing pull-up resistors
        missing_nets: List[str] = []
        if not bus.scl_pullups:
            missing_nets.append(bus.scl_net)
        if not bus.sda_pullups:
            missing_nets.append(bus.sda_net)

        if missing_nets:
            # Infer recommended pull-up rail from attached devices' IO voltages
            io_voltages = [d.io_voltage_mv for d in bus.devices if d.io_voltage_mv]
            preferred_mv = min(io_voltages) if io_voltages else 1800
            target_rail = None
            for rname, rail in ir.power_rails.items():
                if not rail.is_ground and rail.voltage_mv == preferred_mv:
                    target_rail = rname
                    break
            target_rail = target_rail or ("VDD_1V8" if preferred_mv <= 1800 else "VCC_3V3")

            findings.append(
                ReviewFinding(
                    rule_id="DRV-I2C-001",
                    severity="ERROR",
                    category="I2C",
                    title=f"I2C 总线 `{bus.bus_name}` 缺失上拉电阻",
                    evidence=(
                        f"信号线 {', '.join(missing_nets)} 未检测到连接至正电源轨的上拉电阻 "
                        f"（挂载器件: {', '.join(d.designator for d in bus.devices) or '无'}）。"
                    ),
                    recommendation=(
                        f"为 {', '.join(missing_nets)} 各增加一颗 4.7kΩ（或 2.2kΩ 高速模式）上拉电阻到 `{target_rail}`。"
                    ),
                    components=[d.designator for d in bus.devices],
                    nets=missing_nets,
                    repair_action=RepairAction(
                        kind="add_i2c_pullup",
                        auto_fixable=True,
                        summary=f"为 {', '.join(missing_nets)} 自动补齐 4.7kΩ 上拉电阻并连接至 {target_rail}",
                        params={
                            "bus_name": bus.bus_name,
                            "missing_nets": missing_nets,
                            "target_rail": target_rail,
                            "resistor_device": "0402WGF4701TCE",
                            "resistor_value": "4.7k",
                        },
                    ),
                )
            )

        # 2. DRV-I2C-003: Duplicate 7-bit I2C addresses on the same bus
        by_addr: Dict[str, List[str]] = {}
        for dev in bus.devices:
            if dev.address_hex:
                by_addr.setdefault(dev.address_hex.lower(), []).append(f"{dev.designator}({dev.device_title})")

        for addr, devs in sorted(by_addr.items()):
            if len(devs) > 1:
                dev_designators = [d.split("(")[0] for d in devs]
                findings.append(
                    ReviewFinding(
                        rule_id="DRV-I2C-003",
                        severity="ERROR",
                        category="I2C",
                        title=f"I2C 总线 `{bus.bus_name}` 存在从设备地址冲突 ({addr})",
                        evidence=f"总线 `{bus.bus_name}` 上多个器件解析到相同 7-bit 地址 `{addr}`: {', '.join(devs)}。",
                        recommendation=(
                            f"修改其中一个器件（如 `{dev_designators[-1]}`）的 ADDR/AD0 电平配置（例如从 GND 改接至 VDD），"
                            "或将其迁移至另一路 I2C 总线。"
                        ),
                        components=dev_designators,
                        nets=[bus.scl_net, bus.sda_net],
                        repair_action=RepairAction(
                            kind="annotate_component",
                            auto_fixable=True,
                            summary=f"在原理图 {dev_designators[-1]} 旁添加 I2C 地址冲突审查标注",
                            params={
                                "component": dev_designators[-1],
                                "text": f"[SchemDTS ERROR DRV-I2C-003] {bus.bus_name} addr {addr} conflict with {dev_designators[0]}! Tie AD0/ADDR high or move bus.",
                            },
                        ),
                    )
                )

        # 3. DRV-I2C-002: Cross-voltage-domain mismatch on I2C bus (skip if level shifter present)
        device_io_mvs: Set[int] = set()
        for dev in bus.devices:
            if dev.io_voltage_mv:
                device_io_mvs.add(dev.io_voltage_mv)
            if (
                not bus.has_level_shifter
                and bus.bus_voltage_mv
                and dev.io_voltage_mv
                and abs(bus.bus_voltage_mv - dev.io_voltage_mv) >= 500
            ):
                findings.append(
                    ReviewFinding(
                        rule_id="DRV-I2C-002",
                        severity="ERROR",
                        category="I2C",
                        title=f"I2C 总线 `{bus.bus_name}` 存在跨电压域电平不匹配（{_fmt_v(bus.bus_voltage_mv)} vs {_fmt_v(dev.io_voltage_mv)}）",
                        evidence=(
                            f"`{bus.bus_name}` 上拉电源域为 {_fmt_v(bus.bus_voltage_mv)}，"
                            f"但器件 `{dev.designator}` ({dev.device_title}) 的 IO 供电域为 {_fmt_v(dev.io_voltage_mv)} "
                            f"（供电轨: {', '.join(dev.supply_rails)}），存在灌电流烧毁 IO 或逻辑门限失效风险。"
                        ),
                        recommendation=(
                            f"增加 I2C 双向电平转换芯片（如 PCA9306 / TXS0102），或将 `{dev.designator}` 迁移到与 {_fmt_v(dev.io_voltage_mv)} 同电压域的 I2C 总线。"
                        ),
                        components=[dev.designator],
                        nets=[bus.scl_net, bus.sda_net, *dev.supply_rails],
                        repair_action=RepairAction(
                            kind="annotate_component",
                            auto_fixable=True,
                            summary=f"在原理图 {dev.designator} 旁添加跨电压域电平冲突标注",
                            params={
                                "component": dev.designator,
                                "text": f"[SchemDTS ERROR DRV-I2C-002] Voltage mismatch: {bus.bus_name} pull-up={_fmt_v(bus.bus_voltage_mv)} vs {dev.designator} IO={_fmt_v(dev.io_voltage_mv)}!",
                            },
                        ),
                    )
                )

        # 3b. DRV-MUX-001: SoC Pinmux group mismatch (e.g. I2C1_SCL_M0 paired with I2C1_SDA_M1)
        if bus.host_scl_mux and bus.host_sda_mux:
            m_scl = re.match(r"I2C(\d+)_SCL(?:_(M\d+))?$", bus.host_scl_mux)
            m_sda = re.match(r"I2C(\d+)_SDA(?:_(M\d+))?$", bus.host_sda_mux)
            if m_scl and m_sda:
                scl_bus_id, scl_mux_grp = m_scl.group(1), m_scl.group(2)
                sda_bus_id, sda_mux_grp = m_sda.group(1), m_sda.group(2)
                host_des = ir.host.designator if ir.host else "U1"
                if scl_bus_id != sda_bus_id or (scl_mux_grp and sda_mux_grp and scl_mux_grp != sda_mux_grp):
                    findings.append(
                        ReviewFinding(
                            rule_id="DRV-MUX-001",
                            severity="ERROR",
                            category="PINMUX",
                            title=f"SoC Pinmux 复用组不匹配：`{bus.host_scl_mux}` 与 `{bus.host_sda_mux}` 无法组合",
                            evidence=(
                                f"总线 `{bus.bus_name}` 在主控 `{host_des}` 上：SCL 连接至 `{bus.host_scl_pin}` ({bus.host_scl_mux})，"
                                f"SDA 连接至 `{bus.host_sda_pin}` ({bus.host_sda_mux})。"
                                "Linux pinctrl 控制器不支持将同一路 I2C 拆分跨不同控制器编号或 M0/M1 复用组，打板后驱动无法初始化该总线。"
                            ),
                            recommendation=(
                                f"将 SCL 与 SDA 调整至同一 I2C 控制器的同一复用组（例如统一使用 `I2C{scl_bus_id}_SCL_{scl_mux_grp or 'M0'}` 与 `I2C{scl_bus_id}_SDA_{scl_mux_grp or 'M0'}`）。"
                            ),
                            components=[host_des],
                            nets=[bus.scl_net, bus.sda_net],
                            repair_action=RepairAction(
                                kind="annotate_component",
                                auto_fixable=True,
                                summary=f"在主控 {host_des} 旁标注 Pinmux 复用组冲突 ({bus.host_scl_mux} vs {bus.host_sda_mux})",
                                params={
                                    "component": host_des,
                                    "text": f"[SchemDTS ERROR DRV-MUX-001] Pinmux mismatch on {bus.bus_name}: {bus.host_scl_mux} vs {bus.host_sda_mux}!",
                                },
                            ),
                        )
                    )

        if not bus.bus_voltage_mv and len(device_io_mvs) > 1 and (max(device_io_mvs) - min(device_io_mvs) >= 500):
            findings.append(
                ReviewFinding(
                    rule_id="DRV-I2C-002",
                    severity="ERROR",
                    category="I2C",
                    title=f"I2C 总线 `{bus.bus_name}` 混挂不同 IO 电压域器件",
                    evidence=(
                        f"同一总线 `{bus.bus_name}` 挂载了不同电压域器件："
                        + ", ".join(f"{d.designator}({_fmt_v(d.io_voltage_mv)})" for d in bus.devices)
                    ),
                    recommendation="按电压域拆分 I2C 总线，或在跨域分支增加电平转换器。",
                    components=[d.designator for d in bus.devices],
                    nets=[bus.scl_net, bus.sda_net],
                )
            )

        # 4. DRV-PWR-002: Device IO voltage outside datasheet limits
        for dev in bus.devices:
            spec = _lookup_known_chip(dev.device_title, KNOWN_I2C_CHIPS)
            if not spec or not dev.io_voltage_mv:
                continue
            vmin = spec.get("io_v_min_mv")
            vmax = spec.get("io_v_max_mv")
            if (vmin and dev.io_voltage_mv < vmin) or (vmax and dev.io_voltage_mv > vmax):
                findings.append(
                    ReviewFinding(
                        rule_id="DRV-PWR-002",
                        severity="ERROR",
                        category="POWER",
                        title=f"器件 `{dev.designator}` ({dev.device_title}) 供电电压超出规格范围",
                        evidence=(
                            f"检测到 IO/主供电为 {_fmt_v(dev.io_voltage_mv)}，超出 datasheet 范围 "
                            f"[{_fmt_v(vmin)}, {_fmt_v(vmax)}]。"
                        ),
                        recommendation=f"将 `{dev.designator}` 电源切换至符合 [{_fmt_v(vmin)}, {_fmt_v(vmax)}] 的电源轨。",
                        components=[dev.designator],
                        nets=list(dev.supply_rails),
                    )
                )

    return findings


def _pin_is_tx(pin_name: str) -> bool:
    u = pin_name.upper()
    return bool(re.search(r"(?:^|/|_)UART\d*_TX(?:$|_|/)|\bTXD\d*\b|\bTX\b", u))


def _pin_is_rx(pin_name: str) -> bool:
    u = pin_name.upper()
    return bool(re.search(r"(?:^|/|_)UART\d*_RX(?:$|_|/)|\bRXD\d*\b|\bRX\b", u))


def _check_uart_rules(project: ParsedProject, ir: HardwareIR) -> List[ReviewFinding]:
    findings: List[ReviewFinding] = []
    for bus in ir.uart_buses:
        if not bus.tx_net or not bus.rx_net:
            continue
        tx_pins = project.nets.get(bus.tx_net).pins if bus.tx_net in project.nets else []
        rx_pins = project.nets.get(bus.rx_net).pins if bus.rx_net in project.nets else []

        # Only check active ICs (designator starting with U), excluding passive headers (J/P/H)
        tx_ic_pins = [r for r in tx_pins if r.designator.upper().startswith("U") and _pin_is_tx(r.pin_name)]
        rx_ic_pins = [r for r in rx_pins if r.designator.upper().startswith("U") and _pin_is_rx(r.pin_name)]

        if len(tx_ic_pins) >= 2 or len(rx_ic_pins) >= 2:
            # Find the peer IC (non-host) to propose swapping its TX/RX nets
            host_des = ir.host.designator if ir.host else ""
            peer_tx = next((r for r in tx_ic_pins if r.designator != host_des), None)
            peer_rx = next((r for r in rx_ic_pins if r.designator != host_des), None)
            involved = sorted({r.designator for r in tx_ic_pins + rx_ic_pins})

            repair: Optional[RepairAction] = None
            if peer_tx and peer_rx and peer_tx.designator == peer_rx.designator:
                repair = RepairAction(
                    kind="swap_uart_nets",
                    auto_fixable=True,
                    summary=f"交叉互换 {peer_tx.designator} 的 {peer_tx.pin_name}/{peer_rx.pin_name} 网络标签",
                    params={
                        "component": peer_tx.designator,
                        "component_id": peer_tx.component_id,
                        "tx_pin_number": peer_tx.pin_number,
                        "rx_pin_number": peer_rx.pin_number,
                        "tx_net": bus.tx_net,
                        "rx_net": bus.rx_net,
                    },
                )

            findings.append(
                ReviewFinding(
                    rule_id="DRV-UART-001",
                    severity="ERROR",
                    category="UART",
                    title=f"UART 总线 `{bus.bus_name}` 存在 TX-TX / RX-RX 未交叉直连",
                    evidence=(
                        f"网络 `{bus.tx_net}` 同时连接了多个 IC 的发送端 "
                        f"({', '.join(f'{r.designator}.{r.pin_name}' for r in tx_ic_pins)})；"
                        f"网络 `{bus.rx_net}` 同时连接了多个 IC 的接收端 "
                        f"({', '.join(f'{r.designator}.{r.pin_name}' for r in rx_ic_pins)})。"
                    ),
                    recommendation="交叉连接双方串口信号：主机 TX → 从端 RXD，主机 RX → 从端 TXD。",
                    components=involved,
                    nets=[bus.tx_net, bus.rx_net],
                    repair_action=repair,
                )
            )
    return findings


def _check_critical_gpio_pins(project: ParsedProject, ir: HardwareIR) -> List[ReviewFinding]:
    findings: List[ReviewFinding] = []
    host_des = ir.host.designator if ir.host else ""

    for comp in project.components.values():
        if not comp.designator.upper().startswith("U") or comp.designator == host_des:
            continue
        # Only inspect active peripherals (skip simple 3-5 pin LDOs unless CE is floating)
        for pin in comp.pins:
            pname = pin.pin_name.upper()
            is_reset = any(tok in pname for tok in ("RSTB", "NRST", "RESET", "RST#"))
            is_enable = pname in ("CE", "EN", "ENABLE")
            if not (is_reset or is_enable):
                continue
            net = project.net_for_pin(comp.designator, pin.pin_number)
            if net is None:
                kind_str = "复位引脚 (RESET)" if is_reset else "使能引脚 (EN/CE)"
                findings.append(
                    ReviewFinding(
                        rule_id="DRV-GPIO-001",
                        severity="ERROR",
                        category="GPIO",
                        title=f"器件 `{comp.designator}` ({comp.device_title}) 关键{kind_str} `{pin.pin_name}` 悬空",
                        evidence=f"`{comp.designator}` 的 Pin {pin.pin_number} (`{pin.pin_name}`) 未连接到任何网络，上电后芯片可能无法退出复位或处于不确定态。",
                        recommendation=f"将 `{comp.designator}.{pin.pin_name}` 连接至主控 GPIO（并在 `.dtsi` 中声明 `reset-gpios`/`enable-gpios`），或按规格书做确定电平上下拉。",
                        components=[comp.designator],
                        nets=[],
                        repair_action=RepairAction(
                            kind="annotate_component",
                            auto_fixable=True,
                            summary=f"在原理图 {comp.designator} 旁添加关键引脚悬空标注",
                            params={
                                "component": comp.designator,
                                "text": f"[SchemDTS ERROR DRV-GPIO-001] Floating critical pin {comp.designator}.{pin.pin_number} ({pin.pin_name})!",
                            },
                        ),
                    )
                )
    return findings


def _check_power_rails(project: ParsedProject, ir: HardwareIR) -> List[ReviewFinding]:
    findings: List[ReviewFinding] = []
    for rail_name, rail in sorted(ir.power_rails.items()):
        if rail.is_ground:
            continue

        # DRV-PWR-003: LDO / Regulator dropout headroom check
        if (
            rail.regulator_designator
            and rail.source_voltage_mv is not None
            and rail.voltage_mv is not None
            and rail.dropout_mv is not None
        ):
            required_vin = rail.voltage_mv + rail.dropout_mv
            if rail.source_voltage_mv < required_vin:
                findings.append(
                    ReviewFinding(
                        rule_id="DRV-PWR-003",
                        severity="ERROR",
                        category="POWER",
                        title=f"稳压器 `{rail.regulator_designator}` ({rail.regulator_device}) 输入压差不足",
                        evidence=(
                            f"`{rail.regulator_designator}` 输出 `{rail_name}` ({_fmt_v(rail.voltage_mv)})，"
                            f"最小压差 (Dropout) 为 {_fmt_v(rail.dropout_mv)}，要求输入电压 ≥ {_fmt_v(required_vin)}；"
                            f"但当前上游输入 `{rail.source_rail}` 仅为 {_fmt_v(rail.source_voltage_mv)}，无法正常稳压。"
                        ),
                        recommendation=(
                            f"将 `{rail.regulator_designator}` 替换为低压差 LDO（如 ME6211 / RT9193，压差 ~0.2V），"
                            f"或将其输入改接至更高上游电源轨（如 `VBUS_5V`）。"
                        ),
                        components=[rail.regulator_designator],
                        nets=[rail.source_rail or "", rail_name],
                        repair_action=RepairAction(
                            kind="annotate_component",
                            auto_fixable=True,
                            summary=f"在稳压器 {rail.regulator_designator} 旁标注压差不足风险",
                            params={
                                "component": rail.regulator_designator,
                                "text": f"[SchemDTS ERROR DRV-PWR-003] LDO dropout violation: Vin={_fmt_v(rail.source_voltage_mv)} < Vout({_fmt_v(rail.voltage_mv)})+Vdrop({_fmt_v(rail.dropout_mv)})!",
                            },
                        ),
                    )
                )

        # DRV-PWR-004: Missing decoupling capacitor on active IC power rail (WARNING)
        active_ic_consumers = [c for c in rail.consumers if c.upper().startswith("U")]
        if active_ic_consumers and not rail.decoupling_caps:
            findings.append(
                ReviewFinding(
                    rule_id="DRV-PWR-004",
                    severity="WARNING",
                    category="POWER",
                    title=f"电源轨 `{rail_name}` 缺少去耦电容",
                    evidence=(
                        f"电源轨 `{rail_name}` 为 {len(active_ic_consumers)} 颗芯片（{', '.join(active_ic_consumers[:6])}）供电，"
                        "但未检测到跨接至 GND 的去耦电容（如 100nF / 1uF）。"
                    ),
                    recommendation=f"在每颗芯片的 `{rail_name}` 电源引脚附近放置 100nF (0402) 陶瓷去耦电容并就近接地。",
                    components=active_ic_consumers,
                    nets=[rail_name],
                )
            )

        if rail.regulator_designator:
            continue
        # Allow typical external power input rails (VBUS_5V, VBAT, VIN, etc.)
        if any(hint in rail_name.upper() for hint in EXTERNAL_INPUT_RAIL_HINTS):
            continue
        # Also allow if connected to a connector (J*/P*/CN*)
        has_connector = any(c.upper().startswith(("J", "P", "CN", "USB")) for c in rail.consumers)
        if has_connector:
            continue

        findings.append(
            ReviewFinding(
                rule_id="DRV-PWR-001",
                severity="ERROR",
                category="POWER",
                title=f"电源轨 `{rail_name}` 缺少稳压源或外部供电输入",
                evidence=(
                    f"电源网络 `{rail_name}`（目标电压 {_fmt_v(rail.voltage_mv)}）被器件 "
                    f"{', '.join(rail.consumers)} 使用，但原理图中既无 LDO/DC-DC 输出驱动，也未接入外部电源连接器。"
                ),
                recommendation=(
                    f"核对 `{rail_name}` 是否存在网络名拼写错误（例如本应为 `VCC_3V3` 或 `VDD_1V8`），"
                    f"或补充对应的 LDO/PMIC 供电回路。"
                ),
                components=list(rail.consumers),
                nets=[rail_name],
                repair_action=RepairAction(
                    kind="annotate_component",
                    auto_fixable=True,
                    summary=f"在负载器件 {rail.consumers[0] if rail.consumers else 'schematic'} 旁标注缺失电源轨 {rail_name}",
                    params={
                        "component": rail.consumers[0] if rail.consumers else "",
                        "text": f"[SchemDTS ERROR DRV-PWR-001] Power rail {rail_name} has NO regulator/input source!",
                    },
                ),
            )
        )
    return findings


def _check_usb_esd(ir: HardwareIR) -> List[ReviewFinding]:
    findings: List[ReviewFinding] = []
    for usb in ir.usb_interfaces:
        if not usb.has_esd_protection:
            findings.append(
                ReviewFinding(
                    rule_id="DRV-USB-001",
                    severity="WARNING",
                    category="ESD",
                    title=f"USB 差分接口 `{usb.name}` 缺少 ESD / TVS 静电保护器件",
                    evidence=f"检测到差分信号 `{usb.dp_net}` / `{usb.dm_net}`，但未发现并联的 ESD/TVS 保护芯片（如 USBLC6-2SC6 / SRV05-4）。",
                    recommendation=f"在 `{usb.dp_net}` 与 `{usb.dm_net}` 靠近连接器端增加低结电容（<1pF）ESD 保护器件。",
                    components=[],
                    nets=[usb.dp_net, usb.dm_net],
                )
            )
    return findings


def review_hardware(project: ParsedProject, ir: HardwareIR) -> ReviewReport:
    """Run all driver-grade hardware review checks and return a ReviewReport."""
    findings: List[ReviewFinding] = []
    findings.extend(_check_i2c_rules(project, ir))
    findings.extend(_check_uart_rules(project, ir))
    findings.extend(_check_critical_gpio_pins(project, ir))
    findings.extend(_check_power_rails(project, ir))
    findings.extend(_check_usb_esd(ir))

    severity_rank = {"ERROR": 0, "WARNING": 1}
    findings.sort(key=lambda f: (severity_rank.get(f.severity, 9), f.rule_id, ",".join(f.components)))
    return ReviewReport(project_name=ir.project_name, findings=findings)


def format_review_markdown(report: ReviewReport) -> str:
    """Render a ReviewReport as a concise, actionable Markdown report."""
    lines: List[str] = [
        f"# SchemDTS 驱动级「防炸板」审查报告 — `{report.project_name}`",
        "",
        f"- **严重错误 (ERROR)**：`{report.error_count}`",
        f"- **警告 (WARNING)**：`{report.warning_count}`",
        f"- **支持 CLI 自动修复/标注**：`{report.auto_fixable_count}`",
        "",
    ]
    if not report.findings:
        lines.append("✅ 未发现驱动级硬件风险，所有检查规则全部通过！")
        return "\n".join(lines) + "\n"

    for idx, f in enumerate(report.findings, start=1):
        icon = "🔴" if f.severity == "ERROR" else "🟡"
        lines.extend(
            [
                f"## {idx}. {icon} [{f.rule_id}] {f.title}",
                f"- **级别 / 类别**：`{f.severity}` / `{f.category}`",
                f"- **涉及器件**：{', '.join(f'`{c}`' for c in f.components) or '无'}",
                f"- **涉及网络**：{', '.join(f'`{n}`' for n in f.nets) or '无'}",
                f"- **证据链**：{f.evidence}",
                f"- **修复建议**：{f.recommendation}",
            ]
        )
        if f.repair_action:
            lines.append(f"- **自动修复动作**：`{f.repair_action.kind}` — {f.repair_action.summary}")
        lines.append("")

    return "\n".join(lines)
