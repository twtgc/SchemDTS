#!/usr/bin/env python3
"""Build Case 1 benchmark eprj3 project via JLCEDA Pro CLI.

Case 1: RV1106 Linux/Android Sensor & Peripheral Expansion Board
- U1: RV1106 (Rockchip Linux SoC)
- U2: GT911 (Capacitive Touch Controller, I2C1 @ 1.8V, INT + RST)
- U3: ICM-42688-P (6-Axis IMU, I2C1 @ 1.8V, AD0=GND -> 0x68, INT1)
- U4: BH1750FVI-TR (Ambient Light Sensor, I2C3 @ 3.3V, ADDR=GND -> 0x23)
- U5: W25Q64JVSSIQ (SPI0 NOR Flash @ 3.3V)
- U6: AMS1117-3.3_C6186 (LDO VBUS_5V -> VCC_3V3)
- U7: ME6211C18M5G-N (LDO VCC_3V3 -> VDD_1V8)
- R1, R2: 4.7k I2C1 pull-ups to VDD_1V8
- R3, R4: 4.7k I2C3 pull-ups to VCC_3V3
- J1: XH2.54-4P UART0 debug console header
"""

from __future__ import annotations

import json
import shutil
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from schemdts.eda_client import EdaClient  # noqa: E402


BENCHMARK_DIR = ROOT / "benchmarks" / "case1_android_sensor_board"
PROJECT_NAME = "case1_android_sensor_board"


