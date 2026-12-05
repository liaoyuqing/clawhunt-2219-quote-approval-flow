"""导出 Mermaid 文本版泳道图（便于在 Markdown / 平台正文中直接阅读）。"""
from __future__ import annotations

import os

from .model import LANE_ORDER, Model

SHAPE = {
    "start": ("([", "])"),
    "end": ("([", "])"),
    "task": ("[", "]"),
    "timer": ("[[", "]]"),
    "gateway": ("{", "}"),
    "event": ("{{", "}}"),
}


def render_mermaid(model: Model, path: str) -> str:
    lines: list[str] = []
    lines.append("---")
    lines.append("title: " + model.meta.get("title", "报价审批流程泳道图"))
    lines.append("---")
    lines.append("flowchart LR")
    lines.append("")
    for lane in model.lanes:
        lines.append('  subgraph lane_' + lane.id + '["' + lane.name + '"]')
        lines.append("    direction TB")
        for node in model.nodes:
            if node.lane != lane.id:
                continue
            left, right = SHAPE[node.kind]
            label = str(node.seq) + ". " + node.title if node.seq else node.title
            lines.append("    " + node.id + left + '"' + label + '"' + right)
        lines.append("  end")
        lines.append("")
    for edge in model.edges:
        if edge.label:
            lines.append('  ' + edge.src + ' -->|"' + edge.label + '"| ' + edge.dst)
        else:
            lines.append("  " + edge.src + " --> " + edge.dst)
    lines.append("")
    lines.append("  classDef gateway fill:#FFEBC7,stroke:#C77C00,stroke-width:2px;")
    lines.append("  classDef timer fill:#EEE3F8,stroke:#6C3FA0,stroke-dasharray: 4 2;")
    gw = ",".join(n.id for n in model.gateways())
    tm = ",".join(n.id for n in model.nodes if n.kind == "timer")
    if gw:
        lines.append("  class " + gw + " gateway;")
    if tm:
        lines.append("  class " + tm + " timer;")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path
