"""读取结构化模型（model/quote_approval.yaml），提供只读视图给渲染、建表与校验使用。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

import yaml

MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "model", "quote_approval.yaml")

LANE_ORDER = ("LK", "ZS", "ZG", "CW", "GL", "PT")


@dataclass(frozen=True)
class Lane:
    id: str
    name: str
    actor: str


@dataclass(frozen=True)
class Node:
    id: str
    kind: str
    lane: str
    col: float
    dy: float
    seq: int
    title: str
    input: str = ""
    action: str = ""
    output: str = ""
    state_in: str = ""
    state_out: str = ""
    rules: tuple[str, ...] = ()
    note: str = ""
    gateway_type: str = ""
    span_lanes: int = 1
    timeout: str = ""
    external: bool = False


@dataclass(frozen=True)
class Edge:
    id: str
    src: str
    dst: str
    label: str = ""
    style: str = "flow"


@dataclass(frozen=True)
class StateSpec:
    code: str
    name: str
    desc: str
    terminal: bool


@dataclass(frozen=True)
class Transition:
    id: str
    src: str
    dst: str
    trigger: str
    role: str
    diag: str
    guard: str


@dataclass(frozen=True)
class Tier:
    id: str
    name: str
    threshold_expr: str
    chain: tuple[str, ...]
    reminder_hours: int
    escalate_hours: int


@dataclass(frozen=True)
class Model:
    meta: dict[str, Any]
    symbols: dict[str, Any]
    lanes: tuple[Lane, ...]
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]
    states: tuple[StateSpec, ...]
    transitions: tuple[Transition, ...]
    tiers: tuple[Tier, ...]
    sla: tuple[dict[str, Any], ...]
    version_rules: tuple[dict[str, str], ...]
    rules: dict[str, str]
    escalate_flags: tuple[str, ...]
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    # --- 查询辅助 -------------------------------------------------------
    def node(self, node_id: str) -> Node:
        for n in self.nodes:
            if n.id == node_id:
                return n
        raise KeyError(node_id)

    def lane(self, lane_id: str) -> Lane:
        for lane in self.lanes:
            if lane.id == lane_id:
                return lane
        raise KeyError(lane_id)

    def state(self, code: str) -> StateSpec:
        for s in self.states:
            if s.code == code:
                return s
        raise KeyError(code)

    def state_by_name(self, name: str) -> StateSpec:
        for s in self.states:
            if s.name == name:
                return s
        raise KeyError(name)

    def tier(self, tier_id: str) -> Tier:
        for t in self.tiers:
            if t.id == tier_id:
                return t
        raise KeyError(tier_id)

    def tasks(self) -> tuple[Node, ...]:
        return tuple(n for n in self.nodes if n.kind == "task")

    def gateways(self) -> tuple[Node, ...]:
        return tuple(n for n in self.nodes if n.kind == "gateway")

    def out_edges(self, node_id: str) -> tuple[Edge, ...]:
        return tuple(e for e in self.edges if e.src == node_id)

    def in_edges(self, node_id: str) -> tuple[Edge, ...]:
        return tuple(e for e in self.edges if e.dst == node_id)


def load_model(path: str | None = None) -> Model:
    path = path or MODEL_PATH
    with open(path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    lanes = tuple(Lane(**item) for item in raw["lanes"])
    nodes = tuple(
        Node(
            id=item["id"],
            kind=item["kind"],
            lane=item["lane"],
            col=float(item["col"]),
            dy=float(item.get("dy", 0)),
            seq=int(item.get("seq", 0)),
            title=item["title"],
            input=item.get("input", ""),
            action=item.get("action", ""),
            output=item.get("output", ""),
            state_in=item.get("state_in", ""),
            state_out=item.get("state_out", ""),
            rules=tuple(item.get("rules", []) or ()),
            note=item.get("note", ""),
            gateway_type=item.get("gateway_type", ""),
            span_lanes=int(item.get("span_lanes", 1)),
            timeout=item.get("timeout", ""),
            external=bool(item.get("external", False)),
        )
        for item in raw["nodes"]
    )
    edges = tuple(Edge(**item) for item in raw["edges"])
    states = tuple(StateSpec(**item) for item in raw["states"])
    transitions = tuple(
        Transition(
            id=item["id"],
            src=item["from"],
            dst=item["to"],
            trigger=item["trigger"],
            role=item["role"],
            diag=item["diag"],
            guard=item["guard"],
        )
        for item in raw["transitions"]
    )
    tiers = tuple(
        Tier(
            id=item["id"],
            name=item["name"],
            threshold_expr=str(item["threshold_expr"]),
            chain=tuple(item["chain"]),
            reminder_hours=int(item["timeout_reminder_hours"]),
            escalate_hours=int(item["timeout_escalate_hours"]),
        )
        for item in raw["routing"]["tiers"]
    )
    return Model(
        meta=raw["meta"],
        symbols=raw["symbols"],
        lanes=lanes,
        nodes=nodes,
        edges=edges,
        states=states,
        transitions=transitions,
        tiers=tiers,
        sla=tuple(raw["routing"]["sla"]),
        version_rules=tuple(raw["version_rules"]),
        rules=raw["rules"],
        escalate_flags=tuple(raw["routing"]["escalate_flags"]),
        raw=raw,
    )
