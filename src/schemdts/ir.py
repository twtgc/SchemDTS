"""Hardware Intermediate Representation (Hardware IR) for embedded/Linux bring-up.

Transforms raw schematic components and nets into driver-meaningful concepts:
- Power rails & voltage regulators (power tree)
- Host SoC / MCU & Pinmux/GPIO decoding (e.g. Rockchip GPIO0_A5)
- I2C / SPI / UART bus topologies, pull-up resistors, and inferred I2C addresses
- Peripheral interrupt / reset / enable GPIO bindings
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from .eprj3_parser import ComponentInstance, NetPinRef, ParsedProject


@dataclass
class GpioBinding:
    role: str  # e.g. "irq", "reset", "enable", "cs"
    net_name: str
    host_designator: str
    host_pin_number: str
    host_pin_name: str
    gpio_label: str  # e.g. "GPIO0_A2"
    bank: Optional[int] = None
    pin_index: Optional[int] = None  # 0..31 within bank (A0=0 .. D7=31)
    active_low: bool = False
    dts_macro: Optional[str] = None  # e.g. "<&gpio0 RK_PA2 IRQ_TYPE_EDGE_FALLING>"


@dataclass
class PowerRail:
    net_name: str
    voltage_mv: Optional[int]  # e.g. 1800, 3300, 5000, 0 for GND
    is_ground: bool = False
    regulator_designator: Optional[str] = None
    regulator_device: Optional[str] = None
    source_rail: Optional[str] = None
    consumers: List[str] = field(default_factory=list)


@dataclass
class PullupInfo:
    resistor_designator: str
    resistor_value: str
    net_name: str
    rail_name: str
    rail_voltage_mv: Optional[int]


@dataclass
class I2cDeviceNode:
    designator: str
    device_title: str
    compatible: str
    dts_node_name: str
    address_hex: Optional[str]
    address_source: str  # e.g. "AD0=GND", "default"
    supply_rails: List[str] = field(default_factory=list)
    io_voltage_mv: Optional[int] = None
    gpios: List[GpioBinding] = field(default_factory=list)


@dataclass
class I2cBus:
    bus_name: str  # e.g. "i2c1"
    scl_net: str
    sda_net: str
    host_scl_pin: Optional[str] = None
    host_sda_pin: Optional[str] = None
    scl_pullups: List[PullupInfo] = field(default_factory=list)
    sda_pullups: List[PullupInfo] = field(default_factory=list)
    bus_voltage_mv: Optional[int] = None
    devices: List[I2cDeviceNode] = field(default_factory=list)


@dataclass
class SpiDeviceNode:
    designator: str
    device_title: str
    compatible: str
    dts_node_name: str
    cs_net: Optional[str] = None
    cs_index: int = 0
    max_freq_hz: int = 24000000
    supply_rails: List[str] = field(default_factory=list)


@dataclass
class SpiBus:
    bus_name: str  # e.g. "spi0"
    clk_net: Optional[str] = None
    mosi_net: Optional[str] = None
    miso_net: Optional[str] = None
    cs_nets: List[str] = field(default_factory=list)
    host_pins: Dict[str, str] = field(default_factory=dict)  # signal -> "pinNum (pinName)"
    devices: List[SpiDeviceNode] = field(default_factory=list)


@dataclass
class UartBus:
    bus_name: str  # e.g. "uart0"
    tx_net: Optional[str] = None
    rx_net: Optional[str] = None
    host_tx_pin: Optional[str] = None
    host_rx_pin: Optional[str] = None
    endpoints: List[str] = field(default_factory=list)


@dataclass
class HostController:
    designator: str
    device_title: str
    family: str  # e.g. "rockchip", "esp32", "stm32", "generic"
    compatible: str
    pin_count: int


@dataclass
class HardwareIR:
    project_name: str
    sheets: List[str]
    host: Optional[HostController]
    power_rails: Dict[str, PowerRail] = field(default_factory=dict)
    i2c_buses: List[I2cBus] = field(default_factory=list)
    spi_buses: List[SpiBus] = field(default_factory=list)
    uart_buses: List[UartBus] = field(default_factory=list)
    component_count: int = 0
    net_count: int = 0


# Known embedded/Android peripheral knowledge table (deterministic baseline;
# extended at runtime by LLM semantic recognizer for unknown chips).
KNOWN_I2C_CHIPS: Dict[str, Dict[str, Any]] = {
    "GT911": {
        "compatible": "goodix,gt911",
        "node_prefix": "touchscreen",
        "default_addr": "0x5d",
        "alt_addr": "0x14",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3300,
    },
    "ICM-42688": {
        "compatible": "invensense,icm42688p",
        "node_prefix": "imu",
        "addr_pin_keywords": ("AD0", "SDO"),
        "addr_low": "0x68",
        "addr_high": "0x69",
        "io_v_min_mv": 1710,
        "io_v_max_mv": 3600,
    },
    "MPU6050": {
        "compatible": "invensense,mpu6050",
        "node_prefix": "imu",
        "addr_pin_keywords": ("AD0",),
        "addr_low": "0x68",
        "addr_high": "0x69",
        "io_v_min_mv": 1800,
        "io_v_max_mv": 3460,
    },
    "BH1750": {
        "compatible": "rohm,bh1750",
        "node_prefix": "light-sensor",
        "addr_pin_keywords": ("ADDR",),
        "addr_low": "0x23",
        "addr_high": "0x5c",
        "io_v_min_mv": 2400,
        "io_v_max_mv": 3600,
    },
    "STK3311": {
        "compatible": "sensortek,stk3311",
        "node_prefix": "light-sensor",
        "default_addr": "0x48",
        "io_v_min_mv": 1700,
        "io_v_max_mv": 3600,
    },
    "AT24C": {
        "compatible": "atmel,24c02",
        "node_prefix": "eeprom",
        "default_addr": "0x50",
        "io_v_min_mv": 1700,
        "io_v_max_mv": 5500,
    },
}

KNOWN_SPI_CHIPS: Dict[str, Dict[str, Any]] = {
    "W25Q64": {
        "compatible": "winbond,w25q64",
        "fallback_compatible": "jedec,spi-nor",
        "node_prefix": "flash",
        "max_freq_hz": 50000000,
    },
    "W25Q128": {
        "compatible": "winbond,w25q128",
        "fallback_compatible": "jedec,spi-nor",
        "node_prefix": "flash",
        "max_freq_hz": 50000000,
    },
}

KNOWN_REGULATORS: Dict[str, int] = {
    "AMS1117-3.3": 3300,
    "AMS1117-1.8": 1800,
    "ME6211C18": 1800,
    "ME6211C33": 3300,
    "RT9193-18": 1800,
    "RT9193-33": 3300,
}


def infer_voltage_mv(net_name: str) -> Optional[int]:
    """Infer nominal voltage in millivolts from a net name (e.g. VDD_1V8 -> 1800)."""
    upper = net_name.upper()
    if upper in ("GND", "DGND", "AGND", "VSS", "PGND", "AVSS", "DVSS"):
        return 0
    m = re.search(r"(\d+)V(\d+)", upper)
    if m:
        volts = int(m.group(1))
        frac_str = m.group(2)
        frac = int(frac_str) * (1000 // (10 ** len(frac_str)))
        return volts * 1000 + frac
    m2 = re.search(r"(?:^|[_+-])(\d+(?:\.\d+)?)V(?:$|[_+-])", upper)
    if m2:
        return int(round(float(m2.group(1)) * 1000))
    return None


def is_ground_net(net_name: str) -> bool:
    upper = net_name.upper()
    return upper in ("GND", "DGND", "AGND", "VSS", "PGND", "AVSS", "DVSS") or upper.endswith("_GND")


def is_power_net(net_name: str) -> bool:
    upper = net_name.upper()
    if is_ground_net(upper):
        return True
    if infer_voltage_mv(upper) is not None:
        return True
    return any(tok in upper for tok in ("VCC", "VDD", "VBUS", "VBAT", "VSYS", "AVDD", "DVDD", "PWR"))


def _is_resistor(comp: ComponentInstance) -> bool:
    return comp.designator.upper().startswith("R") and not comp.designator.upper().startswith("RN")


def _is_regulator(comp: ComponentInstance) -> bool:
    upper = f"{comp.device_title} {comp.name}".upper()
    if any(k in upper for k in KNOWN_REGULATORS):
        return True
    pin_names = {p.pin_name.upper() for p in comp.pins}
    return ("VIN" in pin_names and "VOUT" in pin_names)


def _decode_rockchip_gpio(pin_name: str) -> Tuple[Optional[str], Optional[int], Optional[int], Optional[str]]:
    """Decode Rockchip pinmux name like `.../GPIO0_A2_d` -> ('GPIO0_A2', 0, 2, 'RK_PA2')."""
    m = re.search(r"GPIO(\d+)_([A-D])(\d)", pin_name.upper())
    if not m:
        return (None, None, None, None)
    bank = int(m.group(1))
    group = m.group(2)
    idx = int(m.group(3))
    pin_index = (ord(group) - ord("A")) * 8 + idx
    return (f"GPIO{bank}_{group}{idx}", bank, pin_index, f"RK_P{group}{idx}")


def _decode_generic_gpio(pin_name: str) -> Tuple[Optional[str], Optional[int], Optional[int], Optional[str]]:
    rk = _decode_rockchip_gpio(pin_name)
    if rk[0]:
        return rk
    # STM32 style: PA5 / PB12
    m_stm = re.search(r"\bP([A-K])(\d{1,2})\b", pin_name.upper())
    if m_stm:
        bank = ord(m_stm.group(1)) - ord("A")
        idx = int(m_stm.group(2))
        return (f"P{m_stm.group(1)}{idx}", bank, idx, str(idx))
    # ESP32 / generic GPIO<N> or IO<N>
    m_gen = re.search(r"\b(?:GPIO|IO)(\d{1,2})\b", pin_name.upper())
    if m_gen:
        idx = int(m_gen.group(1))
        return (f"GPIO{idx}", 0, idx, str(idx))
    return (None, None, None, None)


def _identify_host(project: ParsedProject) -> Optional[HostController]:
    best: Optional[ComponentInstance] = None
    best_score = -1
    for comp in project.components.values():
        if not comp.designator.upper().startswith("U"):
            continue
        score = len(comp.pins)
        if any(re.search(r"\b(?:GPIO|IO)\d+", p.pin_name.upper()) for p in comp.pins):
            score += 500
        if score > best_score:
            best_score = score
            best = comp

    if not best:
        return None

    title_u = best.device_title.upper()
    if any(k in title_u for k in ("RV1106", "RK35", "RK33", "RV1126")):
        family = "rockchip"
        compat = f"rockchip,{best.device_title.lower()}"
    elif "ESP32" in title_u:
        family = "esp32"
        compat = f"espressif,{best.device_title.lower()}"
    elif "STM32" in title_u:
        family = "stm32"
        compat = f"st,{best.device_title.lower()}"
    else:
        family = "generic"
        compat = f"vendor,{best.device_title.lower()}"

    return HostController(
        designator=best.designator,
        device_title=best.device_title,
        family=family,
        compatible=compat,
        pin_count=len(best.pins),
    )


def _extract_power_rails(project: ParsedProject) -> Dict[str, PowerRail]:
    rails: Dict[str, PowerRail] = {}
    for net_name, net in project.nets.items():
        if not is_power_net(net_name):
            continue
        gnd = is_ground_net(net_name)
        vmv = 0 if gnd else infer_voltage_mv(net_name)
        consumers = sorted({ref.designator for ref in net.pins if ref.designator})
        rails[net_name] = PowerRail(
            net_name=net_name,
            voltage_mv=vmv,
            is_ground=gnd,
            consumers=consumers,
        )

    # Link regulators (VIN -> VOUT)
    for comp in project.components.values():
        if not _is_regulator(comp):
            continue
        vin_net: Optional[str] = None
        vout_net: Optional[str] = None
        for p in comp.pins:
            pnet = project.net_for_pin(comp.designator, p.pin_number)
            if not pnet:
                continue
            pname = p.pin_name.upper()
            if "VIN" in pname or pname == "IN":
                vin_net = pnet
            elif "VOUT" in pname or pname == "OUT":
                vout_net = pnet
        if vout_net and vout_net in rails:
            rail = rails[vout_net]
            rail.regulator_designator = comp.designator
            rail.regulator_device = comp.device_title
            rail.source_rail = vin_net
            if rail.voltage_mv is None:
                for key, mv in KNOWN_REGULATORS.items():
                    if key in comp.device_title.upper():
                        rail.voltage_mv = mv
                        break
    return rails


def _find_pullups_for_net(
    project: ParsedProject,
    net_name: str,
    power_rails: Dict[str, PowerRail],
) -> List[PullupInfo]:
    net = project.nets.get(net_name)
    if not net:
        return []
    pullups: List[PullupInfo] = []
    for ref in net.pins:
        comp = project.components.get(ref.component_id)
        if not comp or not _is_resistor(comp):
            continue
        # Check the other pin(s) of the resistor
        for other_pin in comp.pins:
            if other_pin.pin_number == ref.pin_number:
                continue
            other_net = project.net_for_pin(comp.designator, other_pin.pin_number)
            if other_net and other_net in power_rails and not power_rails[other_net].is_ground:
                rail = power_rails[other_net]
                pullups.append(
                    PullupInfo(
                        resistor_designator=comp.designator,
                        resistor_value=comp.value or comp.device_title,
                        net_name=net_name,
                        rail_name=other_net,
                        rail_voltage_mv=rail.voltage_mv,
                    )
                )
    return pullups


def _lookup_known_chip(device_title: str, table: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    upper = device_title.upper()
    for key, spec in table.items():
        if key in upper:
            return spec
    return None


def _component_supply_rails(
    project: ParsedProject,
    comp: ComponentInstance,
    power_rails: Dict[str, PowerRail],
) -> Tuple[List[str], Optional[int]]:
    rails_used: List[str] = []
    io_voltage_mv: Optional[int] = None
    for p in comp.pins:
        pnet = project.net_for_pin(comp.designator, p.pin_number)
        if not pnet or pnet not in power_rails or power_rails[pnet].is_ground:
            continue
        pname = p.pin_name.upper()
        if any(k in pname for k in ("VDD", "VCC", "VIO", "AVDD", "DVDD", "PWR")):
            if pnet not in rails_used:
                rails_used.append(pnet)
            if "VDDIO" in pname or "VIO" in pname:
                io_voltage_mv = power_rails[pnet].voltage_mv
    if io_voltage_mv is None and rails_used:
        # Fallback to lowest positive rail connected to VCC/VDD pins
        voltages = [power_rails[r].voltage_mv for r in rails_used if power_rails[r].voltage_mv]
        if voltages:
            io_voltage_mv = min(voltages)
    return rails_used, io_voltage_mv


def _infer_i2c_address(
    project: ParsedProject,
    comp: ComponentInstance,
    spec: Optional[Dict[str, Any]],
    power_rails: Dict[str, PowerRail],
) -> Tuple[Optional[str], str]:
    if not spec:
        return (None, "unknown")
    keywords = spec.get("addr_pin_keywords")
    if keywords:
        for p in comp.pins:
            pname = p.pin_name.upper()
            if any(kw in pname for kw in keywords):
                pnet = project.net_for_pin(comp.designator, p.pin_number)
                if pnet:
                    if is_ground_net(pnet):
                        return (spec.get("addr_low"), f"{p.pin_name}={pnet}")
                    if pnet in power_rails and not power_rails[pnet].is_ground:
                        return (spec.get("addr_high"), f"{p.pin_name}={pnet}")
    if "default_addr" in spec:
        return (spec["default_addr"], "default")
    return (spec.get("addr_low"), "default-low")


def _extract_peripheral_gpios(
    project: ParsedProject,
    comp: ComponentInstance,
    host: Optional[HostController],
) -> List[GpioBinding]:
    if not host:
        return []
    bindings: List[GpioBinding] = []
    for p in comp.pins:
        pname = p.pin_name.upper()
        role: Optional[str] = None
        active_low = False
        if "INT" in pname or "IRQ" in pname:
            role = "irq"
            active_low = "#" in pname or pname.endswith("_N")
        elif "RST" in pname or "RESET" in pname:
            role = "reset"
            active_low = "#" in pname or "RSTB" in pname or "NRST" in pname or pname.endswith("_N")
        elif pname in ("CE", "EN", "ENABLE", "SHDN", "PWDN"):
            role = "enable"
            active_low = "#" in pname or pname.endswith("_N")

        if not role:
            continue

        pnet = project.net_for_pin(comp.designator, p.pin_number)
        if not pnet:
            continue
        if pnet.upper().endswith("_N") or pnet.upper().endswith("_L"):
            active_low = True

        net = project.nets.get(pnet)
        if not net:
            continue
        for ref in net.pins:
            if ref.designator != host.designator:
                continue
            gpio_label, bank, pin_idx, pin_macro = _decode_generic_gpio(ref.pin_name)
            dts_macro: Optional[str] = None
            if host.family == "rockchip" and bank is not None and pin_macro:
                if role == "irq":
                    flag = "IRQ_TYPE_EDGE_FALLING"
                else:
                    flag = "GPIO_ACTIVE_LOW" if active_low else "GPIO_ACTIVE_HIGH"
                dts_macro = f"<&gpio{bank} {pin_macro} {flag}>"
            elif bank is not None and pin_idx is not None:
                flag = "GPIO_ACTIVE_LOW" if active_low else "GPIO_ACTIVE_HIGH"
                dts_macro = f"<&gpio{bank} {pin_idx} {flag}>"

            bindings.append(
                GpioBinding(
                    role=role,
                    net_name=pnet,
                    host_designator=host.designator,
                    host_pin_number=ref.pin_number,
                    host_pin_name=ref.pin_name,
                    gpio_label=gpio_label or ref.pin_name,
                    bank=bank,
                    pin_index=pin_idx,
                    active_low=active_low,
                    dts_macro=dts_macro,
                )
            )
    return bindings


def _extract_i2c_buses(
    project: ParsedProject,
    host: Optional[HostController],
    power_rails: Dict[str, PowerRail],
) -> List[I2cBus]:
    # Group candidate SCL/SDA nets by bus prefix (e.g. I2C1_SCL & I2C1_SDA -> i2c1)
    bus_nets: Dict[str, Dict[str, str]] = {}
    for net_name in project.nets:
        m = re.match(r"^(I2C\d*)[_-]?(SCL|SDA)\b", net_name.upper())
        if m:
            bname = m.group(1).lower()
            sig = m.group(2).lower()
            bus_nets.setdefault(bname, {})[sig] = net_name

    buses: List[I2cBus] = []
    for bname, sigs in sorted(bus_nets.items()):
        scl_net = sigs.get("scl")
        sda_net = sigs.get("sda")
        if not scl_net or not sda_net:
            continue

        scl_pullups = _find_pullups_for_net(project, scl_net, power_rails)
        sda_pullups = _find_pullups_for_net(project, sda_net, power_rails)

        bus_voltage_mv: Optional[int] = None
        for pu in scl_pullups + sda_pullups:
            if pu.rail_voltage_mv:
                bus_voltage_mv = pu.rail_voltage_mv
                break

        scl_pins = project.nets[scl_net].pins
        sda_pins = project.nets[sda_net].pins
        scl_comps = {r.component_id: r for r in scl_pins}
        sda_comps = {r.component_id: r for r in sda_pins}

        host_scl_pin: Optional[str] = None
        host_sda_pin: Optional[str] = None
        devices: List[I2cDeviceNode] = []

        for cid in sorted(set(scl_comps) & set(sda_comps)):
            comp = project.components.get(cid)
            if not comp or _is_resistor(comp):
                continue
            if host and comp.designator == host.designator:
                host_scl_pin = f"{scl_comps[cid].pin_number} ({scl_comps[cid].pin_name})"
                host_sda_pin = f"{sda_comps[cid].pin_number} ({sda_comps[cid].pin_name})"
                continue

            spec = _lookup_known_chip(comp.device_title, KNOWN_I2C_CHIPS)
            addr_hex, addr_src = _infer_i2c_address(project, comp, spec, power_rails)
            supply_rails, io_mv = _component_supply_rails(project, comp, power_rails)
            gpios = _extract_peripheral_gpios(project, comp, host)

            compatible = spec["compatible"] if spec else f"generic,{re.sub(r'[^a-z0-9]+', '-', comp.device_title.lower()).strip('-')}"
            node_prefix = spec["node_prefix"] if spec else "i2c-device"
            addr_clean = addr_hex[2:] if addr_hex and addr_hex.startswith("0x") else "00"
            dts_node_name = f"{node_prefix}@{addr_clean}"

            devices.append(
                I2cDeviceNode(
                    designator=comp.designator,
                    device_title=comp.device_title,
                    compatible=compatible,
                    dts_node_name=dts_node_name,
                    address_hex=addr_hex,
                    address_source=addr_src,
                    supply_rails=supply_rails,
                    io_voltage_mv=io_mv,
                    gpios=gpios,
                )
            )

        buses.append(
            I2cBus(
                bus_name=bname,
                scl_net=scl_net,
                sda_net=sda_net,
                host_scl_pin=host_scl_pin,
                host_sda_pin=host_sda_pin,
                scl_pullups=scl_pullups,
                sda_pullups=sda_pullups,
                bus_voltage_mv=bus_voltage_mv,
                devices=sorted(devices, key=lambda d: d.designator),
            )
        )
    return buses


def _extract_spi_buses(
    project: ParsedProject,
    host: Optional[HostController],
    power_rails: Dict[str, PowerRail],
) -> List[SpiBus]:
    bus_nets: Dict[str, Dict[str, Any]] = {}
    for net_name in project.nets:
        u = net_name.upper()
        m = re.match(r"^(SPI\d*)[_-]?(CLK|SCLK|SCK|MOSI|MISO|CS\d*(?:_N)?)\b", u)
        if not m:
            continue
        bname = m.group(1).lower()
        sig = m.group(2)
        entry = bus_nets.setdefault(bname, {"cs": []})
        if sig in ("CLK", "SCLK", "SCK"):
            entry["clk"] = net_name
        elif sig == "MOSI":
            entry["mosi"] = net_name
        elif sig == "MISO":
            entry["miso"] = net_name
        elif sig.startswith("CS"):
            entry["cs"].append(net_name)

    buses: List[SpiBus] = []
    for bname, sigs in sorted(bus_nets.items()):
        clk_net = sigs.get("clk")
        mosi_net = sigs.get("mosi")
        miso_net = sigs.get("miso")
        cs_nets = sorted(sigs.get("cs", []))
        if not clk_net:
            continue

        clk_comps = {r.component_id for r in project.nets[clk_net].pins}
        host_pins: Dict[str, str] = {}
        if host:
            for sig_key, net_candidate in (
                ("clk", clk_net),
                ("mosi", mosi_net),
                ("miso", miso_net),
                ("cs0", cs_nets[0] if cs_nets else None),
            ):
                if net_candidate and net_candidate in project.nets:
                    for ref in project.nets[net_candidate].pins:
                        if ref.designator == host.designator:
                            host_pins[sig_key] = f"{ref.pin_number} ({ref.pin_name})"
                            break
        devices: List[SpiDeviceNode] = []
        for cid in sorted(clk_comps):
            comp = project.components.get(cid)
            if not comp or _is_resistor(comp):
                continue
            if host and comp.designator == host.designator:
                continue
            cs_net: Optional[str] = None
            cs_idx = 0
            for idx, candidate_cs in enumerate(cs_nets):
                if any(r.component_id == cid for r in project.nets[candidate_cs].pins):
                    cs_net = candidate_cs
                    cs_idx = idx
                    break
            spec = _lookup_known_chip(comp.device_title, KNOWN_SPI_CHIPS)
            compat = (
                f"{spec['compatible']}\", \"{spec['fallback_compatible']}"
                if spec and "fallback_compatible" in spec
                else (spec["compatible"] if spec else f"generic,{comp.device_title.lower()}")
            )
            prefix = spec["node_prefix"] if spec else "spi-device"
            supply_rails, _ = _component_supply_rails(project, comp, power_rails)
            devices.append(
                SpiDeviceNode(
                    designator=comp.designator,
                    device_title=comp.device_title,
                    compatible=compat,
                    dts_node_name=f"{prefix}@{cs_idx}",
                    cs_net=cs_net,
                    cs_index=cs_idx,
                    max_freq_hz=spec["max_freq_hz"] if spec else 10000000,
                    supply_rails=supply_rails,
                )
            )
        buses.append(
            SpiBus(
                bus_name=bname,
                clk_net=clk_net,
                mosi_net=mosi_net,
                miso_net=miso_net,
                cs_nets=cs_nets,
                host_pins=host_pins,
                devices=devices,
            )
        )
    return buses


def _extract_uart_buses(
    project: ParsedProject,
    host: Optional[HostController],
) -> List[UartBus]:
    bus_nets: Dict[str, Dict[str, str]] = {}
    for net_name in project.nets:
        m = re.match(r"^(UART\d*)[_-]?(TX|RX)\b", net_name.upper())
        if m:
            bus_nets.setdefault(m.group(1).lower(), {})[m.group(2).lower()] = net_name

    buses: List[UartBus] = []
    for bname, sigs in sorted(bus_nets.items()):
        tx_net = sigs.get("tx")
        rx_net = sigs.get("rx")
        host_tx_pin: Optional[str] = None
        host_rx_pin: Optional[str] = None
        endpoints: Set[str] = set()

        if tx_net and tx_net in project.nets:
            for ref in project.nets[tx_net].pins:
                if host and ref.designator == host.designator:
                    host_tx_pin = f"{ref.pin_number} ({ref.pin_name})"
                elif ref.designator:
                    endpoints.add(f"{ref.designator} ({ref.device_title})")
        if rx_net and rx_net in project.nets:
            for ref in project.nets[rx_net].pins:
                if host and ref.designator == host.designator:
                    host_rx_pin = f"{ref.pin_number} ({ref.pin_name})"
                elif ref.designator:
                    endpoints.add(f"{ref.designator} ({ref.device_title})")

        buses.append(
            UartBus(
                bus_name=bname,
                tx_net=tx_net,
                rx_net=rx_net,
                host_tx_pin=host_tx_pin,
                host_rx_pin=host_rx_pin,
                endpoints=sorted(endpoints),
            )
        )
    return buses


def build_hardware_ir(project: ParsedProject) -> HardwareIR:
    """Build the semantic HardwareIR from a parsed eprj3 schematic project."""
    host = _identify_host(project)
    power_rails = _extract_power_rails(project)
    i2c_buses = _extract_i2c_buses(project, host, power_rails)
    spi_buses = _extract_spi_buses(project, host, power_rails)
    uart_buses = _extract_uart_buses(project, host)

    return HardwareIR(
        project_name=project.name,
        sheets=list(project.sheets),
        host=host,
        power_rails=power_rails,
        i2c_buses=i2c_buses,
        spi_buses=spi_buses,
        uart_buses=uart_buses,
        component_count=len(project.components),
        net_count=len(project.nets),
    )
