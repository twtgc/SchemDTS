#!/usr/bin/env python3
"""Build Case 5 benchmark: Multi-Page Complex Industrial Board (.eprj3).

Tests real-world blind-evaluation challenges that separate production-grade
EDA co-design tools from toy scripts:
  1. Multi-sheet schematic: `P1_Host_Power.esch2` + `P2_Sensors_Audio.esch2`
  2. Non-standard net names (`AUDIO_CTRL_CLK` / `AUDIO_CTRL_DAT`, no "I2C" prefix!)
  3. Series pass-through resistors: 0R (`R10`) & 22R (`R11`) bridging host -> ES8311 across sheets
  4. Real SoC Pinmux M0/M1 conflict (`DRV-MUX-001`): I2C1_SCL_M0 (M23) + I2C1_SDA_M1 (B16)
  5. Real LDO dropout headroom violation (`DRV-PWR-003`): AMS1117-3.3 (U10) fed by VCC_3V3 -> VDD_3V3_AUDIO
  6. Decoupling caps (C1/C2/C3) + USB differential pair missing ESD (`DRV-USB-001`)
"""

from __future__ import annotations

import json
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from schemdts.eda_client import EdaClient  # noqa: E402

CASE5_DIR = ROOT / "benchmarks" / "case5_complex_multipage_board"
PROJECT_NAME = "case5_complex_multipage_board"


def _write_multipage_skeleton(target_dir: Path, project_name: str, sheet_names: List[str]) -> Path:
    if target_dir.exists():
        shutil.rmtree(target_dir)

    sch_dir = target_dir / "sch" / "Schematic1"
    sch_dir.mkdir(parents=True, exist_ok=True)

    board_uuid = uuid.uuid4().hex[:16]
    sch_uuid = uuid.uuid4().hex[:16]
    client_id = uuid.uuid4().hex[:16]
    ts = 1798442800000

    sheets_meta: Dict[str, Any] = {}
    for idx, sname in enumerate(sheet_names, start=1):
        suuid = uuid.uuid4().hex[:16]
        sheets_meta[suuid] = {
            "uuid": suuid,
            "title": sname,
            "schematic_uuid": sch_uuid,
            "zIndex": idx,
            "source": "",
            "version": str(ts + idx),
            "updateTime": ts + idx,
        }
        esch2 = (
            f'{{"type":"DOCHEAD","ticket":{idx + 2}}}||{{"docType":"SCH_PAGE","client":"{client_id}","uuid":"{suuid}",'
            f'"updateTime":{ts + idx},"version":"{ts + idx}","editVersion":"4.1.140","user":{{"uuid":"{suuid}"}}}}|\n'
            f'{{"type":"META","ticket":{idx + 2},"id":"META"}}||{{"title":"{sname}","schematic":"{sch_uuid}","source":"","zIndex":{idx}}}'
        )
        (sch_dir / f"{sname}.esch2").write_text(esch2, encoding="utf-8")

    eprj3_meta = {
        "name": project_name,
        "owner_uuid": "0819f05c4eef4c71ace90d822a990e87",
        "creator_uuid": "0819f05c4eef4c71ace90d822a990e87",
        "created_at": "2026-12-28 22:45:00",
        "updated_at": "2026-12-28 22:45:00",
        "modifier_uuid": "0819f05c4eef4c71ace90d822a990e87",
        "content": "SchemDTS Case 5 Benchmark: Multi-Page RV1106 + ES8311 + Series 0R/22R + Pinmux M0/M1 Conflict",
        "archive": False,
        "cbb_project": 0,
        "thumb": "",
        "ticket": 1,
        "g_ticket": 1,
        "boards": [],
        "block_symbol_attrs_groups": {},
        "default_sheet": "",
        "branch_uuid": "",
        "pcb_count": 0,
        "format": "folder",
        "profile": {
            "boards": {board_uuid: {"uuid": board_uuid, "title": "Board1", "zIndex": 1}},
            "schematics": {
                sch_uuid: {
                    "uuid": sch_uuid,
                    "name": "Schematic1",
                    "board": board_uuid,
                    "source": "",
                    "version": str(ts),
                    "updateTime": ts,
                }
            },
            "sheets": sheets_meta,
            "pcbs": {},
            "panels": {},
            "blockSymbols": {},
            "owner": {"uuid": "0819f05c4eef4c71ace90d822a990e87"},
            "simSchematics": {},
            "simulations": {},
        },
    }

    eprj3_file = target_dir / f"{project_name}.eprj3"
    eprj3_file.write_text(json.dumps(eprj3_meta, indent=2, ensure_ascii=False), encoding="utf-8")

    ecfg = (
        f'{{"type":"DOCHEAD","ticket":2}}||{{"docType":"SCH","client":"{client_id}","uuid":"{sch_uuid}",'
        f'"updateTime":{ts},"version":"{ts}","editVersion":"4.1.140","user":{{"uuid":"{sch_uuid}"}}}}|\n'
        f'{{"type":"META","ticket":2,"id":"META"}}||{{"title":"Schematic1","source":"","board":"{board_uuid}","zIndex":null}}'
    )
    (sch_dir / "Schematic1.ecfg").write_text(ecfg, encoding="utf-8")
    return eprj3_file


