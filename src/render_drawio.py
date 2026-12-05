"""导出 draw.io（mxGraph）源文件：与 PNG/PDF 共用同一套坐标与路径。"""
from __future__ import annotations

import os
from xml.sax.saxutils import escape, quoteattr

from .layout import Layout
from .model import LANE_ORDER, Model

SCALE = 60  # 1 网格单位 = 60 px

NODE_STYLE = {
    "start": "ellipse;whiteSpace=wrap;html=1;fillColor=#CDEBD3;strokeColor=#2E7D32;fontSize=11;",
    "end": "rounded=1;arcSize=50;whiteSpace=wrap;html=1;fillColor=#F9D8DC;strokeColor=#B02A37;fontSize=11;strokeWidth=2;",
    "task": "rounded=1;whiteSpace=wrap;html=1;fillColor=#DCE9F7;strokeColor=#2F5597;fontSize=11;arcSize=12;",
    "timer": "rounded=1;whiteSpace=wrap;html=1;dashed=1;fillColor=#EEE3F8;strokeColor=#6C3FA0;fontSize=11;",
    "gateway": "rhombus;whiteSpace=wrap;html=1;fillColor=#FFEBC7;strokeColor=#C77C00;fontSize=11;",
    "event": "shape=hexagon;perimeter=hexagonPerimeter2;whiteSpace=wrap;html=1;fixedSize=1;fillColor=#D7EEF4;strokeColor=#146C7E;fontSize=11;",
}

END_FILL = {
    "accepted": ("#CDEBD3", "#2E7D32"),
    "rejected": ("#F9D8DC", "#B02A37"),
    "expired": ("#FCE8CE", "#B26B00"),
    "voided": ("#E7E7E7", "#5A5A5A"),
}


def _node_style(node) -> str:
    if node.kind == "end":
        fc, ec = END_FILL.get(node.state_out, END_FILL["voided"])
        return (
            "rounded=1;arcSize=50;whiteSpace=wrap;html=1;fillColor=" + fc +
            ";strokeColor=" + ec + ";fontSize=11;strokeWidth=2;"
        )
    return NODE_STYLE[node.kind]


def render_drawio(model: Model, layout: Layout, path: str) -> str:
    W = layout.width * SCALE
    H = layout.height * SCALE
    out: list[str] = []
    out.append('<mxfile host="app.diagrams.net" agent="quote-approval-builder" version="24.7.17">')
    out.append('  <diagram id="quote-approval-swimlane" name="报价审批流程泳道图">')
    out.append(
        "    <mxGraphModel dx=\"1600\" dy=\"900\" grid=\"1\" gridSize=\"10\" guides=\"1\" tooltips=\"1\" "
        "connect=\"1\" arrows=\"1\" fold=\"1\" page=\"1\" pageScale=\"1\" pageWidth=\"" + str(int(W)) +
        "\" pageHeight=\"" + str(int(H)) + "\" math=\"0\" shadow=\"0\">"
    )
    out.append("      <root>")
    out.append('        <mxCell id="0" />')
    out.append('        <mxCell id="1" parent="0" />')

    # 泳道
    for lane in model.lanes:
        lo, hi = layout.lane_band[lane.id]
        style = (
            "swimlane;horizontal=0;html=1;startSize=92;fillColor=#2F5597;fontColor=#FFFFFF;"
            "swimlaneFillColor=#F7FAFD;strokeColor=#B7C7D9;fontSize=12;fontStyle=1;"
        )
        out.append(
            '        <mxCell id="lane-' + lane.id + '" value=' + quoteattr(lane.name) + ' style=' + quoteattr(style) +
            ' vertex="1" parent="1">'
        )
        out.append(
            '          <mxGeometry x="0" y="' + str(round((layout.height - hi) * SCALE, 1)) + '" width="' +
            str(round(W, 1)) + '" height="' + str(round((hi - lo) * SCALE, 1)) + '" as="geometry" />'
        )
        out.append("        </mxCell>")

    # 节点
    for node in model.nodes:
        rect = layout.rect(node.id)
        lo, hi = layout.lane_band[node.lane]
        style = _node_style(node)
        out.append(
            '        <mxCell id="' + node.id + '" value=' + quoteattr(node.title) + ' style=' + quoteattr(style) +
            ' vertex="1" parent="lane-' + node.lane + '" data-kind="' + node.kind + '" data-seq="' + str(node.seq) + '">'
        )
        out.append(
            '          <mxGeometry x="' + str(round(rect.x0 * SCALE, 1)) + '" y="' + str(round((hi - rect.y1) * SCALE, 1)) +
            '" width="' + str(round(rect.w * SCALE, 1)) + '" height="' + str(round(rect.h * SCALE, 1)) + '" as="geometry" />'
        )
        out.append("        </mxCell>")

    # 连线
    for edge in model.edges:
        pts = layout.path(edge.id)
        style = "edgeStyle=none;rounded=0;html=1;endArrow=block;endFill=1;strokeColor=" + (
            "#6C3FA0" if edge.style == "timer" else "#3C5068"
        ) + ";strokeWidth=1.2;fontSize=10;"
        if edge.style == "timer":
            style += "dashed=1;"
        out.append(
            '        <mxCell id="' + edge.id + '" value=' + quoteattr(edge.label) + ' style=' + quoteattr(style) +
            ' edge="1" parent="1" source="' + edge.src + '" target="' + edge.dst + '"'
            + (' data-style="' + edge.style + '"' if edge.style else "") + ">"
        )
        out.append('          <mxGeometry relative="1" as="geometry">')
        out.append('            <Array as="points">')
        for x, y in pts:
            out.append(
                '              <mxPoint x="' + str(round(x * SCALE, 1)) + '" y="' + str(round((layout.height - y) * SCALE, 1)) + '" />'
            )
        out.append("            </Array>")
        out.append("          </mxGeometry>")
        out.append("        </mxCell>")

    out.append("      </root>")
    out.append("    </mxGraphModel>")
    out.append("  </diagram>")
    out.append("</mxfile>")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    return path
