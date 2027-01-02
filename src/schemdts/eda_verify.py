"""Live JLCEDA Pro verification bridge (official DRC, overlap check, netlist
cross-validation, and schematic PNG/SVG snapshot export).
"""

from __future__ import annotations

import base64
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from .eda_client import EdaClient
from .eprj3_parser import ParsedProject, parse_eprj3_project


@dataclass
class PageOverlapSummary:
    page_name: str
    overlap_count: int
    overlaps: List[Any] = field(default_factory=list)
    unchecked_count: int = 0


@dataclass
class NetlistCrossCheck:
    official_component_count: int
    local_component_count: int
    matched_pin_nets: int
    mismatched_pin_nets: int
    mismatches: List[str] = field(default_factory=list)

    @property
    def agreement_rate(self) -> float:
        total = self.matched_pin_nets + self.mismatched_pin_nets
        return 1.0 if total == 0 else self.matched_pin_nets / total


@dataclass
class LiveVerificationResult:
    project_name: str
    format_validate_ok: bool
    format_validate_files: List[str] = field(default_factory=list)
    drc_total: int = 0
    drc_errors: int = 0
    drc_warnings: int = 0
    drc_items: List[Dict[str, Any]] = field(default_factory=list)
    overlaps: List[PageOverlapSummary] = field(default_factory=list)
    netlist_crosscheck: Optional[NetlistCrossCheck] = None
    exported_images: List[str] = field(default_factory=list)


JS_LIVE_VERIFY_SCRIPT = """
const opts = __CLI__.args;
let cur = null;
for (let i = 0; i < 30; i++) {
  cur = await eda.dmt_Project.getCurrentProjectInfo();
  if (cur && cur.data && cur.data.length > 0) break;
  await new Promise(r => setTimeout(r, 500));
}
if (!cur || !cur.data || !cur.data.length) throw new Error('Project not ready');

const pages = cur.data[0].schematic.page || [];
if (!pages.length) throw new Error('No schematic pages found');

async function fileToBase64(file) {
  if (!file) return null;
  const buf = await file.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
  }
  return {
    name: file.name || 'schematic',
    type: file.type || '',
    size: bytes.length,
    base64: btoa(binary)
  };
}

const overlaps = [];
let drcRaw = [];
let netlistJson = null;
let imagePayload = null;

for (let i = 0; i < pages.length; i++) {
  const page = pages[i];
  const tabId = await eda.dmt_EditorControl.openDocument(page.uuid);
  if (!tabId) continue;
  await eda.dmt_EditorControl.activateDocument(tabId);
  await eda.dmt_EditorControl.waitForDocumentReady(tabId, 20000);
  await eda.sch_Document.waitForAllDocsConsistent?.();

  if (eda.sch_Document.checkComponentOverlaps) {
    const ov = await eda.sch_Document.checkComponentOverlaps();
    overlaps.push({
      pageName: page.name,
      overlaps: (ov && ov.overlaps) || [],
      uncheckedCount: ((ov && ov.uncheckedComponents) || []).length
    });
  }

  if (i === 0) {
    if (eda.sch_Drc && eda.sch_Drc.check) {
      const res = await eda.sch_Drc.check(true, false, true);
      if (Array.isArray(res)) drcRaw = res;
    }
    if (eda.sch_Netlist && eda.sch_Netlist.getNetlist) {
      netlistJson = await eda.sch_Netlist.getNetlist('JLCEDA');
    }
    if (opts.exportImage && eda.sch_ManufactureData) {
      let f = null;
      if (opts.imageFormat === 'svg' && eda.sch_ManufactureData.getSvgFile) {
        f = await eda.sch_ManufactureData.getSvgFile('schematic.svg');
      } else if (eda.sch_ManufactureData.getPngFile) {
        f = await eda.sch_ManufactureData.getPngFile('schematic.png', { width: opts.pngWidth || 1920 });
      }
      if (f) {
        imagePayload = await fileToBase64(f);
      }
    }
  }
}

return { overlaps, drcRaw, netlistJson, imagePayload };
"""


