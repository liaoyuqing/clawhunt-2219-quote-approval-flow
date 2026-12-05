"""渲染泳道图：matplotlib 直出 PNG + 矢量 PDF（同一坐标源，保证两版一致）。

文字排版按真实字形宽度测量（TextPath），避免中文标题溢出节点框。
"""
from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Ellipse, FancyBboxPatch, Polygon, Rectangle
from matplotlib.textpath import TextPath

from .layout import UNIT_IN, Layout, text_units
from .model import LANE_ORDER, Model

PPU = UNIT_IN * 72.0  # 每网格单位的磅数

LANE_FILL = ["#F4F8FC", "#FFFFFF"]
LANE_STRIP = "#2F5597"

STYLE = {
    "start": {"fc": "#CDEBD3", "ec": "#2E7D32", "ls": "-", "lw": 1.2},
    "end_accepted": {"fc": "#CDEBD3", "ec": "#2E7D32", "ls": "-", "lw": 1.6},
    "end_rejected": {"fc": "#F9D8DC", "ec": "#B02A37", "ls": "-", "lw": 1.6},
    "end_expired": {"fc": "#FCE8CE", "ec": "#B26B00", "ls": "-", "lw": 1.6},
    "end_voided": {"fc": "#E7E7E7", "ec": "#5A5A5A", "ls": "-", "lw": 1.6},
    "task": {"fc": "#DCE9F7", "ec": "#2F5597", "ls": "-", "lw": 1.1},
    "timer": {"fc": "#EEE3F8", "ec": "#6C3FA0", "ls": (0, (4, 2.2)), "lw": 1.3},
    "gateway": {"fc": "#FFEBC7", "ec": "#C77C00", "ls": "-", "lw": 1.3},
    "event": {"fc": "#D7EEF4", "ec": "#146C7E", "ls": "-", "lw": 1.1},
}

END_KIND = {
    "accepted": "end_accepted",
    "rejected": "end_rejected",
    "expired": "end_expired",
    "voided": "end_voided",
}


def pick_font() -> str:
    names = {f.name for f in font_manager.fontManager.ttflist}
    for cand in ("Microsoft YaHei", "SimHei", "DengXian", "SimSun", "Noto Sans CJK SC"):
        if cand in names:
            return cand
    return "DejaVu Sans"


CJK_FONT = pick_font()
FP = FontProperties(family=CJK_FONT)
plt.rcParams["font.family"] = [CJK_FONT]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["pdf.fonttype"] = 3

FS_CANDIDATES = (8.6, 8.2, 7.8, 7.4, 7.0, 6.6, 6.2, 5.8, 5.4)


def text_w(s: str, fs: float) -> float:
    """返回文本在给定字号下的宽度（磅）。"""
    if not s:
        return 0.0
    return TextPath((0, 0), s, size=fs, prop=FP).get_extents().width


def wrap_pt(text: str, fs: float, max_w: float) -> list[str]:
    lines: list[str] = []
    for para in str(text).split("\n"):
        cur = ""
        for ch in para:
            if cur and text_w(cur + ch, fs) > max_w:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        lines.append(cur)
    lines = [ln for ln in lines if ln] or [""]
    # 末行只剩 1 个字时，从上一行借一个字，避免孤字
    while len(lines) > 1 and len(lines[-1]) == 1 and len(lines[-2]) > 2:
        lines[-1] = lines[-2][-1] + lines[-1]
        lines[-2] = lines[-2][:-1]
    return lines


def style_of(node) -> dict:
    if node.kind == "end":
        return STYLE[END_KIND.get(node.state_out, "end_voided")]
    return STYLE[node.kind]


def fit_text(node, rect) -> tuple[list[str], float]:
    """按框内可用宽度/高度选最大可用字号并折行。"""
    kind = node.kind
    if kind == "gateway":
        max_w, max_h = rect.w * 0.56 * PPU, rect.h * 0.52 * PPU
    elif kind in ("start", "end"):
        max_w, max_h = (rect.w - 0.34) * PPU, (rect.h - 0.20) * PPU
    else:
        max_w, max_h = (rect.w - 0.26) * PPU, (rect.h - 0.18) * PPU
    for fs in FS_CANDIDATES:
        lines = wrap_pt(node.title, fs, max_w)
        if max(text_w(ln, fs) for ln in lines) > max_w:
            continue
        if len(lines) * fs * 1.32 <= max_h:
            return lines, fs
    fs = FS_CANDIDATES[-1]
    return wrap_pt(node.title, fs, max_w), fs


