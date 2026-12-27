"""Automated JLCEDA Pro (.eprj3) schematic repairer driven by CLI Source APIs.

Closes the full hardware-software loop:
  review_hardware() -> CLI Source API edits (add pull-ups, swap crossed UART,
  annotate architectural risks) -> waitForPersistReady -> LCEDA format validate
  -> re-review verification (before vs after).
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from .eda_client import EdaClient
from .eprj3_parser import parse_eprj3_project
from .ir import build_hardware_ir
from .reviewer import RepairAction, ReviewReport, review_hardware


@dataclass
class ExecutedRepair:
    rule_id: str
    kind: str
    summary: str
    ok: bool
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RepairSummary:
    source_project: str
    target_project: str
    before_errors: int
    after_errors: int
    resolved_rules: List[str] = field(default_factory=list)
    remaining_rules: List[str] = field(default_factory=list)
    executed_actions: List[ExecutedRepair] = field(default_factory=list)
    format_validate_ok: bool = False
    format_validate_files: List[str] = field(default_factory=list)


def _clone_eprj3_project(src_dir: Path, dst_dir: Path) -> Path:
    """Clone an `.eprj3` directory to a new target path, renaming manifest if needed."""
    src_dir = src_dir.resolve()
    dst_dir = dst_dir.resolve()
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    shutil.copytree(src_dir, dst_dir, ignore=shutil.ignore_patterns("generated", "__pycache__"))

    manifests = list(dst_dir.glob("*.eprj3"))
    if not manifests:
        raise FileNotFoundError(f"No .eprj3 manifest found in {dst_dir}")
    manifest = manifests[0]
    desired_manifest = dst_dir / f"{dst_dir.name}.eprj3"
    if manifest != desired_manifest:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["name"] = dst_dir.name
        desired_manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        manifest.unlink()
        manifest = desired_manifest
    return manifest


def _next_resistor_designators(existing_designators: Set[str], count: int) -> List[str]:
    max_num = 0
    for des in existing_designators:
        m = re.match(r"^R(\d+)$", des.upper())
        if m:
            max_num = max(max_num, int(m.group(1)))
    result: List[str] = []
    for offset in range(1, count + 1):
        cand = f"R{max_num + offset}"
        while cand in existing_designators:
            max_num += 1
            cand = f"R{max_num + offset}"
        existing_designators.add(cand)
        result.append(cand)
    return result


JS_REPAIR_SCRIPT = """
const plan = __CLI__.args.plan;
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

const results = [];
const stubLen = 40;
let pullupY = plan.pullupStartY;
const annotationOffsets = new Map();

