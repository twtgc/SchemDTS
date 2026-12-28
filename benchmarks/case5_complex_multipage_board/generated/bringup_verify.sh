#!/bin/sh
# =============================================================================
# SchemDTS On-Target Hardware Bring-up Verifier — case5_complex_multipage_board
# Host SoC/MCU : RV1106 (rockchip)
# Usage (Android): adb push bringup_verify.sh /data/local/tmp/ && \
#                  adb shell sh /data/local/tmp/bringup_verify.sh
# Usage (Linux)  : sh bringup_verify.sh
# =============================================================================

PASS=0
WARN=0
FAIL=0

pass() { PASS=$((PASS + 1)); printf '[PASS] %s\n' "$1"; }
warn() { WARN=$((WARN + 1)); printf '[WARN] %s\n' "$1"; }
fail() { FAIL=$((FAIL + 1)); printf '[FAIL] %s\n' "$1"; }

check_regulator() {
  rail_name="$1"
  expected_uv="$2"
  min_uv=$((expected_uv * 95 / 100))
  max_uv=$((expected_uv * 105 / 100))
  found=0
  for regdir in /sys/class/regulator/regulator.*; do
    [ -r "$regdir/name" ] || continue
    rname=$(cat "$regdir/name" 2>/dev/null)
    case "$rname" in
      *"$rail_name"*)
        found=1
        if [ -r "$regdir/microvolts" ]; then
          actual_uv=$(cat "$regdir/microvolts" 2>/dev/null)
          if [ "$actual_uv" -ge "$min_uv" ] && [ "$actual_uv" -le "$max_uv" ]; then
            pass "Regulator $rail_name ($rname): ${actual_uv}uV within +/-5% of ${expected_uv}uV"
          else
            fail "Regulator $rail_name ($rname): ${actual_uv}uV out of range [${min_uv}, ${max_uv}]uV"
          fi
        else
          warn "Regulator $rail_name ($rname) present but microvolts unreadable"
        fi
        break
        ;;
    esac
  done
  if [ "$found" -eq 0 ]; then
    warn "Regulator '$rail_name' (expected ${expected_uv}uV) not exported in /sys/class/regulator (may be always-on discrete LDO)"
  fi
}

check_i2c_device() {
  bus_num="$1"
  addr_hex="$2"   # e.g. 5d (no 0x prefix)
  label="$3"
  compat="$4"
  dev_sys="/sys/bus/i2c/devices/${bus_num}-00${addr_hex}"
  if [ -d "$dev_sys/driver" ]; then
    drv=$(basename "$(readlink -f "$dev_sys/driver" 2>/dev/null || echo bound)")
    pass "I2C-${bus_num} 0x${addr_hex} ($label / $compat): kernel driver bound ($drv)"
    return
  fi
  if command -v i2cdetect >/dev/null 2>&1 && [ -e "/dev/i2c-${bus_num}" ]; then
    scan=$(i2cdetect -y -r "$bus_num" 2>/dev/null || true)
    if printf '%s\n' "$scan" | grep -iqE "(^| )(${addr_hex}|UU)( |$)"; then
      pass "I2C-${bus_num} 0x${addr_hex} ($label): hardware ACK detected on bus"
    else
      fail "I2C-${bus_num} 0x${addr_hex} ($label): NO ACK on /dev/i2c-${bus_num} (check pull-ups, power rail & ADDR pin)"
    fi
  else
    warn "I2C-${bus_num} 0x${addr_hex} ($label): /dev/i2c-${bus_num} or i2cdetect unavailable"
  fi
}

check_irq_hint() {
  keyword="$1"
  desc="$2"
  if [ -r /proc/interrupts ] && grep -iq "$keyword" /proc/interrupts; then
    pass "IRQ registered for $desc (matched '$keyword' in /proc/interrupts)"
  else
    warn "IRQ not yet visible in /proc/interrupts for $desc (check driver probe & pinctrl)"
  fi
}

echo '=== SchemDTS Bring-up Verification: case5_complex_multipage_board ==='

echo '--- [1/4] Power Tree Regulators ---'
check_regulator "vbus_5v" "5000000"
check_regulator "avdd_3v3_audio" "3300000"
check_regulator "vcc_3v3" "3300000"
check_regulator "vdd_1v8" "1800000"

echo '--- [2/4] I2C Bus & Peripheral Probe ---'
check_i2c_device "1" "5d" "U2 GT911" "goodix,gt911"
check_i2c_device "1" "68" "U3 ICM-42688-P" "invensense,icm42688p"
check_i2c_device "3" "18" "U11 ES8311" "everest,es8311"

echo '--- [3/4] Peripheral Interrupt Registration ---'
check_irq_hint "gt911" "U2 (GT911) on GPIO0_A2 (TP_INT)"
check_irq_hint "icm42688p" "U3 (ICM-42688-P) on GPIO0_A4 (IMU_INT1)"

echo '--- [4/4] SPI & UART Device Nodes ---'
if ls /dev/mtd* >/dev/null 2>&1; then pass "SPI Flash U5 (W25Q64JVSSIQ): /dev/mtd* present"; else warn "SPI Flash U5 (W25Q64JVSSIQ): no /dev/mtd* node detected"; fi
if [ -e "/dev/ttyS0" ] || [ -e "/dev/ttyFIQ0" ]; then pass "UART uart0: serial tty node present"; else warn "UART uart0: /dev/ttyS0 not found"; fi

echo '========================================'
printf 'Summary: PASS=%d  WARN=%d  FAIL=%d\n' "$PASS" "$WARN" "$FAIL"
[ "$FAIL" -eq 0 ]
