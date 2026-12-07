"""渲染产物测试：drawio / mermaid / Excel / Markdown 表 / PNG / PDF 的实际结构断言。

这些断言直接读磁盘上的交付产物，因此能拦住「模型改了但图没重建」的漂移。
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml
from openpyxl import load_workbook
from PIL import Image

from src.layout import COL_W, UNIT_IN
from src.model import load_model

DOCS = Path(__file__).resolve().parents[1] / "docs"
SCALE = 60


@pytest.fixture(scope="module")
def model():
    return load_model(str(Path(__file__).resolve().parents[1] / "model" / "quote_approval.yaml"))


@pytest.fixture(scope="module")
def drawio_root():
    return ET.parse(DOCS / "quote_approval_swimlane.drawio").getroot()


def test_drawio_is_valid_mxfile(drawio_root, model):
    assert drawio_root.tag == "mxfile"
    diagram = drawio_root.find("diagram")
    assert diagram is not None and diagram.get("id")
    graph = diagram.find("mxGraphModel")
    assert graph is not None
    width = float(graph.get("pageWidth"))
    height = float(graph.get("pageHeight"))
    assert width > 2000 and height > 600
    cells = list(graph.iter("mxCell"))
    assert len(cells) >= 50


def test_drawio_lanes_nodes_gateways_and_edges(drawio_root, model):
    cells = list(drawio_root.iter("mxCell"))
    lanes = [c for c in cells if "swimlane" in (c.get("style") or "")]
    rhombus = [c for c in cells if "rhombus" in (c.get("style") or "")]
    vertices = [c for c in cells if c.get("vertex") == "1" and "swimlane" not in (c.get("style") or "")]
    edges = [c for c in cells if c.get("edge") == "1"]
    assert len(lanes) == len(model.lanes) == 6
    assert len(rhombus) == 2
    assert len(vertices) == len(model.nodes)
    assert len(edges) == len(model.edges)
    lane_names = [c.get("value") for c in lanes]
    for lane in model.lanes:
        assert lane.name in lane_names


def test_drawio_nodes_carry_kind_and_seq(drawio_root):
    cells = list(drawio_root.iter("mxCell"))
    kinds = {}
    for cell in cells:
        kind = cell.get("data-kind")
        if kind:
            kinds[kind] = kinds.get(kind, 0) + 1
    assert kinds.get("task", 0) >= 14
    assert kinds.get("gateway") == 2
    assert kinds.get("start") == 1
    assert kinds.get("end") == 4


def test_drawio_edges_have_waypoints(drawio_root):
    cells = [c for c in drawio_root.iter("mxCell") if c.get("edge") == "1"]
    with_points = 0
    for cell in cells:
        geo = cell.find("mxGeometry")
        assert geo is not None
        arrays = geo.findall("Array")
        points = [a for a in arrays if a.get("as") == "points"]
        if points and len(points[0].findall("mxPoint")) >= 1:
            with_points += 1
    assert with_points >= len(cells) - 3


def test_mermaid_source(model):
    text = (DOCS / "quote_approval_swimlane.mmd").read_text(encoding="utf-8")
    assert text.startswith("---") and "title:" in text.split("---")[1]
    assert "flowchart LR" in text
    assert text.count("subgraph lane_") == 6
    for lane in model.lanes:
        assert "lane_" + lane.id in text
    for node in model.nodes:
        assert re.search(r"^\s*" + node.id + r"[\[(\{]", text, re.M), node.id
    assert "classDef gateway" in text
    assert "-->" in text


def test_excel_has_five_sheets_with_expected_rows(model):
    wb = load_workbook(DOCS / "quote_approval_tables.xlsx")
    assert wb.sheetnames == ["步骤说明", "报价单状态枚举", "状态流转", "审批路由", "超时与版本规则"]
    expected_rows = {
        "步骤说明": len(model.nodes),
        "报价单状态枚举": len(model.states),
        "状态流转": len(model.transitions),
        "审批路由": len(model.tiers),
        "超时与版本规则": len(model.sla) + len(model.version_rules),
    }
    for name, rows in expected_rows.items():
        assert wb[name].max_row == rows + 1, name
        assert wb[name].max_column >= 4, name


def test_excel_step_sheet_has_roles_and_states():
    wb = load_workbook(DOCS / "quote_approval_tables.xlsx")
    ws = wb["步骤说明"]
    head = [c.value for c in ws[1]]
    for column in ("责任岗位（泳道）", "处理动作", "进入状态", "离开状态", "关联规则"):
        assert column in head
    roles = {ws.cell(row=r, column=4).value for r in range(2, ws.max_row + 1)}
    joined = " ".join(str(x) for x in roles)
    for lane in ("潜在客户", "招商", "财务", "管理层", "平台"):
        assert lane in joined


def test_markdown_tables_cover_acceptance_requirements(model):
    routing = (DOCS / "routing_table.md").read_text(encoding="utf-8")
    assert "{{TH-A}}" in routing and "{{TH-B}}" in routing
    for tier in ("A", "B", "C"):
        assert re.search(r"\| " + tier + r" \|", routing)
    assert "不得跳级" in routing
    assert not re.search(r"\d+\s*(?:元|折|%|％|万)", routing)

    stepping = (DOCS / "step_table.md").read_text(encoding="utf-8")
    assert stepping.count("\n| ") >= len(model.nodes)
    assert "是否需审批" in stepping and "审批结果" in stepping

    states = (DOCS / "state_table.md").read_text(encoding="utf-8")
    for name in ("草稿", "待审批", "审批中", "已退回", "已驳回", "已通过", "已发送", "已接受", "已过期", "已作废"):
        assert name in states

    transitions = (DOCS / "transition_table.md").read_text(encoding="utf-8")
    assert transitions.count("\n| ") >= len(model.transitions)
    assert not re.search(r"\d+\s*(?:元|折|%|％|万)", transitions)


def test_png_and_pdf_are_real_drawings(model):
    png = DOCS / "quote_approval_swimlane.png"
    pdf = DOCS / "quote_approval_swimlane.pdf"
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(png) as im:
        assert im.width > 2000 and im.height > 800
        assert im.mode in ("RGB", "RGBA", "P")
        colors = im.convert("RGB").getcolors(maxcolors=200000)
        assert colors is not None and len(colors) > 20
    assert pdf.read_bytes()[:5] == b"%PDF-"
    assert b"%%EOF" in pdf.read_bytes()[-2048:]
    assert len(png.read_bytes()) > 100_000
    assert len(pdf.read_bytes()) > 50_000


def test_model_geometry_matches_layout_scale():
    raw = yaml.safe_load((Path(__file__).resolve().parents[1] / "model" / "quote_approval.yaml").read_text(encoding="utf-8"))
    cols = max(float(n["col"]) for n in raw["nodes"])
    assert cols >= 11  # 列数随模型增长，只校验几何常量未被改动
    assert COL_W == 3.0
    assert UNIT_IN == 0.52


def test_drawio_geometry_is_inside_page(drawio_root):
    graph = drawio_root.find("diagram").find("mxGraphModel")
    width = float(graph.get("pageWidth"))
    height = float(graph.get("pageHeight"))
    for cell in graph.iter("mxCell"):
        if cell.get("vertex") != "1":
            continue
        geo = cell.find("mxGeometry")
        if geo is None:
            continue
        x = float(geo.get("x", 0))
        y = float(geo.get("y", 0))
        w = float(geo.get("width", 0))
        h = float(geo.get("height", 0))
        assert -1 <= x <= width + 1, (cell.get("value"), x)
        assert -1 <= y <= height + 1, (cell.get("value"), y)
        assert x + w <= width + 1
        assert y + h <= height + 1


def test_scale_constant_used_by_renderer():
    source = (Path(__file__).resolve().parents[1] / "src" / "render_drawio.py").read_text(encoding="utf-8")
    assert "SCALE = " + str(SCALE) in source
