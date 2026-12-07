"""生成交付用的表格：Excel 五张表 + Markdown 文本表（供平台正文直接引用）。"""
from __future__ import annotations

import os

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .model import LANE_ORDER, Model

HEAD_FILL = PatternFill("solid", fgColor="2F5597")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=11)
BODY_FONT = Font(size=10)
THIN = Side(style="thin", color="B7C7D9")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")

KIND_CN = {
    "start": "起点事件",
    "end": "终止状态",
    "task": "处理步骤",
    "timer": "超时监控",
    "gateway": "排他网关",
    "event": "中间事件",
}


def step_rows(model: Model) -> tuple[list[str], list[list]]:
    head = ["序号", "节点ID", "类型", "责任岗位（泳道）", "步骤名称", "输入", "处理动作", "输出", "进入状态", "离开状态", "关联规则"]
    rows = []
    for node in sorted(model.nodes, key=lambda n: (n.seq, n.id)):
        rows.append(
            [
                node.seq or "",
                node.id,
                KIND_CN.get(node.kind, node.kind),
                model.lane(node.lane).name + "（" + model.lane(node.lane).actor + "）",
                node.title,
                node.input,
                node.action or node.note,
                node.output,
                node.state_in,
                node.state_out,
                "、".join(node.rules),
            ]
        )
    return head, rows


def state_rows(model: Model) -> tuple[list[str], list[list]]:
    head = ["状态码", "状态名称", "定义", "是否终态"]
    rows = [[s.code, s.name, s.desc, "是" if s.terminal else "否"] for s in model.states]
    return head, rows


def transition_rows(model: Model) -> tuple[list[str], list[list]]:
    head = ["流转ID", "起始状态", "触发条件", "目标状态", "操作岗位", "图节点", "守卫标识"]
    names = {s.code: s.name for s in model.states}
    rows = []
    for t in model.transitions:
        rows.append(
            [
                t.id,
                names.get(t.src, t.src) + "（" + t.src + "）",
                t.trigger,
                names.get(t.dst, t.dst) + "（" + t.dst + "）",
                t.role,
                t.diag,
                t.guard,
            ]
        )
    return head, rows


def routing_rows(model: Model) -> tuple[list[str], list[list]]:
    head = ["档位", "名称", "阈值判定表达式（只用符号标记）", "审批链（按顺序，不得跳级）", "审批岗位", "提醒时限(小时)", "升级时限(小时)"]
    rows = []
    for tier in model.tiers:
        posts = "、".join(model.lane(x).name for x in tier.chain)
        rows.append([tier.id, tier.name, tier.threshold_expr, " → ".join(tier.chain), posts, tier.reminder_hours, tier.escalate_hours])
    return head, rows


def sla_rows(model: Model) -> tuple[list[str], list[list]]:
    head = ["规则ID", "触发条件", "动作", "通知对象", "留痕要求", "备注"]
    rows = []
    for item in model.sla:
        rows.append(
            [
                item.get("id", ""),
                "审批人超过 " + str(item.get("hours", "")) + " 小时未处理当前审批任务",
                item.get("action", ""),
                item.get("target", ""),
                item.get("evidence", ""),
                "同一级只升级一次；升级不改变审批链顺序",
            ]
        )
    for vr in model.version_rules:
        rows.append(["版本-" + vr.get("id", ""), "版本相关规则", vr.get("rule", ""), "平台", "版本记录", "对应节点 " + vr.get("diag", "")])
    return head, rows


def _write_sheet(ws, head: list[str], rows: list[list], widths: list[int]) -> None:
    ws.append(head)
    for c in range(1, len(head) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        cell.border = BORDER
    for row in rows:
        ws.append(row)
    for r in range(2, len(rows) + 2):
        for c in range(1, len(head) + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = BODY_FONT
            cell.alignment = WRAP
            cell.border = BORDER
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 30


def _md(head: list[str], rows: list[list]) -> str:
    def esc(v) -> str:
        return str(v).replace("|", "\\|").replace("\n", " ")

    lines = ["| " + " | ".join(esc(h) for h in head) + " |"]
    lines.append("|" + "|".join([" --- "] * len(head)) + "|")
    for row in rows:
        lines.append("| " + " | ".join(esc(v) for v in row) + " |")
    return "\n".join(lines)


def build_tables(model: Model, docs_dir: str) -> dict[str, str]:
    os.makedirs(docs_dir, exist_ok=True)
    sheets = [
        ("步骤说明", *step_rows(model), [6, 8, 10, 26, 24, 24, 40, 20, 10, 10, 16]),
        ("报价单状态枚举", *state_rows(model), [16, 12, 52, 10]),
        ("状态流转", *transition_rows(model), [8, 20, 46, 20, 16, 8, 22]),
        ("审批路由", *routing_rows(model), [6, 10, 58, 22, 22, 12, 12]),
        ("超时与版本规则", *sla_rows(model), [12, 34, 46, 16, 14, 34]),
    ]
    wb = Workbook()
    wb.remove(wb.active)
    for name, head, rows, widths in sheets:
        ws = wb.create_sheet(name)
        _write_sheet(ws, head, rows, widths)
    xlsx_path = os.path.join(docs_dir, "quote_approval_tables.xlsx")
    wb.save(xlsx_path)

    md_paths = {}
    specs = [
        ("step_table.md", "步骤说明表", *step_rows(model)),
        ("state_table.md", "报价单状态枚举表", *state_rows(model)),
        ("transition_table.md", "状态流转表", *transition_rows(model)),
        ("routing_table.md", "审批路由与超时规则表", *routing_rows(model)),
        ("sla_table.md", "超时与版本规则表", *sla_rows(model)),
    ]
    # 表尾说明：解释图上有边、但状态机里不构成迁移的那类流转（例如客户拒绝后的线索交回）。
    notes = {
        "transition_table.md": "客户拒绝（T16）终止的是报价单本身；随后由图中的 N20 → N35（E30「回线索流程」）把线索交回招商线索池，"
        "属于单据状态之外的线索流转，因此不单列状态迁移，只在步骤说明表与流程图中体现。",
    }
    for fname, title, head, rows in specs:
        path = os.path.join(docs_dir, fname)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("# " + title + "\n\n")
            fh.write("> 由 model/quote_approval.yaml 自动生成，请勿手工编辑。\n\n")
            fh.write(_md(head, rows) + "\n")
            if fname in notes:
                fh.write("\n> 注：" + notes[fname] + "\n")
        md_paths[fname] = path
    md_paths["xlsx"] = xlsx_path
    return md_paths