def _write_clean_eprj3_skeleton(target_dir: Path, project_name: str) -> Path:
    """Create a minimal valid eprj3 folder skeleton ready for JLCEDA Pro CLI."""
    if target_dir.exists():
        shutil.rmtree(target_dir)

    sch_dir = target_dir / "sch" / "Schematic1"
    sch_dir.mkdir(parents=True, exist_ok=True)

    board_uuid = uuid.uuid4().hex[:16]
    sch_uuid = uuid.uuid4().hex[:16]
    sheet_uuid = uuid.uuid4().hex[:16]
    client_id = uuid.uuid4().hex[:16]
    ts = 1798356441152

    eprj3_meta = {
        "name": project_name,
        "owner_uuid": "0819f05c4eef4c71ace90d822a990e87",
        "creator_uuid": "0819f05c4eef4c71ace90d822a990e87",
        "created_at": "2026-12-27 15:30:00",
        "updated_at": "2026-12-27 15:30:00",
        "modifier_uuid": "0819f05c4eef4c71ace90d822a990e87",
        "content": "SchemDTS Case 1 Benchmark: RV1106 Android/Linux Sensor Board",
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
            "boards": {
                board_uuid: {"uuid": board_uuid, "title": "Board1", "zIndex": 1}
            },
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
            "sheets": {
                sheet_uuid: {
                    "uuid": sheet_uuid,
                    "title": "P1",
                    "schematic_uuid": sch_uuid,
                    "zIndex": 1,
                    "source": "",
                    "version": str(ts),
                    "updateTime": ts,
                }
            },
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

    esch2 = (
        f'{{"type":"DOCHEAD","ticket":3}}||{{"docType":"SCH_PAGE","client":"{client_id}","uuid":"{sheet_uuid}",'
        f'"updateTime":{ts},"version":"{ts}","editVersion":"4.1.140","user":{{"uuid":"{sheet_uuid}"}}}}|\n'
        f'{{"type":"META","ticket":3,"id":"META"}}||{{"title":"P1","schematic":"{sch_uuid}","source":"","zIndex":1}}'
    )
    (sch_dir / "P1.esch2").write_text(esch2, encoding="utf-8")
    return eprj3_file


# Declarative schematic wiring specification (pinNumber -> netName)
COMPONENTS_SPEC = [
    {
        "designator": "U1",
        "device": "RV1106",
        "x": 400,
        "y": 900,
        "pins": {
            # I2C1 (1.8V sensor bus)
            "M23": "I2C1_SCL",
            "M22": "I2C1_SDA",
            # I2C3 (3.3V ALS bus)
            "D22": "I2C3_SCL",
            "C22": "I2C3_SDA",
            # Touch & IMU GPIOs
            "N22": "TP_INT",
            "N23": "TP_RST_N",
            "N21": "IMU_INT1",
            # SPI0 (NOR Flash)
            "A20": "SPI0_CS0_N",
            "B20": "SPI0_CLK",
            "A21": "SPI0_MOSI",
            "A22": "SPI0_MISO",
            # UART0 (Debug console)
            "P21": "UART0_TX",
            "P22": "UART0_RX",
            # Power rails & GND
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
            "1": "GND",       # AD0=GND -> I2C address 0x68
            "12": "VDD_1V8",  # CS=HIGH -> I2C mode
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
            "6": "I2C3_SCL",
            "4": "I2C3_SDA",
            "2": "GND",       # ADDR=GND -> I2C address 0x23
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
        "pins": {
            "3": "VBUS_5V",
            "2": "VCC_3V3",
            "1": "GND",
        },
    },
    {
        "designator": "U7",
        "device": "ME6211C18M5G-N",
        "x": 1700,
        "y": 1150,
        "pins": {
            "1": "VCC_3V3",
            "3": "VCC_3V3",
            "5": "VDD_1V8",
            "2": "GND",
        },
    },
    # I2C1 4.7k pull-ups to VDD_1V8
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
    # I2C3 4.7k pull-ups to VCC_3V3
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
    # UART0 debug header
    {
        "designator": "J1",
        "device": "XH2.54-4P",
        "x": 1700,
        "y": 280,
        "pins": {
            "1": "VCC_3V3",
            "2": "UART0_TX",
            "3": "UART0_RX",
            "4": "GND",
        },
    },
]


def main() -> int:
    eprj3_file = _write_clean_eprj3_skeleton(BENCHMARK_DIR, PROJECT_NAME)
    print(f"[1/4] Created eprj3 skeleton: {eprj3_file}")

    client = EdaClient()
    opened = client.open_project(eprj3_file, headless=True, mode="half_offline")
    sid = opened["sessionId"]
    print(f"[2/4] Opened headless HALF_OFFLINE session: {sid}")

    try:
        js_code = """
const specs = __CLI__.args.specs;
let cur = null;
for (let i = 0; i < 30; i++) {
  cur = await eda.dmt_Project.getCurrentProjectInfo();
  if (cur && cur.data && cur.data.length > 0) break;
  await new Promise(r => setTimeout(r, 500));
}
if (!cur || !cur.data || !cur.data.length) {
  throw new Error('Project did not become ready');
}
const projectId = cur.uuid;
const schematicName = cur.data[0].schematic.name;
const pageName = cur.data[0].schematic.page[0].name;
const sysLib = await eda.lib_LibrariesList.getSystemLibraryUuid();

const summary = [];
const stubLen = 40;

for (const spec of specs) {
  const addRes = await eda.sch_SourcePrimitiveComponent.add({
    projectId,
    schematicName,
    pageName,
    libraryUuid: sysLib,
    name: spec.device,
    x: spec.x,
    y: spec.y,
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
  const pinMap = new Map();
  for (const p of geoRes.value) {
    pinMap.set(String(p.pinNumber), p);
  }
  let wiredCount = 0;
  for (const [pinNum, netName] of Object.entries(spec.pins)) {
    const p = pinMap.get(String(pinNum));
    if (!p) {
      throw new Error(`Pin ${pinNum} not found on ${spec.designator} (${spec.device})`);
    }
    let dx = 0, dy = 0;
    if (p.side === 'left') dx = -stubLen;
    else if (p.side === 'right') dx = stubLen;
    else if (p.side === 'top') dy = stubLen;
    else dy = -stubLen;

    const wRes = await eda.sch_SourcePrimitiveWire.add({
      projectId,
      schematicName,
      pageName,
      line: [p.x, p.y, p.x + dx, p.y + dy],
      net: netName
    });
    if (!wRes.ok) {
      throw new Error(`Wire failed on ${spec.designator}.${pinNum} (${netName}): ${JSON.stringify(wRes.error)}`);
    }
    wiredCount++;
  }
  summary.push({
    designator: spec.designator,
    device: spec.device,
    primitiveId,
    wiredPins: wiredCount
  });
}

await eda.sch_SourceDocument.waitForPersistReady({ projectId, schematicName, pageName });
return { projectId, schematicName, pageName, placed: summary };
"""
        res = client.invoke(sid, js_code, args={"specs": COMPONENTS_SPEC}, timeout_ms=120000)
        print(f"[3/4] Placed {len(res.value['placed'])} components and wired nets:")
        for item in res.value["placed"]:
            print(f"      - {item['designator']:3s} {item['device']:20s} ({item['wiredPins']} nets)")
    finally:
        client.close_session(sid, destroy=True)

    esch2_path = BENCHMARK_DIR / "sch" / "Schematic1" / "P1.esch2"
    val = client.validate_file(esch2_path)
    print(f"[4/4] LCEDA format validate ({esch2_path.name}): ok={val.ok}")
    if not val.ok:
        print(json.dumps(val.value or val.error, ensure_ascii=False, indent=2))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