def draw_lanes(ax, model: Model, layout: Layout) -> None:
    for idx, lane_id in enumerate(LANE_ORDER):
        lo, hi = layout.lane_band[lane_id]
        lane = model.lane(lane_id)
        ax.add_patch(
            Rectangle(
                (LANE_STRIP_W_ := 1.55, lo),
                layout.width - LANE_STRIP_W_,
                hi - lo,
                facecolor=LANE_FILL[idx % 2],
                edgecolor="#B7C7D9",
                linewidth=0.8,
                zorder=0,
            )
        )
        ax.add_patch(
            Rectangle((0, lo), LANE_STRIP_W_, hi - lo, facecolor=LANE_STRIP, edgecolor="#22406F", linewidth=0.8, zorder=1)
        )
        ax.text(
            LANE_STRIP_W_ / 2,
            (lo + hi) / 2 + 0.12,
            lane.name,
            rotation=90,
            ha="center",
            va="center",
            fontsize=10.0,
            color="white",
            fontweight="bold",
            zorder=2,
        )
        ax.text(
            LANE_STRIP_W_ / 2,
            lo + 0.26,
            lane.id,
            rotation=90,
            ha="center",
            va="center",
            fontsize=6.2,
            color="#A9BFDB",
            zorder=2,
        )


def draw_node(ax, node, rect, style) -> None:
    kind = node.kind
    if kind == "gateway":
        patch = Polygon(
            [(rect.cx, rect.y1), (rect.x1, rect.cy), (rect.cx, rect.y0), (rect.x0, rect.cy)],
            closed=True,
            facecolor=style["fc"],
            edgecolor=style["ec"],
            linewidth=style["lw"],
            zorder=3,
        )
    elif kind == "start":
        patch = Ellipse(
            (rect.cx, rect.cy), rect.w, rect.h, facecolor=style["fc"], edgecolor=style["ec"], linewidth=style["lw"], zorder=3
        )
    elif kind == "end":
        patch = FancyBboxPatch(
            (rect.x0, rect.y0),
            rect.w,
            rect.h,
            boxstyle="round,pad=0,rounding_size=0.42",
            facecolor=style["fc"],
            edgecolor=style["ec"],
            linewidth=style["lw"],
            zorder=3,
        )
    elif kind == "event":
        cut = 0.24
        patch = Polygon(
            [
                (rect.x0 + cut, rect.y0),
                (rect.x1 - cut, rect.y0),
                (rect.x1, rect.cy),
                (rect.x1 - cut, rect.y1),
                (rect.x0 + cut, rect.y1),
                (rect.x0, rect.cy),
            ],
            closed=True,
            facecolor=style["fc"],
            edgecolor=style["ec"],
            linewidth=style["lw"],
            zorder=3,
        )
    else:
        patch = FancyBboxPatch(
            (rect.x0, rect.y0),
            rect.w,
            rect.h,
            boxstyle="round,pad=0,rounding_size=0.12",
            facecolor=style["fc"],
            edgecolor=style["ec"],
            linewidth=style["lw"],
            linestyle=style["ls"],
            zorder=3,
        )
    ax.add_patch(patch)

    lines, fs = fit_text(node, rect)
    step = fs * 1.32 / PPU
    start_y = rect.cy + step * (len(lines) - 1) / 2
    for i, line in enumerate(lines):
        ax.text(rect.cx, start_y - i * step, line, ha="center", va="center", fontsize=fs, color="#14202E", zorder=4)
    if node.seq:
        ax.add_patch(
            Ellipse(
                (rect.x0 + 0.15, rect.y1 - 0.15),
                0.25,
                0.25,
                facecolor="#243B55",
                edgecolor="white",
                linewidth=0.6,
                zorder=5,
            )
        )
        ax.text(rect.x0 + 0.15, rect.y1 - 0.15, str(node.seq), ha="center", va="center", fontsize=5.2, color="white", zorder=6)


def edge_style(style: str) -> tuple[str, tuple]:
    if style == "timer":
        return "#6C3FA0", (0, (4, 2.2))
    if style == "escalate":
        return "#B26B00", (0, (4, 2.2))
    return "#3C5068", "-"


