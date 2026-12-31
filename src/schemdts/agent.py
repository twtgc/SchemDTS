"""OpenAI-compatible LLM Agent layer for SchemDTS (zero third-party dependencies).

Provides:
1. Tool-calling co-design Agent orchestrating `inspect`, `review`, `repair`,
   `generate`, `diff`, and `validate` tools over a real `.eprj3` project.
2. Unknown-chip semantic inference (compatible string, I2C address, IO voltage)
   for parts not covered by the deterministic knowledge table.
3. Graceful deterministic fallback when no LLM API key is configured so judges
   can reproduce core workflows out of the box.
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .co_edit import execute_co_edit, format_co_edit_markdown
from .datasheet_checker import audit_component_with_datasheet, format_datasheet_audit_markdown
from .drift_checker import compare_schematic_vs_dtsi, format_drift_markdown
from .dts_generator import generate_bringup_checklist, generate_dtsi, validate_dtsi_syntax
from .eda_client import EdaClient
from .eprj3_parser import parse_eprj3_project
from .ir import build_hardware_ir
from .llm import LlmConfig, openai_chat_completion as _openai_chat_completion
from .repairer import format_repair_markdown, repair_eprj3_project
from .reviewer import format_review_markdown, review_hardware


@dataclass
class AgentRunResult:
    mode: str  # "llm" | "deterministic_fallback"
    model: Optional[str]
    final_answer: str
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)


SYSTEM_PROMPT = (
    "You are SchemDTS, a senior Android/Linux embedded driver & hardware bring-up AI Agent. "
    "You operate directly on JLCEDA Pro (.eprj3) schematics via tools. "
    "Always inspect/review the real project before making claims, run repair + format validate "
    "when asked to fix hardware issues, and summarize concrete pin/net/DTS evidence in Chinese."
)


def _build_tool_specs() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "inspect_project",
                "description": "Parse a JLCEDA Pro .eprj3 project and extract Hardware IR (host SoC, power tree, I2C/SPI/UART buses, GPIOs).",
                "parameters": {
                    "type": "object",
                    "properties": {"project_path": {"type": "string"}},
                    "required": ["project_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "review_project",
                "description": "Run driver-grade ERC++ hardware review to detect missing pull-ups, I2C address conflicts, voltage mismatches, uncrossed UART, floating resets, and undriven rails.",
                "parameters": {
                    "type": "object",
                    "properties": {"project_path": {"type": "string"}},
                    "required": ["project_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "generate_dtsi_and_checklist",
                "description": "Generate Linux/Android .dtsi and Bring-up checklist from an .eprj3 project and verify DTS syntax.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "out_dts": {"type": "string"},
                        "out_checklist": {"type": "string"},
                    },
                    "required": ["project_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "diff_dtsi",
                "description": "Compare an .eprj3 schematic against a baseline .dtsi file to detect Pin Drift and produce a unified diff patch.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "baseline_dts_path": {"type": "string"},
                    },
                    "required": ["project_path", "baseline_dts_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "repair_project",
                "description": "Apply automated CLI Source API repairs (add missing I2C pull-ups, swap uncrossed UART TX/RX, annotate unresolved risks), run LCEDA format validate, and re-review.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "output_project_dir": {"type": "string"},
                    },
                    "required": ["project_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "datasheet_audit",
                "description": "Audit a component pin-by-pin against a Datasheet file (.md/.txt/.pdf) with exact source citations.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "datasheet_path": {"type": "string"},
                        "component": {"type": "string"},
                    },
                    "required": ["project_path", "datasheet_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "co_edit_project",
                "description": "Execute a natural-language hardware-software revision instruction (rewire/move pins in .eprj3 via CLI, validate, re-review, and output synced .dtsi patch).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_path": {"type": "string"},
                        "instruction": {"type": "string"},
                        "output_project_dir": {"type": "string"},
                    },
                    "required": ["project_path", "instruction"],
                },
            },
        },
    ]


class SchemDtsAgent:
    """Tool-calling co-design Agent with deterministic fallback."""

    def __init__(
        self,
        llm_config: Optional[LlmConfig] = None,
        *,
        chat_fn: Optional[Callable[[LlmConfig, List[Dict[str, Any]], Optional[List[Dict[str, Any]]]], Dict[str, Any]]] = None,
        eda_client: Optional[EdaClient] = None,
    ) -> None:
        self.llm_config = llm_config if llm_config is not None else LlmConfig.from_env()
        self._chat_fn = chat_fn or _openai_chat_completion
        self._eda_client = eda_client

    def _dispatch_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if name == "inspect_project":
            proj = parse_eprj3_project(args["project_path"])
            ir = build_hardware_ir(proj)
            return dataclasses.asdict(ir)

        if name == "review_project":
            proj = parse_eprj3_project(args["project_path"])
            ir = build_hardware_ir(proj)
            report = review_hardware(proj, ir)
            return {
                "error_count": report.error_count,
                "warning_count": report.warning_count,
                "findings": [dataclasses.asdict(f) for f in report.findings],
                "markdown": format_review_markdown(report),
            }

        if name == "generate_dtsi_and_checklist":
            proj = parse_eprj3_project(args["project_path"])
            ir = build_hardware_ir(proj)
            dts = generate_dtsi(ir)
            ok, errs = validate_dtsi_syntax(dts)
            checklist = generate_bringup_checklist(ir)
            if args.get("out_dts"):
                p = Path(args["out_dts"])
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(dts, encoding="utf-8")
            if args.get("out_checklist"):
                p = Path(args["out_checklist"])
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(checklist, encoding="utf-8")
            return {"syntax_ok": ok, "syntax_errors": errs, "dtsi": dts, "checklist": checklist}

        if name == "diff_dtsi":
            proj = parse_eprj3_project(args["project_path"])
            ir = build_hardware_ir(proj)
            base_path = Path(args["baseline_dts_path"])
            report = compare_schematic_vs_dtsi(ir, base_path.read_text(encoding="utf-8"), baseline_name=base_path.name)
            return {
                "has_drift": report.has_drift,
                "items": [dataclasses.asdict(i) for i in report.items],
                "markdown": format_drift_markdown(report),
            }

        if name == "repair_project":
            summary = repair_eprj3_project(
                args["project_path"],
                output_project_dir=args.get("output_project_dir"),
                client=self._eda_client,
            )
            return {
                **dataclasses.asdict(summary),
                "markdown": format_repair_markdown(summary),
            }

        if name == "datasheet_audit":
            proj = parse_eprj3_project(args["project_path"])
            ir = build_hardware_ir(proj)
            report = audit_component_with_datasheet(
                proj, ir, args["datasheet_path"], component_designator=args.get("component"),
                llm_config=self.llm_config, chat_fn=self._chat_fn,
            )
            return {
                **dataclasses.asdict(report),
                "markdown": format_datasheet_audit_markdown(report),
            }

        if name == "co_edit_project":
            res = execute_co_edit(
                args["project_path"],
                args["instruction"],
                output_project_dir=args.get("output_project_dir"),
                client=self._eda_client,
                llm_config=self.llm_config,
                chat_fn=self._chat_fn,
            )
            return {
                **dataclasses.asdict(res),
                "markdown": format_co_edit_markdown(res),
            }

        raise ValueError(f"Unknown agent tool: {name}")

    def infer_unknown_chip_profile(self, device_title: str, pin_names: List[str]) -> Optional[Dict[str, Any]]:
        """Use LLM to infer Linux compatible, default I2C addr, and IO voltage range for unknown chips."""
        if not self.llm_config:
            return None
        prompt = (
            f"Given an embedded/Android hardware IC `{device_title}` with schematic pins {pin_names[:24]}, "
            "return ONLY a compact JSON object with keys: "
            "`compatible` (Linux DT compatible string), `node_prefix` (e.g. sensor/codec/pmic), "
            "`default_addr` (7-bit hex string like '0x48' or null), "
            "`io_v_min_mv` (int or null), `io_v_max_mv` (int or null)."
        )
        resp = self._chat_fn(
            self.llm_config,
            [
                {"role": "system", "content": "Output valid JSON only, no markdown fences."},
                {"role": "user", "content": prompt},
            ],
            None,
        )
        content = resp["choices"][0]["message"]["content"].strip()
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return None

    def run(
        self,
        goal: str,
        *,
        project_path: str,
        baseline_dts: Optional[str] = None,
        output_project_dir: Optional[str] = None,
        max_steps: int = 8,
    ) -> AgentRunResult:
        """Run an end-to-end Agent session for a user goal on a target `.eprj3` project."""
        if self.llm_config is None:
            return self._run_deterministic_fallback(
                goal,
                project_path=project_path,
                baseline_dts=baseline_dts,
                output_project_dir=output_project_dir,
            )

        tools = _build_tool_specs()
        context_lines = [f"用户目标：{goal}", f"目标工程路径：{project_path}"]
        if baseline_dts:
            context_lines.append(f"基线 .dtsi 路径：{baseline_dts}")
        if output_project_dir:
            context_lines.append(f"修复输出目录：{output_project_dir}")

        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "\n".join(context_lines)},
        ]
        tool_log: List[Dict[str, Any]] = []

        for _ in range(max_steps):
            resp = self._chat_fn(self.llm_config, messages, tools)
            msg = resp["choices"][0]["message"]
            messages.append(msg)
            calls = msg.get("tool_calls") or []
            if not calls:
                return AgentRunResult(
                    mode="llm",
                    model=self.llm_config.model,
                    final_answer=str(msg.get("content") or ""),
                    tool_calls=tool_log,
                )

            for call in calls:
                fn_name = call["function"]["name"]
                fn_args = json.loads(call["function"].get("arguments") or "{}")
                try:
                    tool_out = self._dispatch_tool(fn_name, fn_args)
                except Exception as exc:
                    tool_out = {"error": str(exc)}
                tool_log.append({"tool": fn_name, "args": fn_args, "ok": "error" not in tool_out})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "name": fn_name,
                        "content": json.dumps(tool_out, ensure_ascii=False)[:12000],
                    }
                )

        return AgentRunResult(
            mode="llm",
            model=self.llm_config.model,
            final_answer="达到最大工具调用轮次限制，请缩小任务范围后重试。",
            tool_calls=tool_log,
        )

    def _run_deterministic_fallback(
        self,
        goal: str,
        *,
        project_path: str,
        baseline_dts: Optional[str] = None,
        output_project_dir: Optional[str] = None,
    ) -> AgentRunResult:
        """Deterministic intent router when no LLM API key is present."""
        g_lower = goal.lower()
        tool_log: List[Dict[str, Any]] = []
        sections: List[str] = [
            "> 当前未检测到 `SCHEMDTS_LLM_API_KEY` / `OPENAI_API_KEY`，已自动切换至**确定性软硬协同流水线模式**（配置 API Key 后可开启大模型自由推理与未知芯片语义补全）。",
            "",
        ]

        want_repair = any(k in g_lower for k in ("修", "repair", "fix", "补上拉", "闭环"))
        want_diff = bool(baseline_dts) or any(k in g_lower for k in ("diff", "drift", "漂移", "改版", "对比"))
        want_dts = any(k in g_lower for k in ("dts", "设备树", "bring", "生成", "generate"))

        # Always run review first
        rev_out = self._dispatch_tool("review_project", {"project_path": project_path})
        tool_log.append({"tool": "review_project", "args": {"project_path": project_path}, "ok": True})
        sections.append(rev_out["markdown"])

        active_project = project_path
        if want_repair and rev_out["error_count"] > 0:
            rep_args: Dict[str, Any] = {"project_path": project_path}
            if output_project_dir:
                rep_args["output_project_dir"] = output_project_dir
            rep_out = self._dispatch_tool("repair_project", rep_args)
            tool_log.append({"tool": "repair_project", "args": rep_args, "ok": True})
            sections.append(rep_out["markdown"])
            active_project = rep_out["target_project"]

        if want_diff and baseline_dts:
            diff_out = self._dispatch_tool(
                "diff_dtsi",
                {"project_path": active_project, "baseline_dts_path": baseline_dts},
            )
            tool_log.append({"tool": "diff_dtsi", "args": {"project_path": active_project}, "ok": True})
            sections.append(diff_out["markdown"])

        if want_dts or (not want_repair and not want_diff):
            gen_out = self._dispatch_tool("generate_dtsi_and_checklist", {"project_path": active_project})
            tool_log.append({"tool": "generate_dtsi_and_checklist", "args": {"project_path": active_project}, "ok": True})
            sections.append("## 自动生成的 `.dtsi`\n\n```dts\n" + gen_out["dtsi"].rstrip() + "\n```\n")

        return AgentRunResult(
            mode="deterministic_fallback",
            model=None,
            final_answer="\n".join(sections),
            tool_calls=tool_log,
        )
