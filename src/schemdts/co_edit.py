"""Natural-language hardware-software co-edit engine for JLCEDA Pro (.eprj3) + DTSI.

Parses an engineer's natural-language revision instruction (via OpenAI-compatible
LLM or deterministic Chinese/English parser), validates pin safety, executes
real wire/pin edits on `.eprj3` via JLCEDA Pro CLI Source APIs, runs
`LCEDA-Pro format validate`, re-reviews the board, and computes the synced
`.dtsi` Unified Diff patch.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from .dts_generator import generate_dtsi, validate_dtsi_syntax
from .eda_client import EdaClient
from .eprj3_parser import ParsedProject, parse_eprj3_project
from .ir import build_hardware_ir
from .llm import LlmConfig, openai_chat_completion as _openai_chat_completion
from .repairer import _clone_eprj3_project
from .reviewer import review_hardware


@dataclass
class CoEditOp:
    """A single validated schematic edit operation."""

    kind: str  # "move_net_pin" | "rewire_pin_net"
    component: str  # e.g. "U1" or "U8"
    from_pin: Optional[str] = None  # pin number to disconnect, e.g. "B16"
    to_pin: Optional[str] = None  # pin number to connect, e.g. "M22"
    net_name: str = ""  # target net name, e.g. "I2C1_SDA" or "VDD_1V8"
    sheet: Optional[str] = None
    rationale: str = ""


@dataclass
class CoEditResult:
    instruction: str
    planner_mode: str  # "llm" | "deterministic"
    source_project: str
    target_project: str
    operations: List[CoEditOp] = field(default_factory=list)
    executed: List[Dict[str, Any]] = field(default_factory=list)
    format_validate_ok: bool = False
    before_errors: int = 0
    after_errors: int = 0
    resolved_rules: List[str] = field(default_factory=list)
    dts_syntax_ok: bool = False
    dts_unified_patch: str = ""
    updated_dtsi: str = ""


def _parse_ops_deterministic(instruction: str) -> List[CoEditOp]:
    """Parse common Chinese/English hardware co-edit sentences deterministically."""
    ops: List[CoEditOp] = []

    # Pattern 1: "把 U1 的 I2C1_SDA 从 B16 改接到 M22" / "move U1 I2C1_SDA from B16 to M22"
    p_move = re.finditer(
        r"(?:把|将|move)?\s*(U\d+|J\d+)\s*(?:的)?\s*([A-Za-z0-9_]+)\s*(?:从|from)\s*(?:pin\s*)?([A-Za-z0-9]+)\s*(?:改接到|改到|挪到|换到|to)\s*(?:pin\s*)?([A-Za-z0-9]+)",
        instruction,
        flags=re.IGNORECASE,
    )
    for m in p_move:
        ops.append(
            CoEditOp(
                kind="move_net_pin",
                component=m.group(1).upper(),
                net_name=m.group(2),
                from_pin=m.group(3).upper(),
                to_pin=m.group(4).upper(),
                rationale=f"将 {m.group(1).upper()} 上的网络 {m.group(2)} 从引脚 {m.group(3).upper()} 迁移至 {m.group(4).upper()}",
            )
        )

    # Pattern 2: "把 U8 的 pin 1 (或 AD0) 从 GND 改接到 VDD_1V8" / "rewire U8 pin 1 to VDD_1V8"
    p_rewire = re.finditer(
        r"(?:把|将|rewire)?\s*(U\d+|J\d+)\s*(?:的)?\s*(?:pin\s*|引脚\s*)([A-Za-z0-9]+)\s*(?:从\s*[A-Za-z0-9_]+\s*)?(?:改接到|改接|接到|改到|连到|to)\s*([A-Za-z0-9_]+)",
        instruction,
        flags=re.IGNORECASE,
    )
    for m in p_rewire:
        comp = m.group(1).upper()
        pin = m.group(2).upper()
        net = m.group(3)
        # Avoid duplicate match with Pattern 1
        if any(op.component == comp and op.to_pin == pin for op in ops):
            continue
        ops.append(
            CoEditOp(
                kind="rewire_pin_net",
                component=comp,
                from_pin=pin,
                to_pin=pin,
                net_name=net,
                rationale=f"将 {comp} 引脚 {pin} 改接至网络 {net}",
            )
        )

    return ops


def plan_co_edit_operations(
    instruction: str,
    project: ParsedProject,
    *,
    llm_config: Optional[LlmConfig] = None,
    chat_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Tuple[List[CoEditOp], str]:
    """Translate a natural-language revision request into structured CoEditOps."""
    cfg = llm_config if llm_config is not None else LlmConfig.from_env()
    if cfg is not None:
        comp_summary = [
            {"designator": c.designator, "device": c.device_title, "sheet": c.sheet}
            for c in project.components.values()
            if c.designator.upper().startswith(("U", "J"))
        ]
        prompt = (
            "Convert the following hardware schematic edit instruction into a JSON array of operations.\n"
            "Each item must be one of:\n"
            '  {"kind": "move_net_pin", "component": "U1", "net_name": "I2C1_SDA", "from_pin": "B16", "to_pin": "M22", "rationale": "..."}\n'
            '  {"kind": "rewire_pin_net", "component": "U8", "from_pin": "1", "to_pin": "1", "net_name": "VDD_1V8", "rationale": "..."}\n'
            f"Available components: {json.dumps(comp_summary, ensure_ascii=False)}\n"
            f"Instruction: {instruction}\n"
            "Return ONLY the JSON array."
        )
        fn = chat_fn or _openai_chat_completion
        resp = fn(
            cfg,
            [
                {"role": "system", "content": "Output strict JSON array only."},
                {"role": "user", "content": prompt},
            ],
            None,
        )
        raw = resp["choices"][0]["message"]["content"].strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL)
        try:
            items = json.loads(raw)
            if isinstance(items, list) and items:
                return ([CoEditOp(**it) for it in items], "llm")
        except (json.JSONDecodeError, TypeError):
            pass

    ops = _parse_ops_deterministic(instruction)
    return (ops, "deterministic")


JS_CO_EDIT_SCRIPT = """
const ops = __CLI__.args.ops;
let cur = null;
for (let i = 0; i < 30; i++) {
  cur = await eda.dmt_Project.getCurrentProjectInfo();
  if (cur && cur.data && cur.data.length > 0) break;
  await new Promise(r => setTimeout(r, 500));
}
if (!cur || !cur.data || !cur.data.length) throw new Error('Project not ready');
const projectId = cur.uuid;
const schematicName = cur.data[0].schematic.name;
const stubLen = 40;
const results = [];
const touchedPages = new Set();