LABEL_FS = 6.2
# 这些边的标签是分支判据，必须出现（找不到空位时允许压线）
MUST_LABELS = {"E05", "E06", "E12", "E13", "E14", "E15", "E16", "E19", "E23", "E24", "E25"}
# 三条汇入同一网关且文案相同的边，只保留一条标签
MUTE_LABELS = {"E10", "E11"}


def label_text(label: str) -> str:
    s = label.replace(" / ", "\n")
    if "\n" in s:
        return s
    if text_units(s) <= 6.0:
        return s
    for sep in ("·", "→"):
        if sep in s:
            return s.replace(sep, "\n")
    return s


def _bbox(mx: float, my: float, lines: list[str], fs: float) -> tuple[float, float, float, float]:
    w = max(text_w(ln, fs) for ln in lines) / PPU + 0.14
    h = len(lines) * fs * 1.22 / PPU + 0.10
    return (mx - w / 2, my - h / 2, mx + w / 2, my + h / 2)


def _hit(a, boxes) -> bool:
    for b in boxes:
        if a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]:
            return True
    return False


def _candidates(pts, lines: list[str], fs: float):
    segs = []
    for i in range(len(pts) - 1):
        p0, p1 = pts[i], pts[i + 1]
        length = abs(p1[0] - p0[0]) + abs(p1[1] - p0[1])
        if length < 0.45:
            continue
        segs.append((length, i))
    segs.sort(reverse=True)
    out = []
    for _length, i in segs:
        p0, p1 = pts[i], pts[i + 1]
        vertical = abs(p1[0] - p0[0]) < 1e-6
        for frac in (0.5, 0.36, 0.64, 0.22, 0.78):
            bx = p0[0] + (p1[0] - p0[0]) * frac
            by = p0[1] + (p1[1] - p0[1]) * frac
            for off in (0.20, -0.20, 0.36, -0.36):
                mx = bx + (off if vertical else 0.0)
                my = by + (0.0 if vertical else off)
                out.append((mx, my))
    return out


def draw_edges(ax, model: Model, layout: Layout) -> list:
    """画连线与箭头，返回待放置的标签任务。"""
    jobs = []
    for edge in model.edges:
        pts = layout.path(edge.id)
        if not pts:
            continue
        color, dash = edge_style(edge.style)
        if len(pts) > 2:
            ax.plot(
                [p[0] for p in pts[:-1]],
                [p[1] for p in pts[:-1]],
                color=color,
                linewidth=1.0,
                linestyle=dash,
                solid_capstyle="round",
                zorder=2,
            )
        ax.annotate(
            "",
            xy=pts[-1],
            xytext=pts[-2],
            arrowprops=dict(
                arrowstyle="-|>",
                color=color,
                linewidth=1.0,
                linestyle=dash,
                shrinkA=0,
                shrinkB=0,
                mutation_scale=9,
            ),
            zorder=2,
        )
        if edge.label and edge.id not in MUTE_LABELS:
            jobs.append((edge, pts, label_text(edge.label), color))
    return jobs


def draw_edge_labels(ax, layout: Layout, jobs: list) -> None:
    node_boxes = [(r.x0 - 0.05, r.y0 - 0.05, r.x1 + 0.05, r.y1 + 0.05) for r in layout.rects.values()]
    placed: list[tuple[float, float, float, float]] = []
    for edge, pts, text, color in jobs:
        lines = text.split("\n")
        chosen = None
        for mx, my in _candidates(pts, lines, LABEL_FS):
            box = _bbox(mx, my, lines, LABEL_FS)
            if _hit(box, node_boxes) or _hit(box, placed):
                continue
            chosen = (mx, my, box)
            break
        if chosen is None:
            if edge.id not in MUST_LABELS:
                continue
            mx, my = _candidates(pts, lines, LABEL_FS)[0]
            chosen = (mx, my, _bbox(mx, my, lines, LABEL_FS))
        mx, my, box = chosen
        placed.append(box)
        if os.environ.get("FIG_DEBUG"):
            print("LABEL", edge.id, edge.label, "->", round(mx, 2), round(my, 2), [round(v, 2) for v in box])
        ax.text(
            mx,
            my,
            text,
            ha="center",
            va="center",
            fontsize=LABEL_FS,
            color=color,
            linespacing=1.12,
            bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="#DCE3EB", linewidth=0.4, alpha=0.96),
            zorder=5,
        )