def _cross_check_netlists(
    local_project: ParsedProject,
    official_netlist_text: Optional[str],
) -> Optional[NetlistCrossCheck]:
    if not official_netlist_text:
        return None
    try:
        official = json.loads(official_netlist_text)
    except json.JSONDecodeError:
        return None

    # Official JLCEDA JSON netlist stores components under "components" (dict or list)
    raw_comps = official.get("components")
    if not raw_comps:
        return None

    comp_iter = raw_comps.values() if isinstance(raw_comps, dict) else raw_comps
    official_pin_nets: Dict[Tuple[str, str], str] = {}
    official_designators: Set[str] = set()

    for comp in comp_iter:
        if not isinstance(comp, dict):
            continue
        props = comp.get("props") or comp
        des = str(props.get("Designator") or comp.get("designator") or "").strip()
        if not des:
            continue
        official_designators.add(des)
        pin_info_map = comp.get("pinInfoMap")
        if isinstance(pin_info_map, dict):
            for pnum, pinfo in pin_info_map.items():
                if not isinstance(pinfo, dict):
                    continue
                net_name = str(pinfo.get("net") or "").strip()
                pin_no = str(pinfo.get("number") or pnum)
                if net_name and not net_name.startswith("$"):
                    official_pin_nets[(des, pin_no)] = net_name
            continue
        pins = comp.get("pins") or {}
        if isinstance(pins, dict):
            for pnum, net_val in pins.items():
                net_name = str(net_val or "").strip()
                if net_name and not net_name.startswith("$"):
                    official_pin_nets[(des, str(pnum))] = net_name

    matched = 0
    mismatched = 0
    mismatches: List[str] = []

    for (des, pnum), off_net in sorted(official_pin_nets.items()):
        loc_net = local_project.net_for_pin(des, pnum)
        if loc_net is None:
            mismatched += 1
            mismatches.append(f"{des}.{pnum}: official=`{off_net}` vs local=UNCONNECTED")
        elif loc_net.upper() == off_net.upper():
            matched += 1
        else:
            # Ignore auto-generated unnamed net naming differences
            if loc_net.startswith("N$") and (off_net.startswith("$") or off_net.startswith("N$")):
                matched += 1
            else:
                mismatched += 1
                mismatches.append(f"{des}.{pnum}: official=`{off_net}` vs local=`{loc_net}`")

    return NetlistCrossCheck(
        official_component_count=len(official_designators),
        local_component_count=len(local_project.components),
        matched_pin_nets=matched,
        mismatched_pin_nets=mismatched,
        mismatches=mismatches[:20],
    )