for (const step of plan.steps) {
  try {
    if (step.kind === 'add_i2c_pullup') {
      const placed = [];
      for (const item of step.items) {
        const addRes = await eda.sch_SourcePrimitiveComponent.add({
          projectId,
          schematicName,
          pageName,
          libraryUuid: sysLib,
          name: item.resistorDevice,
          x: plan.pullupX,
          y: pullupY,
          designator: item.designator
        });
        pullupY -= 100;
        if (!addRes.ok) {
          throw new Error(`Add resistor ${item.designator} failed: ${JSON.stringify(addRes.error)}`);
        }
        const primitiveId = addRes.value.primitiveId;
        const geoRes = await eda.sch_SourcePin.getGeometry({
          projectId, schematicName, pageName, primitiveId
        });
        if (!geoRes.ok || !geoRes.value || geoRes.value.length < 2) {
          throw new Error(`Pin geometry failed for ${item.designator}`);
        }
        const pin1 = geoRes.value.find(p => String(p.pinNumber) === '1') || geoRes.value[0];
        const pin2 = geoRes.value.find(p => String(p.pinNumber) === '2') || geoRes.value[1];

        for (const [pin, netName] of [[pin1, item.rail], [pin2, item.net]]) {
          let dx = 0, dy = 0;
          if (pin.side === 'left') dx = -stubLen;
          else if (pin.side === 'right') dx = stubLen;
          else if (pin.side === 'top') dy = stubLen;
          else dy = -stubLen;
          const wRes = await eda.sch_SourcePrimitiveWire.add({
            projectId, schematicName, pageName,
            line: [pin.x, pin.y, pin.x + dx, pin.y + dy],
            net: netName
          });
          if (!wRes.ok) {
            throw new Error(`Wire failed on ${item.designator}.${pin.pinNumber}: ${JSON.stringify(wRes.error)}`);
          }
        }
        placed.push({ designator: item.designator, primitiveId, net: item.net, rail: item.rail });
      }
      results.push({ ruleId: step.ruleId, kind: step.kind, ok: true, details: { placed } });
    } else if (step.kind === 'swap_uart_nets') {
      const primitiveId = step.componentId;
      const geoRes = await eda.sch_SourcePin.getGeometry({
        projectId, schematicName, pageName, primitiveId
      });
      if (!geoRes.ok) {
        throw new Error(`Pin geometry failed for ${step.component}: ${JSON.stringify(geoRes.error)}`);
      }
      const txPin = geoRes.value.find(p => String(p.pinNumber) === String(step.txPinNumber));
      const rxPin = geoRes.value.find(p => String(p.pinNumber) === String(step.rxPinNumber));
      if (!txPin || !rxPin) {
        throw new Error(`Could not locate UART pins ${step.txPinNumber}/${step.rxPinNumber} on ${step.component}`);
      }
      const rm1 = await eda.sch_SourcePrimitiveWire.removePinWires({
        projectId, schematicName, pageName, primitiveId, pinId: txPin.pinId
      });
      const rm2 = await eda.sch_SourcePrimitiveWire.removePinWires({
        projectId, schematicName, pageName, primitiveId, pinId: rxPin.pinId
      });
      // Re-wire crossed: peer TX pin -> host RX net; peer RX pin -> host TX net
      for (const [pin, newNet] of [[txPin, step.rxNet], [rxPin, step.txNet]]) {
        let dx = 0, dy = 0;
        if (pin.side === 'left') dx = -stubLen;
        else if (pin.side === 'right') dx = stubLen;
        else if (pin.side === 'top') dy = stubLen;
        else dy = -stubLen;
        const wRes = await eda.sch_SourcePrimitiveWire.add({
          projectId, schematicName, pageName,
          line: [pin.x, pin.y, pin.x + dx, pin.y + dy],
          net: newNet
        });
        if (!wRes.ok) {
          throw new Error(`Re-wire failed on ${step.component}.${pin.pinNumber}: ${JSON.stringify(wRes.error)}`);
        }
      }
      results.push({
        ruleId: step.ruleId,
        kind: step.kind,
        ok: true,
        details: {
          component: step.component,
          removedWires: [rm1.ok ? rm1.value : rm1.error, rm2.ok ? rm2.value : rm2.error],
          rewired: {
            [txPin.pinName]: step.rxNet,
            [rxPin.pinName]: step.txNet
          }
        }
      });
    } else if (step.kind === 'annotate_component') {
      const key = step.component || '_global';
      const idx = annotationOffsets.get(key) || 0;
      annotationOffsets.set(key, idx + 1);
      const ax = step.x;
      const ay = step.y + idx * 35;
      const tRes = await eda.sch_SourcePrimitiveText.add({
        projectId, schematicName, pageName,
        text: step.text,
        x: ax,
        y: ay
      });
      if (!tRes.ok) {
        throw new Error(`Text annotation failed: ${JSON.stringify(tRes.error)}`);
      }
      results.push({
        ruleId: step.ruleId,
        kind: step.kind,
        ok: true,
        details: { textId: tRes.value.primitiveId, x: ax, y: ay, text: step.text }
      });
    }
  } catch (err) {
    results.push({
      ruleId: step.ruleId,
      kind: step.kind,
      ok: false,
      details: { error: String(err && err.message ? err.message : err) }
    });
  }
}

