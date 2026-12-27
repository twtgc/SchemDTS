#!/usr/bin/env python3
"""Build Case 2 (Buggy Bring-up Benchmark) and Case 3 (Rev2 Pin Drift Benchmark) eprj3 projects."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from build_case1_benchmark import _write_clean_eprj3_skeleton  # noqa: E402
from schemdts.eda_client import EdaClient  # noqa: E402


CASE2_DIR = ROOT / "benchmarks" / "case2_buggy_bringup_board"
CASE3_DIR = ROOT / "benchmarks" / "case3_rev2_pin_drift"


# Case 2: Intentionally injects 6 real-world bring-up/driver hardware defects:
#   1. DRV-I2C-001: I2C1 missing pull-up resistors (no R1/R2)
#   2. DRV-I2C-003: I2C1 address conflict (U3 & U8 both ICM-42688-P with AD0=GND -> 0x68)
#   3. DRV-I2C-002: Voltage domain mismatch on I2C3 (3.3V pull-ups R3/R4 driving 1.8V VDDIO GT911)
#   4. DRV-UART-001: UART0 TX-to-TX / RX-to-RX not crossed between RV1106 (U1) and CH340C (U9)
#   5. DRV-GPIO-001: GT911 (U2) RSTB# pin left floating (unconnected)
#   6. DRV-PWR-001: VDD_2V8 power rail consumed by U2.AVDD28 has no regulator/source driving it
CASE2_SPECS: List[Dict[str, Any]] = [
    {
        "designator": "U1",
        "device": "RV1106",
        "x": 400,
        "y": 900,
        "pins": {
            "M23": "I2C1_SCL",
            "M22": "I2C1_SDA",
            "D22": "I2C3_SCL",
            "C22": "I2C3_SDA",
            "N22": "TP_INT",
            "N21": "IMU_INT1",
            "P21": "UART0_TX",
            "P22": "UART0_RX",
            "M21": "VCC_3V3",
            "F21": "VCC_3V3",
            "H4": "VDD_1V8",
            "C4": "VDD_1V8",
            "A1": "GND",
        },
    },
    {
        # Defect 3 (voltage mismatch on I2C3 @ 3.3V), Defect 5 (RSTB# floating), Defect 6 (VDD_2V8 undriven)
        "designator": "U2",
        "device": "GT911",
        "x": 1200,
        "y": 1400,
        "pins": {
            "19": "I2C3_SDA",
            "20": "I2C3_SCL",
            "16": "TP_INT",
            # Pin 22 (RSTB#) intentionally omitted -> floating reset pin!
            "21": "VDD_1V8",   # 1.8V IO rail on a 3.3V pulled-up I2C3 bus!
            "12": "VDD_2V8",   # Undriven power rail!
            "13": "VDD_1V8",
            "15": "GND",
            "49": "GND",
        },
    },
    {
        # Defect 1 (I2C1 missing pull-ups) + Defect 2 (address 0x68 conflict with U8)
        "designator": "U3",
        "device": "ICM-42688-P",
        "x": 1200,
        "y": 900,
        "pins": {
            "13": "I2C1_SCL",
            "14": "I2C1_SDA",
            "4": "IMU_INT1",
            "1": "GND",       # AD0=GND -> 0x68
            "12": "VDD_1V8",
            "5": "VDD_1V8",
            "8": "VDD_1V8",
            "6": "GND",
        },
    },
    {
        # Second IMU on the same I2C1 bus with AD0=GND -> duplicate 0x68!
        "designator": "U8",
        "device": "ICM-42688-P",
        "x": 1200,
        "y": 600,
        "pins": {
            "13": "I2C1_SCL",
            "14": "I2C1_SDA",
            "1": "GND",       # AD0=GND -> 0x68 conflict!
            "12": "VDD_1V8",
            "5": "VDD_1V8",
            "8": "VDD_1V8",
            "6": "GND",
        },
    },
    {
        "designator": "U4",
        "device": "BH1750FVI-TR",
        "x": 1200,
        "y": 300,
        "pins": {
            "6": "I2C3_SCL",
            "4": "I2C3_SDA",
            "2": "GND",
            "1": "VCC_3V3",
            "3": "GND",
        },
    },
    {
        # Defect 4: UART0_TX wired to CH340C TXD, UART0_RX wired to CH340C RXD (not crossed!)
        "designator": "U9",
        "device": "CH340C",
        "x": 1700,
        "y": 300,
        "pinsByName": {
            "TXD": "UART0_TX",
            "RXD": "UART0_RX",
            "VCC": "VCC_3V3",
            "GND": "GND",
        },
    },
    {
        "designator": "U6",
        "device": "AMS1117-3.3_C6186",
        "x": 1700,
        "y": 1400,
        "pins": {"3": "VBUS_5V", "2": "VCC_3V3", "1": "GND"},
    },
    {
        "designator": "U7",
        "device": "ME6211C18M5G-N",
        "x": 1700,
        "y": 1150,
        "pins": {"1": "VCC_3V3", "3": "VCC_3V3", "5": "VDD_1V8", "2": "GND"},
    },
    # Only I2C3 has pull-ups (to VCC_3V3); I2C1 pull-ups are intentionally missing!
    {
        "designator": "R3",
        "device": "0402WGF4701TCE",
        "x": 1700,
        "y": 750,
        "pins": {"1": "VCC_3V3", "2": "I2C3_SCL"},
    },
    {
        "designator": "R4",
        "device": "0402WGF4701TCE",
        "x": 1700,
        "y": 650,
        "pins": {"1": "VCC_3V3", "2": "I2C3_SDA"},
    },
]


# Case 3: Rev2 board with 3 deliberate hardware revision changes vs Case 1 (V1) .dtsi:
#   1. GT911 reset GPIO moved from N23 (GPIO0_A3) -> H22 (GPIO1_A2)
#   2. ICM-42688-P AD0 moved from GND (0x68) -> VDD_1V8 (0x69)
#   3. BH1750FVI-TR migrated from I2C3 -> I2C1 (and powered by VDD_1V8 for bus consistency, or kept on I2C1)
CASE3_SPECS: List[Dict[str, Any]] = [
    {
        "designator": "U1",
        "device": "RV1106",
        "x": 400,
        "y": 900,
        "pins": {
            "M23": "I2C1_SCL",
            "M22": "I2C1_SDA",
            "D22": "I2C3_SCL",
            "C22": "I2C3_SDA",
            "N22": "TP_INT",
            "H22": "TP_RST_N",  # DRIFT 1: moved from N23 (GPIO0_A3) to H22 (GPIO1_A2)
            "N21": "IMU_INT1",
            "A20": "SPI0_CS0_N",
            "B20": "SPI0_CLK",
            "A21": "SPI0_MOSI",
            "A22": "SPI0_MISO",
            "P21": "UART0_TX",
            "P22": "UART0_RX",
            "M21": "VCC_3V3",
            "F21": "VCC_3V3",
            "H4": "VDD_1V8",
            "C4": "VDD_1V8",
            "A1": "GND",
        },
    },
    {
        "designator": "U2",
        "device": "GT911",
        "x": 1200,
        "y": 1400,
        "pins": {
            "19": "I2C1_SDA",
            "20": "I2C1_SCL",
            "16": "TP_INT",
            "22": "TP_RST_N",
            "21": "VDD_1V8",
            "12": "VCC_3V3",
            "13": "VDD_1V8",
            "15": "GND",
            "49": "GND",
        },
    },
    {
        "designator": "U3",
        "device": "ICM-42688-P",
        "x": 1200,
        "y": 900,
        "pins": {
            "13": "I2C1_SCL",
            "14": "I2C1_SDA",
            "4": "IMU_INT1",
            "1": "VDD_1V8",   # DRIFT 2: AD0 changed GND -> VDD_1V8 (0x68 -> 0x69)
            "12": "VDD_1V8",
            "5": "VDD_1V8",
            "8": "VDD_1V8",
            "6": "GND",
        },
    },
    {
        "designator": "U4",
        "device": "BH1750FVI-TR",
        "x": 1200,
        "y": 550,
        "pins": {
            "6": "I2C1_SCL",  # DRIFT 3: migrated from I2C3 -> I2C1
            "4": "I2C1_SDA",
            "2": "GND",
            "1": "VCC_3V3",
            "3": "GND",
        },
    },
    {
        "designator": "U5",
        "device": "W25Q64JVSSIQ",
        "x": 1200,
        "y": 250,
        "pins": {
            "1": "SPI0_CS0_N",
            "6": "SPI0_CLK",
            "5": "SPI0_MOSI",
            "2": "SPI0_MISO",
            "3": "VCC_3V3",
            "7": "VCC_3V3",
            "8": "VCC_3V3",
            "4": "GND",
        },
    },
    {
        "designator": "U6",
        "device": "AMS1117-3.3_C6186",
        "x": 1700,
        "y": 1400,
        "pins": {"3": "VBUS_5V", "2": "VCC_3V3", "1": "GND"},
    },
    {
        "designator": "U7",
        "device": "ME6211C18M5G-N",
        "x": 1700,
        "y": 1150,
        "pins": {"1": "VCC_3V3", "3": "VCC_3V3", "5": "VDD_1V8", "2": "GND"},
    },
    {
        "designator": "R1",
        "device": "0402WGF4701TCE",
        "x": 1700,
        "y": 900,
        "pins": {"1": "VDD_1V8", "2": "I2C1_SCL"},
    },
    {
        "designator": "R2",
        "device": "0402WGF4701TCE",
        "x": 1700,
        "y": 800,
        "pins": {"1": "VDD_1V8", "2": "I2C1_SDA"},
    },
    {
        "designator": "R3",
        "device": "0402WGF4701TCE",
        "x": 1700,
        "y": 650,
        "pins": {"1": "VCC_3V3", "2": "I2C3_SCL"},
    },
    {
        "designator": "R4",
        "device": "0402WGF4701TCE",
        "x": 1700,
        "y": 550,
        "pins": {"1": "VCC_3V3", "2": "I2C3_SDA"},
    },
    {
        "designator": "J1",
        "device": "XH2.54-4P",
        "x": 1700,
        "y": 280,
        "pins": {"1": "VCC_3V3", "2": "UART0_TX", "3": "UART0_RX", "4": "GND"},
    },
]


JS_BUILD_SCRIPT = """
const specs = __CLI__.args.specs;
let cur = null;
for (let i = 0; i < 30; i++) {
  cur = await eda.dmt_Project.getCurrentProjectInfo();
  if (cur && cur.data && cur.data.length > 0) break;
  await new Promise(r => setTimeout(r, 500));
}
if (!cur || !cur.data || !cur.data.length) throw new Error('Project did not become ready');
const projectId = cur.uuid;
const schematicName = cur.data[0].schematic.name;
const pageName = cur.data[0].schematic.page[0].name;
const sysLib = await eda.lib_LibrariesList.getSystemLibraryUuid();