def draw_header(ax, model: Model, layout: Layout) -> None:
    ax.add_patch(
        Rectangle(
            (0, layout.lane_top),
            layout.width,
            layout.height - layout.lane_top,
            facecolor="#1F3B5B",
            edgecolor="none",
            zorder=0,
        )
    )
    ax.text(
        0.28,
        layout.lane_top + 0.62,
        model.meta.get("title", "报价审批泳道图"),
        ha="left",
        va="center",
        fontsize=13.0,
        color="white",
        fontweight="bold",
        zorder=2,
    )
    ax.text(
        0.28,
        layout.lane_top + 0.30,
        model.meta.get("subtitle", ""),
        ha="left",
        va="center",
        fontsize=7.0,
        color="#C7D7EA",
        zorder=2,
    )

    items = [
        ("task", "处理步骤"),
        ("gateway", "排他网关"),
        ("timer", "超时监控"),
        ("start", "起点"),
        ("end_accepted", "终止状态"),
        ("event", "客户事件"),
    ]
    gap, box_w, fs = 0.16, 0.34, 6.6
    widths = [box_w + 0.10 + text_w(lbl, fs) / PPU for _, lbl in items]
    total = sum(widths) + gap * (len(items) - 1)
    x = layout.width - 0.35 - total
    y = layout.lane_top + 0.62
    for (kind, label), w in zip(items, widths):
        st = STYLE[kind]
        if kind in ("start", "end_accepted"):
            ax.add_patch(
                Ellipse((x + box_w / 2, y), box_w, 0.24, facecolor=st["fc"], edgecolor=st["ec"], linewidth=1.0, zorder=2)
            )
        elif kind == "gateway":
            ax.add_patch(
                Polygon(
                    [(x + box_w / 2, y + 0.16), (x + box_w, y), (x + box_w / 2, y - 0.16), (x, y)],
                    closed=True,
                    facecolor=st["fc"],
                    edgecolor=st["ec"],
                    linewidth=1.0,
                    zorder=2,
                )
            )
        elif kind == "event":
            cut = 0.07
            ax.add_patch(
                Polygon(
                    [
                        (x + cut, y - 0.11),
                        (x + box_w - cut, y - 0.11),
                        (x + box_w, y),
                        (x + box_w - cut, y + 0.11),
                        (x + cut, y + 0.11),
                        (x, y),
                    ],
                    closed=True,
                    facecolor=st["fc"],
                    edgecolor=st["ec"],
                    linewidth=1.0,
                    zorder=2,
                )
            )
        else:
            ax.add_patch(
                Rectangle(
                    (x, y - 0.11),
                    box_w,
                    0.22,
                    facecolor=st["fc"],
                    edgecolor=st["ec"],
                    linewidth=1.0,
                    linestyle=st["ls"],
                    zorder=2,
                )
            )
        ax.text(x + box_w + 0.10, y, label, ha="left", va="center", fontsize=fs, color="white", zorder=2)
        x += w + gap

    footnote = model.meta.get("footnote", "")
    if footnote:
        ax.text(
            0.28,
            layout.lane_band["PT"][0] - 0.55,
            footnote,
            ha="left",
            va="center",
            fontsize=6.4,
            color="#5B6B7D",
            zorder=2,
        )


def render(model: Model, png_path: str, pdf_path: str, dpi: int = 150) -> tuple[str, str]:
    layout = Layout(model)
    fig = plt.figure(figsize=(layout.width * UNIT_IN, layout.height * UNIT_IN))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, layout.width)
    ax.set_ylim(0, layout.height)
    ax.set_aspect("equal")
    ax.axis("off")
    draw_lanes(ax, model, layout)
    jobs = draw_edges(ax, model, layout)
    for node in model.nodes:
        draw_node(ax, node, layout.rect(node.id), style_of(node))
    draw_edge_labels(ax, layout, jobs)
    draw_header(ax, model, layout)
    os.makedirs(os.path.dirname(os.path.abspath(png_path)), exist_ok=True)
    fig.savefig(png_path, dpi=dpi, facecolor="white")
    fig.savefig(pdf_path, facecolor="white")
    plt.close(fig)
    return png_path, pdf_path