await eda.sch_SourceDocument.waitForPersistReady({ projectId, schematicName, pageName });
return { projectId, schematicName, pageName, results };
"""


def repair_eprj3_project(
    source_project: Union[str, Path],
    *,
    output_project_dir: Optional[Union[str, Path]] = None,
    in_place: bool = False,
    annotate_only_unresolved: bool = True,
    client: Optional[EdaClient] = None,
) -> RepairSummary:
    """Review an `.eprj3` project, apply CLI auto-repairs, validate, and re-review."""
    src_path = Path(source_project).expanduser().resolve()
    src_dir = src_path.parent if src_path.is_file() else src_path

    if in_place:
        target_dir = src_dir
        manifests = list(target_dir.glob("*.eprj3"))
        if not manifests:
            raise FileNotFoundError(f"No .eprj3 manifest found in {target_dir}")
        target_manifest = manifests[0]
    else:
        if output_project_dir is None:
            target_dir = src_dir.parent / f"{src_dir.name}_repaired"
        else:
            target_dir = Path(output_project_dir).expanduser().resolve()
        target_manifest = _clone_eprj3_project(src_dir, target_dir)

    # 1. Pre-repair parse & review
    before_proj = parse_eprj3_project(target_manifest)
    before_ir = build_hardware_ir(before_proj)
    before_report: ReviewReport = review_hardware(before_proj, before_ir)

    existing_designators = {c.designator for c in before_proj.components.values() if c.designator}
    max_x = max((c.x for c in before_proj.components.values()), default=1500.0)
    max_y = max((c.y for c in before_proj.components.values()), default=1200.0)

    steps: List[Dict[str, Any]] = []
    action_summaries: Dict[int, str] = {}

    for finding in before_report.findings:
        action: Optional[RepairAction] = finding.repair_action
        if not action or not action.auto_fixable:
            continue
        if action.kind == "add_i2c_pullup":
            missing_nets = list(action.params.get("missing_nets", []))
            res_designators = _next_resistor_designators(existing_designators, len(missing_nets))
            items = [
                {
                    "designator": des,
                    "net": net_name,
                    "rail": action.params.get("target_rail", "VDD_1V8"),
                    "resistorDevice": action.params.get("resistor_device", "0402WGF4701TCE"),
                }
                for des, net_name in zip(res_designators, missing_nets)
            ]
            action_summaries[len(steps)] = action.summary
            steps.append({"ruleId": finding.rule_id, "kind": "add_i2c_pullup", "items": items})

        elif action.kind == "swap_uart_nets":
            action_summaries[len(steps)] = action.summary
            steps.append(
                {
                    "ruleId": finding.rule_id,
                    "kind": "swap_uart_nets",
                    "component": action.params["component"],
                    "componentId": action.params["component_id"],
                    "txPinNumber": action.params["tx_pin_number"],
                    "rxPinNumber": action.params["rx_pin_number"],
                    "txNet": action.params["tx_net"],
                    "rxNet": action.params["rx_net"],
                }
            )

        elif action.kind == "annotate_component" and annotate_only_unresolved:
            comp_des = action.params.get("component", "")
            comp = before_proj.component_by_designator(comp_des) if comp_des else None
            ax = (comp.x - 100) if comp else (max_x + 200)
            ay = (comp.y + 180) if comp else max_y
            action_summaries[len(steps)] = action.summary
            steps.append(
                {
                    "ruleId": finding.rule_id,
                    "kind": "annotate_component",
                    "component": comp_des,
                    "x": ax,
                    "y": ay,
                    "text": action.params.get("text", finding.title),
                }
            )

    eda = client or EdaClient()
    executed: List[ExecutedRepair] = []

    if steps:
        opened = eda.open_project(target_manifest, headless=True, mode="half_offline")
        sid = opened["sessionId"]
        try:
            plan = {
                "pullupX": max_x + 280,
                "pullupStartY": max_y,
                "steps": steps,
            }
            res = eda.invoke(sid, JS_REPAIR_SCRIPT, args={"plan": plan}, timeout_ms=120000)
            raw_results = (res.value or {}).get("results", [])
            for idx, item in enumerate(raw_results):
                executed.append(
                    ExecutedRepair(
                        rule_id=str(item.get("ruleId", "")),
                        kind=str(item.get("kind", "")),
                        summary=action_summaries.get(idx, ""),
                        ok=bool(item.get("ok", False)),
                        details=dict(item.get("details") or {}),
                    )
                )
        finally:
            eda.close_session(sid, destroy=True)

    # 2. Official LCEDA format validate gate across all .esch2 sheets
    esch2_files = sorted(target_dir.glob("sch/**/*.esch2"))
    all_valid = bool(esch2_files)
    validated_paths: List[str] = []
    for esch2 in esch2_files:
        val = eda.validate_file(esch2)
        validated_paths.append(str(esch2))
        if not val.ok:
            all_valid = False

    # 3. Post-repair re-parse & re-review verification
    after_proj = parse_eprj3_project(target_manifest)
    after_ir = build_hardware_ir(after_proj)
    after_report = review_hardware(after_proj, after_ir)

    before_rules = [f.rule_id for f in before_report.findings if f.severity == "ERROR"]
    after_rules = [f.rule_id for f in after_report.findings if f.severity == "ERROR"]
    after_counter = list(after_rules)
    resolved: List[str] = []
    for r in before_rules:
        if r in after_counter:
            after_counter.remove(r)
        else:
            resolved.append(r)

    return RepairSummary(
        source_project=str(src_dir),
        target_project=str(target_dir),
        before_errors=before_report.error_count,
        after_errors=after_report.error_count,
        resolved_rules=resolved,
        remaining_rules=after_rules,
        executed_actions=executed,
        format_validate_ok=all_valid,
        format_validate_files=validated_paths,
    )


def format_repair_markdown(summary: RepairSummary) -> str:
    """Format a RepairSummary into a clear before/after verification report."""
    lines: List[str] = [
        "# SchemDTS 自动修图闭环验证报告",
        "",
        f"- **源工程**：`{summary.source_project}`",
        f"- **修复输出工程**：`{summary.target_project}`",
        f"- **修复前 ERROR 数**：`{summary.before_errors}` → **修复后 ERROR 数**：`{summary.after_errors}`",
        f"- **已自动清零规则**：{', '.join(f'`{r}`' for r in summary.resolved_rules) or '无'}",
        f"- **待架构师决策（已落图批注）**：{', '.join(f'`{r}`' for r in summary.remaining_rules) or '无'}",
        f"- **官方 `LCEDA-Pro format validate` 门禁**：{'✅ 通过 (0 ERROR)' if summary.format_validate_ok else '❌ 未通过'}",
        "",
        "## 执行动作明细",
        "",
        "| # | 规则 | 动作类型 | 状态 | 说明 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for idx, act in enumerate(summary.executed_actions, start=1):
        status = "✅ 成功" if act.ok else "❌ 失败"
        lines.append(f"| {idx} | `{act.rule_id}` | `{act.kind}` | {status} | {act.summary} |")
    lines.append("")
    return "\n".join(lines)
