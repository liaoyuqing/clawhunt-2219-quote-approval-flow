"""几何布局：把结构化模型转成网格坐标与折线路径。

坐标约定：x 向右，y 向上（与 matplotlib 一致）；drawio 输出时翻转为 y 向下。
模型里的 dy 表示「屏幕向下为正」的纵向偏移，所以绘图时 y = lane_center - dy。
"""
from __future__ import annotations

from dataclasses import dataclass

from .model import LANE_ORDER, Model, Node

LANE_HEIGHT = {"LK": 2.2, "ZS": 2.3, "ZG": 1.9, "CW": 1.9, "GL": 1.9, "PT": 4.0}
LANE_STRIP_W = 1.55
COL_W = 3.0
HEADER_H = 1.25
BOTTOM_MARGIN = 1.0
RIGHT_MARGIN = 0.9
NODE_W = 2.0
NODE_H = 1.0
GATEWAY_W = 2.3
GATEWAY_H = 1.75
GATEWAY_SPAN_W = 2.7  # 跨多条泳道的网关（审批结果）加宽，避免菱形过窄
UNIT_IN = 0.52  # 1 网格单位 = 0.52 英寸


@dataclass(frozen=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return self.y1 - self.y0

    def left(self, off: float = 0.0) -> tuple[float, float]:
        return (self.x0, self.cy + off)

    def right(self, off: float = 0.0) -> tuple[float, float]:
        return (self.x1, self.cy + off)

    def top(self, off: float = 0.0) -> tuple[float, float]:
        return (self.cx + off, self.y1)

    def bottom(self, off: float = 0.0) -> tuple[float, float]:
        return (self.cx + off, self.y0)


class Layout:
    def __init__(self, model: Model):
        self.model = model
        self.lane_band: dict[str, tuple[float, float]] = {}
        total_lanes = sum(LANE_HEIGHT[lid] for lid in LANE_ORDER)
        self.height = HEADER_H + total_lanes + BOTTOM_MARGIN
        self.width = LANE_STRIP_W + maxn_col(model) * COL_W + RIGHT_MARGIN
        y = HEADER_H + total_lanes
        for lid in LANE_ORDER:
            h = LANE_HEIGHT[lid]
            self.lane_band[lid] = (y - h, y)
            y -= h
        self.lane_top = HEADER_H + total_lanes
        self.rects: dict[str, Rect] = {}
        for node in model.nodes:
            self.rects[node.id] = self._rect_for(node)
        self.paths: dict[str, list[tuple[float, float]]] = {}
        for edge in model.edges:
            self.paths[edge.id] = route_edge(self, edge.id, edge.src, edge.dst)

    # --- 基础坐标 -------------------------------------------------------
    def _rect_for(self, node: Node) -> Rect:
        lo, hi = self.lane_band[node.lane]
        cy = (lo + hi) / 2 - node.dy
        if node.kind == "gateway" and node.span_lanes > 1:
            idx = LANE_ORDER.index(node.lane)
            window = LANE_ORDER[idx : idx + node.span_lanes]
            lo = self.lane_band[window[-1]][0]
            hi = self.lane_band[window[0]][1]
            cy, w, h = (lo + hi) / 2 - node.dy, GATEWAY_SPAN_W, hi - lo
        elif node.kind == "gateway":
            w, h = GATEWAY_W, GATEWAY_H
        elif node.kind in ("start", "end"):
            w, h = NODE_W, 0.9
        else:
            w, h = NODE_W, NODE_H
        cx = LANE_STRIP_W + node.col * COL_W + COL_W / 2
        return Rect(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

    def lane_center(self, lane_id: str) -> float:
        lo, hi = self.lane_band[lane_id]
        return (lo + hi) / 2

    def col_center(self, col: float) -> float:
        return LANE_STRIP_W + col * COL_W + COL_W / 2

    def rect(self, node_id: str) -> Rect:
        return self.rects[node_id]

    def path(self, edge_id: str) -> list[tuple[float, float]]:
        return self.paths[edge_id]


def maxn_col(model: Model) -> float:
    return max(n.col for n in model.nodes) + 1


def _nearest_on_rhombus(rect: Rect, y: float) -> float:
    """返回菱形在给定 y 处的左边界 x（用于把水平线接到菱形边）。"""
    cx, cy = rect.cx, rect.cy
    hw, hh = rect.w / 2, rect.h / 2
    dy = abs(y - cy)
    if dy >= hh:
        return cx
    return cx - hw * (1 - dy / hh)


def route_edge(layout: Layout, edge_id: str, src: str, dst: str) -> list[tuple[float, float]]:
    """显式路径表：每条边手写折线，保证正交且不穿框。"""
    r = layout.rect
    s, d = r(src), r(dst)
    cy_s, cy_d = s.cy, d.cy
    x_s, x_d = s.cx, d.cx

    def gw_left(y: float) -> float:
        return _nearest_on_rhombus(d, y) if d.h > 1.2 else d.x0

    paths: dict[str, list[tuple[float, float]]] = {}

    # --- 主链路 ---------------------------------------------------------
    paths["E01"] = [s.right(), d.left()]
    paths["E02"] = [s.bottom(-0.35), (x_s - 0.35, d.cy + 0.3), d.left(0.3)]
    paths["E03"] = [s.bottom(0.35), (x_s + 0.35, d.cy - 0.3), d.left(-0.3)]
    paths["E29"] = [s.right(), d.left()]
    paths["E04"] = [s.right(), d.left()]
    paths["E05"] = [s.right(), d.left()]
    paths["E06"] = [
        s.right(),
        (d.x0 - 0.55, cy_s),
        (d.x0 - 0.55, cy_d),
        d.left(),
    ]
    paths["E07"] = [
        s.right(),
        (s.x1 + 0.35, cy_s),
        (s.x1 + 0.35, cy_d),
        d.left(),
    ]
    paths["E08"] = [
        (s.x1, cy_s),
        (s.x1 + 0.5, cy_s),
        (s.x1 + 0.5, cy_d),
        d.left(),
    ]
    # --- 三级审批 → 审批结果菱形（菱形跨 ZG/CW/GL 三条泳道）------------
    g = r("N09")
    paths["E09"] = [(s.x1, cy_s), (_nearest_on_rhombus(g, cy_s), cy_s)]
    paths["E10"] = [(s.x1, cy_s), (g.x0, g.cy)]
    paths["E11"] = [(s.x1, cy_s), (_nearest_on_rhombus(g, cy_s), cy_s)]

    # --- 审批结果五出口 --------------------------------------------------
    # 同意·矩阵完成：右顶点 → 平台泳道 → 生成 PDF
    paths["E12"] = [
        g.right(),
        (g.x1 + 0.45, g.cy),
        (g.x1 + 0.45, r(dst).cy),
        r(dst).left(),
    ]
    # 同意·下一级=财务：菱形左下缘 → 水平回 N10 右缘上部
    y_fin = r("N10").cy + 0.32
    paths["E13"] = [(_nearest_on_rhombus(g, y_fin), y_fin), (r("N10").x1, y_fin)]
    # 同意·下一级=管理层：菱形左上缘 → 水平回 N11 右缘上部
    y_mgr = r("N11").cy + 0.32
    paths["E14"] = [(_nearest_on_rhombus(g, y_mgr), y_mgr), (r("N11").x1, y_mgr)]
    # 退回修改：上顶点 → 招商修改
    paths["E15"] = [g.top(), (g.cx, r(dst).cy), r(dst).left()]
    # 驳回：下顶点 → 平台泳道上排 → 已驳回
    paths["E16"] = [g.bottom(), (g.cx, r(dst).cy), r(dst).left()]
    # --- 版本与重提 ------------------------------------------------------
    paths["E17"] = [
        s.right(),
        (s.x1 + 0.45, cy_s),
        (s.x1 + 0.45, cy_d),
        d.left(),
    ]
    paths["E18"] = [
        s.bottom(),
        (s.cx, layout.lane_band["PT"][0] - 0.55),
        (r(dst).x0 - 0.45, layout.lane_band["PT"][0] - 0.55),
        (r(dst).x0 - 0.45, r(dst).cy - 0.3),
        r(dst).left(-0.3),
    ]
    # 免审直通：草稿 → 生成 PDF（绕平台泳道下排）
    paths["E19"] = [
        s.bottom(),
        (s.cx, s.y0 - 1.0),
        (r(dst).cx + 0.35, s.y0 - 1.0),
        (r(dst).cx + 0.35, r(dst).y0),
    ]
    paths["E20"] = [s.right(), d.left()]
    paths["E21"] = [s.top(0.0), (s.cx, d.cy), d.bottom()]
    paths["E22"] = [s.right(), d.left()]
    paths["E23"] = [s.right(), d.left()]
    paths["E24"] = [
        s.right(),
        (s.x1 + 0.5, cy_s),
        (s.x1 + 0.5, r(dst).cy + 0.3),
        r(dst).left(0.3),
    ]
    paths["E25"] = [
        s.right(),
        (s.x1 + 0.22, cy_s),
        (s.x1 + 0.22, r(dst).cy + 0.28),
        r(dst).left(0.28),
    ]
    paths["E26"] = [
        s.left(),
        (s.x0 - 0.45, cy_s),
        (s.x0 - 0.45, cy_d - 0.28),
        d.right(-0.28),
    ]
    # 超时监控：沿第 6 列左侧上行，接入主管审批下沿（虚线）
    paths["E27"] = [
        s.left(),
        (s.x0 - 0.15, cy_s),
        (s.x0 - 0.15, d.y0 - 0.28),
        (d.cx - 0.7, d.y0 - 0.28),
        (d.cx - 0.7, d.y0),
    ]
    # 客户拒绝 → 已作废 → 回线索流程：作废节点右缘出线，沿第 12 列左侧上行接到线索池节点
    paths["E30"] = [s.right(), (s.x1 + 0.55, cy_s), (s.x1 + 0.55, cy_d), d.left()]
    # 路由完成即启动超时计时：平台泳道内下行绕行接入监控节点下沿
    paths["E28"] = [
        s.bottom(-0.4),
        (s.cx - 0.4, s.y0 - 0.55),
        (d.cx, s.y0 - 0.55),
        d.bottom(),
    ]
    return paths[edge_id]


def text_units(text: str) -> float:
    units = 0.0
    for ch in text:
        units += 1.0 if ord(ch) > 0x2E80 else 0.55
    return units


def wrap_label(text: str, max_units: float) -> list[str]:
    """按显示宽度折行：CJK 记 1 个单位，ASCII 记 0.55 个单位。"""
    lines: list[str] = []
    for paragraph in str(text).split("\n"):
        current = ""
        width = 0.0
        for ch in paragraph:
            w = text_units(ch)
            if width + w > max_units and current:
                lines.append(current)
                current, width = ch, w
            else:
                current += ch
                width += w
        lines.append(current)
    return [ln for ln in lines if ln != ""] or [""]