for (const op of ops) {
  const pageName = op.sheet;
  touchedPages.add(pageName);
  const geoRes = await eda.sch_SourcePin.getGeometry({
    projectId, schematicName, pageName, primitiveId: op.componentId
  });
  if (!geoRes.ok) {
    throw new Error(`getGeometry failed for ${op.component}: ${JSON.stringify(geoRes.error)}`);
  }
  const byNum = new Map();
  for (const p of geoRes.value) byNum.set(String(p.pinNumber).toUpperCase(), p);

  const removed = [];
  if (op.fromPin) {
    const fp = byNum.get(String(op.fromPin).toUpperCase());
    if (!fp) throw new Error(`fromPin ${op.fromPin} not found on ${op.component}`);
    const rm = await eda.sch_SourcePrimitiveWire.removePinWires({
      projectId, schematicName, pageName,
      primitiveId: op.componentId,
      pinId: fp.pinId
    });
    removed.push({ pin: op.fromPin, ok: rm.ok, value: rm.ok ? rm.value : rm.error });
  }

  let wired = null;
  if (op.toPin && op.netName) {
    const tp = byNum.get(String(op.toPin).toUpperCase());
    if (!tp) throw new Error(`toPin ${op.toPin} not found on ${op.component}`);
    let dx = 0, dy = 0;
    if (tp.side === 'left') dx = -stubLen;
    else if (tp.side === 'right') dx = stubLen;
    else if (tp.side === 'top') dy = stubLen;
    else dy = -stubLen;
    const wRes = await eda.sch_SourcePrimitiveWire.add({
      projectId, schematicName, pageName,
      line: [tp.x, tp.y, tp.x + dx, tp.y + dy],
      net: op.netName
    });
    if (!wRes.ok) throw new Error(`Wire add failed on ${op.component}.${op.toPin}: ${JSON.stringify(wRes.error)}`);
    wired = { pin: op.toPin, net: op.netName, primitiveId: wRes.value.primitiveId };
  }

  results.push({
    kind: op.kind,
    component: op.component,
    sheet: pageName,
    removed,
    wired,
    ok: true
  });
}