PAGE1_SPECS: List[Dict[str, Any]] = [
    {
        "designator": "U1",
        "device": "RV1106",
        "x": 400,
        "y": 900,
        "pins": {
            # Deliberate Pinmux M0/M1 conflict on I2C1:
            # M23 = I2C1_SCL_M0, B16 = UART0_TX_M1/I2C1_SDA_M1/... (M0 vs M1!)
            "M23": "I2C1_SCL",
            "B16": "I2C1_SDA",
            # Non-standard net names on I2C3 (no "I2C" in net name!) -> routed via 0R/22R to ES8311 on Page 2
            "D22": "AUDIO_CTRL_CLK",
            "C22": "AUDIO_CTRL_DAT",
            # Sensor GPIOs
            "N22": "TP_INT",
            "N23": "TP_RST_N",
            "N21": "IMU_INT1",
            # SPI0
            "A20": "SPI0_CS0_N",
            "B20": "SPI0_CLK",
            "A21": "SPI0_MOSI",
            "A22": "SPI0_MISO",
            # UART0
            "P21": "UART0_TX",
            "P22": "UART0_RX",
            # USB differential pair (intentionally no ESD protection -> DRV-USB-001 warning)
            "L1": "USB_DP",
            "L2": "USB_DM",
            # Power
            "M21": "VCC_3V3",
            "F21": "VCC_3V3",
            "H4": "VDD_1V8",
            "C4": "VDD_1V8",
            "A1": "GND",
        },
    },
    # Power tree: VBUS_5V -> U6 (AMS1117-3.3) -> VCC_3V3 -> U7 (ME6211C18) -> VDD_1V8
    {
        "designator": "U6",
        "device": "AMS1117-3.3_C6186",
        "x": 1200,
        "y": 1400,
        "pins": {"3": "VBUS_5V", "2": "VCC_3V3", "1": "GND"},
    },
    {
        "designator": "U7",
        "device": "ME6211C18M5G-N",
        "x": 1200,
        "y": 1150,
        "pins": {"1": "VCC_3V3", "3": "VCC_3V3", "5": "VDD_1V8", "2": "GND"},
    },
    # Deliberate LDO dropout violation (DRV-PWR-003):
    # AMS1117-3.3 requires Vin >= 3.3 + 1.1 = 4.4V, but fed from VCC_3V3!
    {
        "designator": "U10",
        "device": "AMS1117-3.3_C6186",
        "x": 1200,
        "y": 900,
        "pins": {"3": "VCC_3V3", "2": "AVDD_3V3_AUDIO", "1": "GND"},
    },
    # Series pass-through resistors bridging AUDIO_CTRL_CLK/DAT -> CODEC_SCL_R/CODEC_SDA_R
    {
        "designator": "R10",
        "device": "0402WGF0000TCE",  # 0R jumper resistor
        "x": 1200,
        "y": 650,
        "pins": {"1": "AUDIO_CTRL_CLK", "2": "CODEC_SCL_R"},
    },
    {
        "designator": "R11",
        "device": "0402WGF220JTCE",  # 22R series damping resistor
        "x": 1200,
        "y": 550,
        "pins": {"1": "AUDIO_CTRL_DAT", "2": "CODEC_SDA_R"},
    },
    # Decoupling caps on VCC_3V3 and VDD_1V8
    {
        "designator": "C1",
        "device": "CL05B104KB54PNC",
        "x": 1600,
        "y": 1350,
        "pins": {"1": "VCC_3V3", "2": "GND"},
    },
    {
        "designator": "C2",
        "device": "CL05B104KB54PNC",
        "x": 1600,
        "y": 1200,
        "pins": {"1": "VDD_1V8", "2": "GND"},
    },
    {
        "designator": "C3",
        "device": "CL05B104KB54PNC",
        "x": 1600,
        "y": 1050,
        "pins": {"1": "VBUS_5V", "2": "GND"},
    },
    # UART0 USB-Serial bridge (properly crossed)
    {
        "designator": "U9",
        "device": "CH340C",
        "x": 1600,
        "y": 600,
        "pinsByName": {
            "RXD": "UART0_TX",
            "TXD": "UART0_RX",
            "VCC": "VCC_3V3",
            "GND": "GND",
        },
    },
]