def _save_exported_image(payload: Optional[Dict[str, Any]], out_dir: Path, fmt: str) -> List[str]:
    if not payload or not payload.get("base64"):
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_bytes = base64.b64decode(payload["base64"])
    fname = str(payload.get("name") or f"schematic.{fmt}")
    saved: List[str] = []

    if fname.lower().endswith(".zip") or raw_bytes[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            for member in sorted(zf.namelist()):
                if member.endswith("/"):
                    continue
                target = out_dir / Path(member).name
                target.write_bytes(zf.read(member))
                saved.append(str(target))
    else:
        ext = Path(fname).suffix or f".{fmt}"
        target = out_dir / f"schematic{ext}"
        target.write_bytes(raw_bytes)
        saved.append(str(target))
    return saved


def run_live_eda_verification(
    project_path: Union[str, Path],
    *,
    export_dir: Optional[Union[str, Path]] = None,
    image_format: str = "png",
    png_width: int = 1920,
    client: Optional[EdaClient] = None,
) -> LiveVerificationResult:
    """Run live official JLCEDA Pro verification (format validate, DRC, overlaps,
    netlist cross-check, and optional PNG/SVG snapshot export).
    """
    p = Path(project_path).expanduser().resolve()
    root_dir = p.parent if p.is_file() else p
    manifests = list(root_dir.glob("*.eprj3"))
    if not manifests:
        raise FileNotFoundError(f"No .eprj3 manifest found in {root_dir}")
    manifest = manifests[0]

    local_proj = parse_eprj3_project(manifest)
    eda = client or EdaClient()

    # 1. Official format validate on all .esch2 files
    esch2_files = sorted(root_dir.glob("sch/**/*.esch2"))
    fmt_ok = bool(esch2_files)
    fmt_files: List[str] = []
    for ef in esch2_files:
        val = eda.validate_file(ef)
        fmt_files.append(str(ef))
        if not val.ok:
            fmt_ok = False

    # 2. Live headless session for DRC, overlap check, official netlist & image export
    opened = eda.open_project(manifest, headless=True, mode="half_offline")
    sid = opened["sessionId"]
    try:
        res = eda.invoke(
            sid,
            JS_LIVE_VERIFY_SCRIPT,
            args={
                "exportImage": export_dir is not None,
                "imageFormat": image_format,
                "pngWidth": png_width,
            },
            timeout_ms=120000,
        )
        data = res.value or {}
    finally:
        eda.close_session(sid, destroy=True)

    drc_raw = data.get("drcRaw") or []
    drc_items: List[Dict[str, Any]] = []
    drc_err = 0
    drc_warn = 0
    for item in drc_raw:
        if isinstance(item, dict):
            t = str(item.get("type") or item.get("severity") or "warn").lower()
            if "error" in t or "fatal" in t:
                drc_err += 1
            else:
                drc_warn += 1
            drc_items.append(item)
        else:
            drc_warn += 1
            drc_items.append({"type": "warn", "message": str(item)})

    overlaps = [
        PageOverlapSummary(
            page_name=str(ov.get("pageName", "")),
            overlap_count=len(ov.get("overlaps") or []),
            overlaps=list(ov.get("overlaps") or []),
            unchecked_count=int(ov.get("uncheckedCount", 0) or 0),
        )
        for ov in (data.get("overlaps") or [])
    ]

    crosscheck = _cross_check_netlists(local_proj, data.get("netlistJson"))
    exported_imgs: List[str] = []
    if export_dir is not None:
        exported_imgs = _save_exported_image(
            data.get("imagePayload"), Path(export_dir).expanduser().resolve(), image_format
        )

    return LiveVerificationResult(
        project_name=local_proj.name,
        format_validate_ok=fmt_ok,
        format_validate_files=fmt_files,
        drc_total=len(drc_items),
        drc_errors=drc_err,
        drc_warnings=drc_warn,
        drc_items=drc_items,
        overlaps=overlaps,
        netlist_crosscheck=crosscheck,
        exported_images=exported_imgs,
    )


def format_live_verify_markdown(res: LiveVerificationResult) -> str:
    lines: List[str] = [
        f"# 嘉立创 EDA 专业版官方活体验证报告 — `{res.project_name}`",
        "",
        f"- **官方 `format validate` 门禁**：{'✅ 通过 (0 ERROR)' if res.format_validate_ok else '❌ 未通过'}（校验 {len(res.format_validate_files)} 页）",
        f"- **官方原理图 DRC (`SCH_Drc.check`)**：共 `{res.drc_total}` 项（Error: `{res.drc_errors}`, Warning: `{res.drc_warnings}`）",
    ]
    total_ov = sum(o.overlap_count for o in res.overlaps)
    lines.append(f"- **器件重叠检查 (`checkComponentOverlaps`)**：{'✅ 0 处重叠' if total_ov == 0 else f'⚠️ 发现 {total_ov} 处疑似重叠'}")

    if res.netlist_crosscheck:
        nc = res.netlist_crosscheck
        lines.append(
            f"- **官方网表交叉一致性 (`SCH_Netlist` vs 本地解析器)**："
            f"`{nc.matched_pin_nets}/{nc.matched_pin_nets + nc.mismatched_pin_nets}` 引脚网络完全一致 "
            f"(**{nc.agreement_rate * 100:.1f}%**)"
        )
    if res.exported_images:
        lines.append(f"- **导出原理图快照**：{', '.join(f'`{Path(p).name}`' for p in res.exported_images)}")
    lines.append("")
    return "\n".join(lines)