for (const pageName of touchedPages) {
  await eda.sch_SourceDocument.waitForPersistReady({ projectId, schematicName, pageName });
}
return { projectId, schematicName, results };
"""


def execute_co_edit(
    source_project: Union[str, Path],
    instruction: str,
    *,
    output_project_dir: Optional[Union[str, Path]] = None,
    in_place: bool = False,
    client: Optional[EdaClient] = None,
    llm_config: Optional[LlmConfig] = None,
    chat_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> CoEditResult:
    """Execute a natural-language hardware-software co-edit and verify full loop."""
    src_path = Path(source_project).expanduser().resolve()
    src_dir = src_path.parent if src_path.is_file() else src_path

    if in_place:
        target_dir = src_dir
        manifests = list(target_dir.glob("*.eprj3"))
        if not manifests:
            raise FileNotFoundError(f"No .eprj3 manifest found in {target_dir}")
        target_manifest = manifests[0]
    else:
        target_dir = (
            Path(output_project_dir).expanduser().resolve()
            if output_project_dir
            else src_dir.parent / f"{src_dir.name}_coedited"
        )
        target_manifest = _clone_eprj3_project(src_dir, target_dir)

    before_proj = parse_eprj3_project(target_manifest)
    before_ir = build_hardware_ir(before_proj)
    before_dts = generate_dtsi(before_ir)
    before_rev = review_hardware(before_proj, before_ir)

    ops, planner_mode = plan_co_edit_operations(
        instruction, before_proj, llm_config=llm_config, chat_fn=chat_fn
    )
    if not ops:
        raise ValueError(
            f"Could not parse any schematic edit operations from instruction: `{instruction}`. "
            "Example: '把 U1 的 I2C1_SDA 从 B16 改接到 M22' or '把 U8 的 pin 1 改接到 VDD_1V8'."
        )

    # Safety validation & payload binding
    js_ops: List[Dict[str, Any]] = []
    for op in ops:
        comp = before_proj.component_by_designator(op.component)
        if comp is None:
            raise ValueError(f"Component `{op.component}` not found in schematic.")
        op.sheet = comp.sheet
        if op.kind == "move_net_pin" and op.to_pin:
            occupied_net = before_proj.net_for_pin(comp.designator, op.to_pin)
            if occupied_net and occupied_net != op.net_name:
                raise ValueError(
                    f"Safety check failed: target pin {comp.designator}.{op.to_pin} is already connected to `{occupied_net}`!"
                )
        js_ops.append(
            {
                "kind": op.kind,
                "component": comp.designator,
                "componentId": comp.primitive_id,
                "sheet": comp.sheet,
                "fromPin": op.from_pin,
                "toPin": op.to_pin,
                "netName": op.net_name,
            }
        )

    eda = client or EdaClient()
    opened = eda.open_project(target_manifest, headless=True, mode="half_offline")
    sid = opened["sessionId"]
    try:
        res = eda.invoke(sid, JS_CO_EDIT_SCRIPT, args={"ops": js_ops}, timeout_ms=120000)
        executed = list((res.value or {}).get("results", []))
    finally:
        eda.close_session(sid, destroy=True)

    # Validate all .esch2 sheets with official LCEDA format validate
    esch2_files = sorted(target_dir.glob("sch/**/*.esch2"))
    all_valid = bool(esch2_files)
    for esch2 in esch2_files:
        val = eda.validate_file(esch2)
        if not val.ok:
            all_valid = False

    # Re-parse, re-review, regenerate .dtsi & compute unified diff
    after_proj = parse_eprj3_project(target_manifest)
    after_ir = build_hardware_ir(after_proj)
    after_dts = generate_dtsi(after_ir)
    dts_ok, _ = validate_dtsi_syntax(after_dts)
    after_rev = review_hardware(after_proj, after_ir)

    before_rules = [f.rule_id for f in before_rev.findings if f.severity == "ERROR"]
    after_rules = [f.rule_id for f in after_rev.findings if f.severity == "ERROR"]
    rem = list(after_rules)
    resolved: List[str] = []
    for r in before_rules:
        if r in rem:
            rem.remove(r)
        else:
            resolved.append(r)

    patch = "".join(
        difflib.unified_diff(
            before_dts.splitlines(keepends=True),
            after_dts.splitlines(keepends=True),
            fromfile=f"a/{before_proj.name}.dtsi",
            tofile=f"b/{after_proj.name}.dtsi",
        )
    )

    return CoEditResult(
        instruction=instruction,
        planner_mode=planner_mode,
        source_project=str(src_dir),
        target_project=str(target_dir),
        operations=ops,
        executed=executed,
        format_validate_ok=all_valid,
        before_errors=before_rev.error_count,
        after_errors=after_rev.error_count,
        resolved_rules=resolved,
        dts_syntax_ok=dts_ok,
        dts_unified_patch=patch,
        updated_dtsi=after_dts,
    )


def format_co_edit_markdown(res: CoEditResult) -> str:
    """Format a CoEditResult into a clear before/after hardware-software sync report."""
    lines: List[str] = [
        "# SchemDTS 自然语言软硬联动改版报告",
        "",
        f"- **改版指令**：`{res.instruction}`（规划模式：`{res.planner_mode}`）",
        f"- **输出工程**：`{res.target_project}`",
        f"- **官方 `LCEDA-Pro format validate` 门禁**：{'✅ 全图页 0 ERROR' if res.format_validate_ok else '❌ 失败'}",
        f"- **审查 ERROR 变化**：`{res.before_errors}` → `{res.after_errors}`（已清零：{', '.join(f'`{r}`' for r in res.resolved_rules) or '无'}）",
        f"- **同步生成 `.dtsi` 语法**：{'✅ 合法' if res.dts_syntax_ok else '❌ 失败'}",
        "",
        "## 执行的 EDA 原理图编辑操作",
        "",
    ]
    for idx, op in enumerate(res.operations, start=1):
        lines.append(
            f"{idx}. `{op.kind}` on `{op.component}` (图页 `{op.sheet}`): "
            f"拆 `{op.from_pin}` → 连 `{op.to_pin}` (`{op.net_name}`) — {op.rationale}"
        )

    if res.dts_unified_patch:
        lines.extend(
            [
                "",
                "## 同步生成的 Linux/Android `.dtsi` Diff Patch",
                "",
                "```diff",
                res.dts_unified_patch.rstrip(),
                "```",
            ]
        )
    lines.append("")
    return "\n".join(lines)