PAGE2_SPECS: List[Dict[str, Any]] = [
    # ES8311 Audio Codec reached across sheets AND across 0R/22R series resistors!
    {
        "designator": "U11",
        "device": "ES8311",
        "x": 400,
        "y": 1100,
        "pins": {
            "1": "CODEC_SCL_R",
            "19": "CODEC_SDA_R",
            "20": "GND",           # CE=GND -> I2C address 0x18
            "3": "VDD_1V8",        # PVDD (IO voltage domain 1.8V)
            "4": "VDD_1V8",        # DVDD
            "11": "AVDD_3V3_AUDIO",
            "5": "GND",
            "10": "GND",
        },
    },
    # Pull-ups for ES8311 I2C3 bus (on the downstream side of 0R/22R!)
    {
        "designator": "R12",
        "device": "0402WGF4701TCE",
        "x": 900,
        "y": 1250,
        "pins": {"1": "VDD_1V8", "2": "CODEC_SCL_R"},
    },
    {
        "designator": "R13",
        "device": "0402WGF4701TCE",
        "x": 900,
        "y": 1150,
        "pins": {"1": "VDD_1V8", "2": "CODEC_SDA_R"},
    },
    # GT911 + ICM-42688-P on I2C1 across sheets
    {
        "designator": "U2",
        "device": "GT911",
        "x": 400,
        "y": 600,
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
        "x": 1000,
        "y": 650,
        "pins": {
            "13": "I2C1_SCL",
            "14": "I2C1_SDA",
            "4": "IMU_INT1",
            "1": "GND",       # 0x68
            "12": "VDD_1V8",
            "5": "VDD_1V8",
            "8": "VDD_1V8",
            "6": "GND",
        },
    },
    {
        "designator": "R1",
        "device": "0402WGF4701TCE",
        "x": 1450,
        "y": 750,
        "pins": {"1": "VDD_1V8", "2": "I2C1_SCL"},
    },
    {
        "designator": "R2",
        "device": "0402WGF4701TCE",
        "x": 1450,
        "y": 650,
        "pins": {"1": "VDD_1V8", "2": "I2C1_SDA"},
    },
    {
        "designator": "U5",
        "device": "W25Q64JVSSIQ",
        "x": 1000,
        "y": 300,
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
]

JS_MULTIPAGE_BUILD = """
const pagePlans = __CLI__.args.pagePlans;
let cur = null;
for (let i = 0; i < 30; i++) {
  cur = await eda.dmt_Project.getCurrentProjectInfo();
  if (cur && cur.data && cur.data.length > 0) break;
  await new Promise(r => setTimeout(r, 500));
}
if (!cur || !cur.data || !cur.data.length) throw new Error('Project not ready');
const projectId = cur.uuid;
const schematicName = cur.data[0].schematic.name;
const sysLib = await eda.lib_LibrariesList.getSystemLibraryUuid();
const stubLen = 40;
const report = {};

for (const plan of pagePlans) {
  const pageName = plan.pageName;
  report[pageName] = [];
  for (const spec of plan.specs) {
    const addRes = await eda.sch_SourcePrimitiveComponent.add({
      projectId, schematicName, pageName,
      libraryUuid: sysLib, name: spec.device,
      x: spec.x, y: spec.y, designator: spec.designator
    });
    if (!addRes.ok) throw new Error(`Add ${spec.designator} on ${pageName} failed: ${JSON.stringify(addRes.error)}`);
    const primitiveId = addRes.value.primitiveId;
    const geoRes = await eda.sch_SourcePin.getGeometry({ projectId, schematicName, pageName, primitiveId });
    if (!geoRes.ok) throw new Error(`Pin geo failed for ${spec.designator}`);

    const pinByNum = new Map();
    const pinByName = new Map();
    for (const p of geoRes.value) {
      pinByNum.set(String(p.pinNumber), p);
      pinByName.set(String(p.pinName).toUpperCase(), p);
    }
    const toWire = [];
    if (spec.pins) {
      for (const [k, v] of Object.entries(spec.pins)) {
        const p = pinByNum.get(String(k));
        if (!p) throw new Error(`Pin ${k} missing on ${spec.designator}`);
        toWire.push([p, v]);
      }
    }
    if (spec.pinsByName) {
      for (const [k, v] of Object.entries(spec.pinsByName)) {
        const p = pinByName.get(String(k).toUpperCase());
        if (!p) throw new Error(`Pin name ${k} missing on ${spec.designator}`);
        toWire.push([p, v]);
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
      if (!wRes.ok) throw new Error(`Wire failed on ${spec.designator}.${p.pinNumber}`);
    }
    report[pageName].push(spec.designator);
  }
  await eda.sch_SourceDocument.waitForPersistReady({ projectId, schematicName, pageName });
}
return report;
"""


def main() -> int:
    sheets = ["P1_Host_Power", "P2_Sensors_Audio"]
    manifest = _write_multipage_skeleton(CASE5_DIR, PROJECT_NAME, sheets)
    client = EdaClient()
    opened = client.open_project(manifest, headless=True, mode="half_offline")
    sid = opened["sessionId"]
    try:
        res = client.invoke(
            sid,
            JS_MULTIPAGE_BUILD,
            args={
                "pagePlans": [
                    {"pageName": "P1_Host_Power", "specs": PAGE1_SPECS},
                    {"pageName": "P2_Sensors_Audio", "specs": PAGE2_SPECS},
                ]
            },
            timeout_ms=120000,
        )
        print("Built multi-page Case 5:", json.dumps(res.value, ensure_ascii=False))
    finally:
        client.close_session(sid, destroy=True)

    for s in sheets:
        esch2 = CASE5_DIR / "sch" / "Schematic1" / f"{s}.esch2"
        val = client.validate_file(esch2)
        print(f"format validate ({s}.esch2): ok={val.ok}")
        if not val.ok:
            raise RuntimeError(f"Validation failed on {s}: {val.value or val.error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