const summary = [];
const stubLen = 40;

for (const spec of specs) {
  const addRes = await eda.sch_SourcePrimitiveComponent.add({
    projectId, schematicName, pageName,
    libraryUuid: sysLib,
    name: spec.device,
    x: spec.x, y: spec.y,
    designator: spec.designator
  });
  if (!addRes.ok) {
    throw new Error(`Failed to add ${spec.designator} (${spec.device}): ${JSON.stringify(addRes.error)}`);
  }
  const primitiveId = addRes.value.primitiveId;
  const geoRes = await eda.sch_SourcePin.getGeometry({
    projectId, schematicName, pageName, primitiveId
  });
  if (!geoRes.ok) {
    throw new Error(`Failed to get pin geometry for ${spec.designator}: ${JSON.stringify(geoRes.error)}`);
  }
  const pinByNum = new Map();
  const pinByName = new Map();
  for (const p of geoRes.value) {
    pinByNum.set(String(p.pinNumber), p);
    pinByName.set(String(p.pinName).toUpperCase(), p);
  }
  const toWire = [];
  if (spec.pins) {
    for (const [pinNum, netName] of Object.entries(spec.pins)) {
      const p = pinByNum.get(String(pinNum));
      if (!p) throw new Error(`Pin ${pinNum} not found on ${spec.designator}`);
      toWire.push([p, netName]);
    }
  }
  if (spec.pinsByName) {
    for (const [pinName, netName] of Object.entries(spec.pinsByName)) {
      const p = pinByName.get(String(pinName).toUpperCase());
      if (!p) {
        const avail = Array.from(pinByName.keys()).join(',');
        throw new Error(`Pin name ${pinName} not found on ${spec.designator} (available: ${avail})`);
      }
      toWire.push([p, netName]);
    }
  }

  for (const [p, netName] of toWire) {
    let dx = 0, dy = 0;
    if (p.side === 'left') dx = -stubLen;
    else if (p.side === 'right') dx = stubLen;
    else if (p.side === 'top') dy = stubLen;
    else dy = -stubLen;

    const wRes = await eda.sch_SourcePrimitiveWire.add({
      projectId, schematicName, pageName,
      line: [p.x, p.y, p.x + dx, p.y + dy],
      net: netName
    });
    if (!wRes.ok) {
      throw new Error(`Wire failed on ${spec.designator}.${p.pinNumber}: ${JSON.stringify(wRes.error)}`);
    }
  }
  summary.push({ designator: spec.designator, device: spec.device, wiredPins: toWire.length });
}

await eda.sch_SourceDocument.waitForPersistReady({ projectId, schematicName, pageName });
return { placed: summary };
"""


def build_project(client: EdaClient, target_dir: Path, name: str, specs: List[Dict[str, Any]]) -> None:
    eprj3_file = _write_clean_eprj3_skeleton(target_dir, name)
    opened = client.open_project(eprj3_file, headless=True, mode="half_offline")
    sid = opened["sessionId"]
    try:
        res = client.invoke(sid, JS_BUILD_SCRIPT, args={"specs": specs}, timeout_ms=120000)
        print(f"[{name}] Placed {len(res.value['placed'])} components")
    finally:
        client.close_session(sid, destroy=True)

    esch2 = target_dir / "sch" / "Schematic1" / "P1.esch2"
    val = client.validate_file(esch2)
    print(f"[{name}] format validate: ok={val.ok}")
    if not val.ok:
        raise RuntimeError(f"Validation failed for {name}: {val.value or val.error}")


def main() -> int:
    client = EdaClient()
    build_project(client, CASE2_DIR, "case2_buggy_bringup_board", CASE2_SPECS)
    build_project(client, CASE3_DIR, "case3_rev2_pin_drift", CASE3_SPECS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
