"""Native parser for JLCEDA Pro / EasyEDA Pro `.eprj3` folder projects.

Reads V3 log-structured `.esch2` files with eventual-consistency ticket
resolution, computes world-space pin coordinates, and reconstructs full
cross-sheet electrical connectivity (netlist) without requiring the GUI.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


@dataclass
class SymbolPinDef:
    pin_id: str
    part_id: str
    pin_number: str
    pin_name: str
    pin_type: str
    x: float
    y: float
    rotation: float
    length: float


@dataclass
class SymbolDoc:
    uuid: str
    title: str
    doc_type: int
    pins: List[SymbolPinDef] = field(default_factory=list)


@dataclass
class DeviceDoc:
    uuid: str
    title: str
    tags: List[str] = field(default_factory=list)
    attributes: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PinConnectionPoint:
    component_id: str
    designator: str
    pin_number: str
    pin_name: str
    pin_type: str
    world_x: float
    world_y: float


@dataclass
class ComponentInstance:
    primitive_id: str
    sheet: str
    designator: str
    name: str
    device_title: str
    symbol_title: str
    value: str
    part_number: str
    lcsc_part: str
    footprint: str
    x: float
    y: float
    rotation: float
    is_mirror: bool
    is_net_flag: bool = False
    global_net_name: Optional[str] = None
    attributes: Dict[str, Any] = field(default_factory=dict)
    pins: List[PinConnectionPoint] = field(default_factory=list)


@dataclass
class NetPinRef:
    component_id: str
    designator: str
    device_title: str
    pin_number: str
    pin_name: str
    pin_type: str
    sheet: str


@dataclass
class ParsedNet:
    name: str
    explicit: bool
    pins: List[NetPinRef] = field(default_factory=list)
    sheets: List[str] = field(default_factory=list)


@dataclass
class ParsedProject:
    name: str
    root_dir: Path
    eprj3_file: Optional[Path]
    sheets: List[str] = field(default_factory=list)
    components: Dict[str, ComponentInstance] = field(default_factory=dict)
    nets: Dict[str, ParsedNet] = field(default_factory=dict)

    def component_by_designator(self, designator: str) -> Optional[ComponentInstance]:
        for comp in self.components.values():
            if comp.designator == designator:
                return comp
        return None

    def net_for_pin(self, designator: str, pin_number: str) -> Optional[str]:
        for net_name, net in self.nets.items():
            for ref in net.pins:
                if ref.designator == designator and ref.pin_number == str(pin_number):
                    return net_name
        return None


def _parse_v3_documents(text: str) -> List[Tuple[Dict[str, Any], Dict[Tuple[str, str], Tuple[int, Optional[Dict[str, Any]]]]]]:
    """Split a V3 `.esch2` stream into documents with ticket-resolved records."""
    docs: List[Tuple[Dict[str, Any], Dict[Tuple[str, str], Tuple[int, Optional[Dict[str, Any]]]]]] = []
    current_head: Optional[Dict[str, Any]] = None
    current_records: Dict[Tuple[str, str], Tuple[int, Optional[Dict[str, Any]]]] = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or "||" not in line:
            continue
        outer_str, rest = line.split("||", 1)
        inner_str = rest[:-1] if rest.endswith("|") else rest

        try:
            outer = json.loads(outer_str)
        except json.JSONDecodeError:
            continue

        inner: Optional[Dict[str, Any]]
        if inner_str == "" or inner_str == '""':
            inner = None
        else:
            try:
                parsed_inner = json.loads(inner_str)
                inner = parsed_inner if isinstance(parsed_inner, dict) else None
            except json.JSONDecodeError:
                inner = None

        rec_type = str(outer.get("type", ""))
        ticket = int(outer.get("ticket", 0) or 0)
        rec_id = str(outer.get("id", rec_type))

        if rec_type == "DOCHEAD":
            if current_head is not None:
                docs.append((current_head, current_records))
            current_head = inner or {}
            current_records = {}
            continue

        if current_head is None:
            continue

        key = (rec_type, rec_id)
        prev = current_records.get(key)
        if prev is None or ticket >= prev[0]:
            current_records[key] = (ticket, inner)

    if current_head is not None:
        docs.append((current_head, current_records))

    return docs


def _transform_point(
    px: float,
    py: float,
    cx: float,
    cy: float,
    rotation_deg: float,
    is_mirror: bool,
) -> Tuple[float, float]:
    lx = -px if is_mirror else px
    ly = py
    rad = math.radians(rotation_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    rx = lx * cos_a - ly * sin_a
    ry = lx * sin_a + ly * cos_a
    return (round(cx + rx, 3), round(cy + ry, 3))


def _coord_key(x: float, y: float) -> Tuple[int, int]:
    """Quantize coordinates to 0.01 grid units for exact endpoint matching."""
    return (int(round(x * 100)), int(round(y * 100)))


def _point_on_orthogonal_segment(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float, tol: float = 0.05
) -> bool:
    if abs(x1 - x2) <= tol and abs(px - x1) <= tol:
        return min(y1, y2) - tol <= py <= max(y1, y2) + tol
    if abs(y1 - y2) <= tol and abs(py - y1) <= tol:
        return min(x1, x2) - tol <= px <= max(x1, x2) + tol
    return False


class _UnionFind:
    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, x: str) -> str:
        if x not in self.parent:
            self.parent[x] = x
            return x
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def _extract_symbol_doc(
    head: Dict[str, Any],
    records: Dict[Tuple[str, str], Tuple[int, Optional[Dict[str, Any]]]],
) -> SymbolDoc:
    meta = (records.get(("META", "META")) or (0, None))[1] or {}
    sym = SymbolDoc(
        uuid=str(head.get("uuid", "")),
        title=str(meta.get("title", "")),
        doc_type=int(meta.get("docType", 2) or 2),
    )

    pin_attrs: Dict[str, Dict[str, str]] = {}
    for (rec_type, _rec_id), (_ticket, inner) in records.items():
        if rec_type == "ATTR" and inner:
            pid = str(inner.get("parentId", ""))
            key = str(inner.get("key", ""))
            val = inner.get("value")
            if pid and key and val is not None:
                pin_attrs.setdefault(pid, {})[key] = str(val)

    for (rec_type, rec_id), (_ticket, inner) in records.items():
        if rec_type != "PIN" or not inner:
            continue
        attrs = pin_attrs.get(rec_id, {})
        sym.pins.append(
            SymbolPinDef(
                pin_id=rec_id,
                part_id=str(inner.get("partId", "")),
                pin_number=attrs.get("Pin Number", ""),
                pin_name=attrs.get("Pin Name", ""),
                pin_type=attrs.get("Pin Type", "UNSPECIFIED"),
                x=float(inner.get("x", 0.0) or 0.0),
                y=float(inner.get("y", 0.0) or 0.0),
                rotation=float(inner.get("rotation", 0.0) or 0.0),
                length=float(inner.get("length", 0.0) or 0.0),
            )
        )
    return sym


def _extract_device_doc(
    head: Dict[str, Any],
    records: Dict[Tuple[str, str], Tuple[int, Optional[Dict[str, Any]]]],
) -> DeviceDoc:
    meta = (records.get(("META", "META")) or (0, None))[1] or {}
    return DeviceDoc(
        uuid=str(head.get("uuid", "")),
        title=str(meta.get("title", "")),
        tags=list(meta.get("tags") or []),
        attributes=dict(meta.get("attributes") or {}),
    )


def parse_esch2_sheet(
    esch2_path: Path,
    *,
    symbols_cache: Optional[Dict[str, SymbolDoc]] = None,
    devices_cache: Optional[Dict[str, DeviceDoc]] = None,
) -> Tuple[str, List[ComponentInstance], Dict[str, ParsedNet]]:
    """Parse a single `.esch2` schematic sheet into components and local nets."""
    text = esch2_path.read_text(encoding="utf-8")
    docs = _parse_v3_documents(text)

    symbols = symbols_cache if symbols_cache is not None else {}
    devices = devices_cache if devices_cache is not None else {}
    sch_pages: List[Tuple[Dict[str, Any], Dict[Tuple[str, str], Tuple[int, Optional[Dict[str, Any]]]]]] = []

    for head, records in docs:
        doc_type = head.get("docType")
        if doc_type == "SYMBOL":
            sym = _extract_symbol_doc(head, records)
            if sym.uuid:
                symbols[sym.uuid] = sym
        elif doc_type == "DEVICE":
            dev = _extract_device_doc(head, records)
            if dev.uuid:
                devices[dev.uuid] = dev
        elif doc_type == "SCH_PAGE":
            sch_pages.append((head, records))

    sheet_name = esch2_path.stem
    all_components: List[ComponentInstance] = []
    sheet_nets: Dict[str, ParsedNet] = {}

    for _head, records in sch_pages:
        meta = (records.get(("META", "META")) or (0, None))[1] or {}
        if meta.get("title"):
            sheet_name = str(meta["title"])

        # Collect attributes keyed by parentId
        attrs_by_parent: Dict[str, Dict[str, Any]] = {}
        for (rec_type, _rec_id), (_ticket, inner) in records.items():
            if rec_type == "ATTR" and inner:
                parent_id = str(inner.get("parentId", ""))
                key = str(inner.get("key", ""))
                if parent_id and key and inner.get("value") is not None:
                    attrs_by_parent.setdefault(parent_id, {})[key] = inner["value"]

        uf = _UnionFind()
        explicit_net_nodes: Dict[str, str] = {}
        pin_node_map: Dict[str, NetPinRef] = {}
        point_nodes: Dict[Tuple[int, int], Tuple[float, float, str]] = {}

        def get_point_node(x: float, y: float) -> str:
            ck = _coord_key(x, y)
            if ck not in point_nodes:
                node = f"PT:{ck[0]},{ck[1]}"
                point_nodes[ck] = (x, y, node)
                uf.find(node)
            return point_nodes[ck][2]

        # 1. Components & Pins
        for (rec_type, rec_id), (_ticket, inner) in records.items():
            if rec_type != "COMPONENT" or not inner:
                continue
            comp_attrs = attrs_by_parent.get(rec_id, {})
            sym_uuid = str(comp_attrs.get("Symbol", ""))
            dev_uuid = str(comp_attrs.get("Device", ""))
            sym_doc = symbols.get(sym_uuid)
            dev_doc = devices.get(dev_uuid)

            dev_attrs = dev_doc.attributes if dev_doc else {}
            merged_attrs = {**dev_attrs, **comp_attrs}

            designator = str(comp_attrs.get("Designator") or "")
            global_net = comp_attrs.get("Global Net Name")
            is_net_flag = bool(
                (sym_doc and sym_doc.doc_type in (18, 19, 25))
                or (global_net and not designator)
            )

            device_title = (
                (dev_doc.title if dev_doc else "")
                or str(merged_attrs.get("Name") or "")
                or (sym_doc.title if sym_doc else "")
            )
            value = str(
                merged_attrs.get("Value")
                or merged_attrs.get("Resistance")
                or merged_attrs.get("Capacitance")
                or merged_attrs.get("Name")
                or device_title
            )
            part_number = str(
                merged_attrs.get("Manufacturer Part")
                or merged_attrs.get("DeviceName")
                or device_title
            )
            lcsc_part = str(merged_attrs.get("Supplier Part") or "")
            footprint = str(merged_attrs.get("Footprint") or "")

            cx = float(inner.get("x", 0.0) or 0.0)
            cy = float(inner.get("y", 0.0) or 0.0)
            rot = float(inner.get("rotation", 0.0) or 0.0)
            mirror = bool(inner.get("isMirror", False))
            part_id = str(inner.get("partId", ""))

            comp = ComponentInstance(
                primitive_id=rec_id,
                sheet=sheet_name,
                designator=designator,
                name=str(merged_attrs.get("Name") or device_title),
                device_title=device_title,
                symbol_title=sym_doc.title if sym_doc else "",
                value=value,
                part_number=part_number,
                lcsc_part=lcsc_part,
                footprint=footprint,
                x=cx,
                y=cy,
                rotation=rot,
                is_mirror=mirror,
                is_net_flag=is_net_flag,
                global_net_name=str(global_net) if global_net else None,
                attributes=merged_attrs,
            )

            if sym_doc:
                matching_pins = [p for p in sym_doc.pins if not part_id or not p.part_id or p.part_id == part_id]
                if not matching_pins:
                    matching_pins = sym_doc.pins
                for pdef in matching_pins:
                    wx, wy = _transform_point(pdef.x, pdef.y, cx, cy, rot, mirror)
                    pt_node = get_point_node(wx, wy)
                    pin_pt = PinConnectionPoint(
                        component_id=rec_id,
                        designator=designator,
                        pin_number=pdef.pin_number,
                        pin_name=pdef.pin_name,
                        pin_type=pdef.pin_type,
                        world_x=wx,
                        world_y=wy,
                    )
                    comp.pins.append(pin_pt)

                    if is_net_flag:
                        flag_net = str(global_net or comp_attrs.get("Name") or "").strip()
                        if flag_net:
                            net_node = f"NET:{flag_net}"
                            explicit_net_nodes[net_node] = flag_net
                            uf.union(pt_node, net_node)
                    else:
                        pnode = f"PIN:{rec_id}:{pdef.pin_number}"
                        pin_node_map[pnode] = NetPinRef(
                            component_id=rec_id,
                            designator=designator,
                            device_title=device_title,
                            pin_number=pdef.pin_number,
                            pin_name=pdef.pin_name,
                            pin_type=pdef.pin_type,
                            sheet=sheet_name,
                        )
                        uf.union(pnode, pt_node)

            all_components.append(comp)

        # 2. Wires & Lines
        segments: List[Tuple[str, float, float, float, float]] = []
        for (rec_type, rec_id), (_ticket, inner) in records.items():
            if rec_type == "WIRE" and inner is not None:
                wnode = f"WIRE:{rec_id}"
                uf.find(wnode)
                w_attrs = attrs_by_parent.get(rec_id, {})
                net_label = w_attrs.get("NET")
                if net_label:
                    net_str = str(net_label).strip()
                    if net_str:
                        net_node = f"NET:{net_str}"
                        explicit_net_nodes[net_node] = net_str
                        uf.union(wnode, net_node)

        for (rec_type, _rec_id), (_ticket, inner) in records.items():
            if rec_type == "LINE" and inner:
                line_group = str(inner.get("lineGroup", ""))
                x1 = float(inner.get("startX", 0.0) or 0.0)
                y1 = float(inner.get("startY", 0.0) or 0.0)
                x2 = float(inner.get("endX", 0.0) or 0.0)
                y2 = float(inner.get("endY", 0.0) or 0.0)
                p1_node = get_point_node(x1, y1)
                p2_node = get_point_node(x2, y2)
                uf.union(p1_node, p2_node)
                if line_group:
                    wnode = f"WIRE:{line_group}"
                    uf.union(wnode, p1_node)
                    segments.append((wnode, x1, y1, x2, y2))

        # 3. T-junction check: endpoints resting on orthogonal wire segments
        if segments and point_nodes:
            for (_ck, (px, py, pt_node)) in list(point_nodes.items()):
                for wnode, x1, y1, x2, y2 in segments:
                    if _point_on_orthogonal_segment(px, py, x1, y1, x2, y2):
                        uf.union(pt_node, wnode)

        # 4. Group pins into connected components
        groups_pins: Dict[str, List[NetPinRef]] = {}
        groups_names: Dict[str, Set[str]] = {}

        for pnode, pin_ref in pin_node_map.items():
            root = uf.find(pnode)
            groups_pins.setdefault(root, []).append(pin_ref)

        for net_node, net_name in explicit_net_nodes.items():
            root = uf.find(net_node)
            groups_names.setdefault(root, set()).add(net_name)

        auto_idx = 1
        for root, pins in groups_pins.items():
            names = sorted(groups_names.get(root, set()))
            if names:
                net_name = names[0]
                explicit = True
            else:
                if len(pins) < 2:
                    # Single unconnected pin — skip creating bogus net
                    continue
                net_name = f"N${sheet_name}_{auto_idx}"
                auto_idx += 1
                explicit = False

            if net_name not in sheet_nets:
                sheet_nets[net_name] = ParsedNet(
                    name=net_name,
                    explicit=explicit,
                    pins=[],
                    sheets=[sheet_name],
                )
            sheet_nets[net_name].pins.extend(pins)

    return sheet_name, all_components, sheet_nets


def parse_eprj3_project(path: Path | str) -> ParsedProject:
    """Parse an entire `.eprj3` project folder (or `.eprj3` manifest file)."""
    target = Path(path).expanduser().resolve()
    if target.is_file() and target.suffix == ".eprj3":
        root_dir = target.parent
        eprj3_file: Optional[Path] = target
    elif target.is_dir():
        root_dir = target
        manifests = list(target.glob("*.eprj3"))
        eprj3_file = manifests[0] if manifests else None
    else:
        raise FileNotFoundError(f"eprj3 project path not found: {target}")

    project_name = root_dir.name
    if eprj3_file and eprj3_file.is_file():
        try:
            meta = json.loads(eprj3_file.read_text(encoding="utf-8"))
            project_name = str(meta.get("name") or project_name)
        except json.JSONDecodeError:
            pass

    esch2_files = sorted(root_dir.glob("sch/**/*.esch2"))
    if not esch2_files:
        esch2_files = sorted(root_dir.rglob("*.esch2"))

    project = ParsedProject(
        name=project_name,
        root_dir=root_dir,
        eprj3_file=eprj3_file,
    )

    symbols_cache: Dict[str, SymbolDoc] = {}
    devices_cache: Dict[str, DeviceDoc] = {}

    for esch2 in esch2_files:
        sheet_name, comps, local_nets = parse_esch2_sheet(
            esch2, symbols_cache=symbols_cache, devices_cache=devices_cache
        )
        project.sheets.append(sheet_name)
        for comp in comps:
            if not comp.is_net_flag:
                project.components[comp.primitive_id] = comp

        for net_name, local_net in local_nets.items():
            if net_name not in project.nets:
                project.nets[net_name] = ParsedNet(
                    name=net_name,
                    explicit=local_net.explicit,
                    pins=list(local_net.pins),
                    sheets=list(local_net.sheets),
                )
            else:
                existing = project.nets[net_name]
                existing.pins.extend(local_net.pins)
                for s in local_net.sheets:
                    if s not in existing.sheets:
                        existing.sheets.append(s)

    # Deduplicate pins per net deterministically
    for net in project.nets.values():
        seen: Set[Tuple[str, str]] = set()
        deduped: List[NetPinRef] = []
        for ref in sorted(net.pins, key=lambda r: (r.designator, r.pin_number)):
            key = (ref.component_id, ref.pin_number)
            if key not in seen:
                seen.add(key)
                deduped.append(ref)
        net.pins = deduped

    return project
