"""Linux / Android ADB on-target Bring-up verification script generator.

Bridges JLCEDA Pro (.eprj3) schematics all the way to live hardware bring-up:
generates a self-contained POSIX `sh` script (`bringup_verify.sh`, compatible
with Android Toybox & Linux BusyBox) that verifies:
  1. Regulator output voltages vs. schematic power tree (+/-5% tolerance)
  2. I2C slave presence via `i2cdetect` (accepting both ACK and kernel-bound `UU`)
  3. Linux driver probe binding under `/sys/bus/i2c/devices/` & `/proc/interrupts`
  4. SPI NOR Flash (`/dev/mtd*`) and UART console (`/dev/ttyS*`) device nodes
"""

from __future__ import annotations

import re
from typing import List

from .ir import HardwareIR


def _bus_number(bus_name: str) -> str:
    m = re.search(r"(\d+)$", bus_name)
    return m.group(1) if m else "0"


def generate_adb_bringup_script(ir: HardwareIR) -> str:
    """Generate a POSIX shell script runnable via `adb shell sh bringup_verify.sh`."""
    host_desc = f"{ir.host.device_title} ({ir.host.family})" if ir.host else "Generic Linux/Android"
    lines: List[str] = [
        "#!/bin/sh",
        "# =============================================================================",
        f"# SchemDTS On-Target Hardware Bring-up Verifier — {ir.project_name}",
        f"# Host SoC/MCU : {host_desc}",
        "# Usage (Android): adb push bringup_verify.sh /data/local/tmp/ && \\",
        "#                  adb shell sh /data/local/tmp/bringup_verify.sh",
        "# Usage (Linux)  : sh bringup_verify.sh",
        "# =============================================================================",
        "",
        "PASS=0",
        "WARN=0",
        "FAIL=0",
        "",
        "pass() { PASS=$((PASS + 1)); printf '[PASS] %s\\n' \"$1\"; }",
        "warn() { WARN=$((WARN + 1)); printf '[WARN] %s\\n' \"$1\"; }",
        "fail() { FAIL=$((FAIL + 1)); printf '[FAIL] %s\\n' \"$1\"; }",
        "",
        "check_regulator() {",
        "  rail_name=\"$1\"",
        "  expected_uv=\"$2\"",
        "  min_uv=$((expected_uv * 95 / 100))",
        "  max_uv=$((expected_uv * 105 / 100))",
        "  found=0",
        "  for regdir in /sys/class/regulator/regulator.*; do",
        "    [ -r \"$regdir/name\" ] || continue",
        "    rname=$(cat \"$regdir/name\" 2>/dev/null)",
        "    case \"$rname\" in",
        "      *\"$rail_name\"*)",
        "        found=1",
        "        if [ -r \"$regdir/microvolts\" ]; then",
        "          actual_uv=$(cat \"$regdir/microvolts\" 2>/dev/null)",
        "          if [ \"$actual_uv\" -ge \"$min_uv\" ] && [ \"$actual_uv\" -le \"$max_uv\" ]; then",
        "            pass \"Regulator $rail_name ($rname): ${actual_uv}uV within +/-5% of ${expected_uv}uV\"",
        "          else",
        "            fail \"Regulator $rail_name ($rname): ${actual_uv}uV out of range [${min_uv}, ${max_uv}]uV\"",
        "          fi",
        "        else",
        "          warn \"Regulator $rail_name ($rname) present but microvolts unreadable\"",
        "        fi",
        "        break",
        "        ;;",
        "    esac",
        "  done",
        "  if [ \"$found\" -eq 0 ]; then",
        "    warn \"Regulator '$rail_name' (expected ${expected_uv}uV) not exported in /sys/class/regulator (may be always-on discrete LDO)\"",
        "  fi",
        "}",
        "",
        "check_i2c_device() {",
        "  bus_num=\"$1\"",
        "  addr_hex=\"$2\"   # e.g. 5d (no 0x prefix)",
        "  label=\"$3\"",
        "  compat=\"$4\"",
        "  dev_sys=\"/sys/bus/i2c/devices/${bus_num}-00${addr_hex}\"",
        "  if [ -d \"$dev_sys/driver\" ]; then",
        "    drv=$(basename \"$(readlink -f \"$dev_sys/driver\" 2>/dev/null || echo bound)\")",
        "    pass \"I2C-${bus_num} 0x${addr_hex} ($label / $compat): kernel driver bound ($drv)\"",
        "    return",
        "  fi",
        "  if command -v i2cdetect >/dev/null 2>&1 && [ -e \"/dev/i2c-${bus_num}\" ]; then",
        "    scan=$(i2cdetect -y -r \"$bus_num\" 2>/dev/null || true)",
        "    if printf '%s\\n' \"$scan\" | grep -iqE \"(^| )(${addr_hex}|UU)( |$)\"; then",
        "      pass \"I2C-${bus_num} 0x${addr_hex} ($label): hardware ACK detected on bus\"",
        "    else",
        "      fail \"I2C-${bus_num} 0x${addr_hex} ($label): NO ACK on /dev/i2c-${bus_num} (check pull-ups, power rail & ADDR pin)\"",
        "    fi",
        "  else",
        "    warn \"I2C-${bus_num} 0x${addr_hex} ($label): /dev/i2c-${bus_num} or i2cdetect unavailable\"",
        "  fi",
        "}",
        "",
        "check_irq_hint() {",
        "  keyword=\"$1\"",
        "  desc=\"$2\"",
        "  if [ -r /proc/interrupts ] && grep -iq \"$keyword\" /proc/interrupts; then",
        "    pass \"IRQ registered for $desc (matched '$keyword' in /proc/interrupts)\"",
        "  else",
        "    warn \"IRQ not yet visible in /proc/interrupts for $desc (check driver probe & pinctrl)\"",
        "  fi",
        "}",
        "",
        f"echo '=== SchemDTS Bring-up Verification: {ir.project_name} ==='",
        "",
        "echo '--- [1/4] Power Tree Regulators ---'",
    ]

    for rail in sorted(ir.power_rails.values(), key=lambda r: (r.is_ground, -(r.voltage_mv or 0), r.net_name)):
        if rail.is_ground or rail.voltage_mv is None:
            continue
        lines.append(f'check_regulator "{rail.net_name.lower()}" "{rail.voltage_mv * 1000}"')

    lines.extend(["", "echo '--- [2/4] I2C Bus & Peripheral Probe ---'"])
    for bus in ir.i2c_buses:
        bnum = _bus_number(bus.bus_name)
        for dev in bus.devices:
            if not dev.address_hex:
                continue
            addr_no_prefix = dev.address_hex.lower().replace("0x", "").zfill(2)
            lines.append(
                f'check_i2c_device "{bnum}" "{addr_no_prefix}" "{dev.designator} {dev.device_title}" "{dev.compatible}"'
            )

    lines.extend(["", "echo '--- [3/4] Peripheral Interrupt Registration ---'"])
    has_irq = False
    for bus in ir.i2c_buses:
        for dev in bus.devices:
            for g in dev.gpios:
                if g.role == "irq":
                    has_irq = True
                    kw = dev.compatible.split(",")[-1]
                    lines.append(
                        f'check_irq_hint "{kw}" "{dev.designator} ({dev.device_title}) on {g.gpio_label} ({g.net_name})"'
                    )
    if not has_irq:
        lines.append("echo '(No peripheral IRQ GPIOs declared in schematic)'")

    lines.extend(["", "echo '--- [4/4] SPI & UART Device Nodes ---'"])
    for bus in ir.spi_buses:
        for dev in bus.devices:
            if "spi-nor" in dev.compatible:
                lines.append(
                    f'if ls /dev/mtd* >/dev/null 2>&1; then pass "SPI Flash {dev.designator} ({dev.device_title}): /dev/mtd* present"; '
                    f'else warn "SPI Flash {dev.designator} ({dev.device_title}): no /dev/mtd* node detected"; fi'
                )
    for bus in ir.uart_buses:
        unum = _bus_number(bus.bus_name)
        lines.append(
            f'if [ -e "/dev/ttyS{unum}" ] || [ -e "/dev/ttyFIQ{unum}" ]; then pass "UART {bus.bus_name}: serial tty node present"; '
            f'else warn "UART {bus.bus_name}: /dev/ttyS{unum} not found"; fi'
        )

    lines.extend(
        [
            "",
            "echo '========================================'",
            "printf 'Summary: PASS=%d  WARN=%d  FAIL=%d\\n' \"$PASS\" \"$WARN\" \"$FAIL\"",
            "[ \"$FAIL\" -eq 0 ]",
            "",
        ]
    )
    return "\n".join(lines)
