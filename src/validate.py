"""结构校验：把 4 条验收标准写成可执行断言，并扫描材料里的价格/折扣数值。"""
from __future__ import annotations

import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from .layout import Layout
from .model import LANE_ORDER, Model, load_model


@dataclass
class Result:
    id: str
    name: str
    passed: bool = True
    checks: list = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str) -> None:
        self.checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            self.passed = False


GUARDED_NUMERIC = re.compile(r"\d+(?:\.\d+)?\s*(?:元|折|%|％|万)")
CURRENCY = re.compile(r"[¥￥]")
PRICE_CONTEXT = re.compile(r"(价格|金额|单价|报价)[^。；\n]{0,10}?\d{4,}")
DISCOUNT_CTX = re.compile(r"折扣[^。；\n]{0,8}?\d")


def check_ac1(model: Model, layout: Layout) -> Result:
    r = Result("AC1", "泳道/步骤/网关结构")
    lanes = [lane.id for lane in model.lanes]
    r.add("泳道数量", len(lanes) >= 6, "泳道 " + str(len(lanes)) + " 条：" + "、".join(lane.name for lane in model.lanes))
    tasks = [n for n in model.nodes if n.kind == "task"]
    r.add("处理步骤数量", len(tasks) >= 14, "处理步骤 " + str(len(tasks)) + " 个（阈值 14）")
    total = len(model.nodes)
    r.add("节点总数", total >= 16, "节点总计 " + str(total) + " 个")

    gateways = model.gateways()
    names = [g.title for g in gateways]
    r.add("排他网关数量", len(gateways) == 2, "排他网关 " + str(len(gateways)) + " 个：" + "、".join(names))
    r.add("网关①为「是否需审批」", any("是否需审批" in n for n in names), "网关名称：" + "、".join(names))
    r.add("网关②为「审批结果」", any("审批结果" in n for n in names), "网关名称：" + "、".join(names))
    r.add(
        "网关出口数≥2（排他）",
        all(len(model.out_edges(g.id)) >= 2 for g in gateways),
        "；".join(g.id + " 出口 " + str(len(model.out_edges(g.id))) + " 条" for g in gateways),
    )
    r.add(
        "网关类型为排他",
        all(g.gateway_type == "exclusive" for g in gateways),
        "；".join(g.id + "=" + str(g.gateway_type) for g in gateways),
    )

    ids = {n.id for n in model.nodes}
    dangling = [e.id for e in model.edges if e.src not in ids or e.dst not in ids]
    r.add("连线端点均存在", not dangling, "悬空连线：" + ("、".join(dangling) if dangling else "无"))

    # 起点集合 = 起点事件 + 外部输入节点（如财务价目表维护，由自身触发）
    roots = {n.id for n in model.nodes if n.kind == "start" or n.external}
    reach = set(roots)
    changed = True
    while changed:
        changed = False
        for e in model.edges:
            if e.src in reach and e.dst not in reach:
                reach.add(e.dst)
                changed = True
    unreachable = sorted(ids - reach)
    r.add(
        "起点可达所有节点",
        not unreachable,
        "起点 " + "、".join(sorted(roots)) + "；不可达：" + ("、".join(unreachable) if unreachable else "无"),
    )

    ends = {n.id for n in model.nodes if n.kind == "end"}
    back = set(ends)
    changed = True
    while changed:
        changed = False
        for e in model.edges:
            if e.dst in back and e.src not in back:
                back.add(e.src)
                changed = True
    dead = sorted(ids - back)
    r.add("所有节点可到达终态", not dead, "无法到达终态：" + ("、".join(dead) if dead else "无"))
    r.add("终止状态数量", len(ends) >= 4, "终止状态 " + str(len(ends)) + " 个：" + "、".join(sorted(ends)))

    empty = [lane for lane in lanes if not any(n.lane == lane for n in model.nodes)]
    r.add("无空泳道", not empty, "空泳道：" + ("、".join(empty) if empty else "无"))

    # 客户三种响应必须都有去向：接受→签约、还价→新版本重审、拒绝→回线索流程
    resp = {e.label.split(" ")[0]: e for e in model.out_edges("N18")}
    resp_ok = {"接受", "还价→新版本", "拒绝"} <= set(resp)
    r.add("客户响应三分支齐全", resp_ok, "N18 出口：" + "、".join(e.label + "→" + e.dst for e in model.out_edges("N18")))
    # 客户拒绝必须「结构上」回到线索流程：N18 --拒绝--> 作废节点 --回线索--> 线索池终止节点
    reject_edge = next((e for e in model.out_edges("N18") if e.label.startswith("拒绝")), None)
    reject_node = model.node(reject_edge.dst) if reject_edge else None
    lead_edge = next((e for e in model.out_edges(reject_node.id)), None) if reject_node else None
    lead_node = model.node(lead_edge.dst) if lead_edge else None
    chain_ok = bool(lead_edge) and lead_node.kind == "end" and "线索" in lead_node.title and "线索" in lead_edge.label
    r.add(
        "客户拒绝支回到线索流程（有实际出边）",
        chain_ok,
        (reject_edge.id + " 拒绝 → " + reject_node.id + "「" + reject_node.title + "」 → "
         + lead_edge.id + "「" + lead_edge.label + "」 → " + lead_node.id + "「" + lead_node.title + "」"
         + "（kind=" + lead_node.kind + "）") if chain_ok else (
            ("拒绝支 " + (reject_edge.id if reject_edge else "缺失") + "；作废节点 " + (reject_node.id if reject_node else "缺失")
             + " 无回线索出边")),
    )
    return r


def check_ac2(model: Model, docs_dir: str) -> Result:
    r = Result("AC2", "审批路由 A/B/C 与符号阈值")
    tiers = {t.id: t for t in model.tiers}
    r.add("档位数量", set(tiers) >= {"A", "B", "C"}, "档位：" + "、".join(sorted(tiers)))
    chains = {"A": ("ZG",), "B": ("ZG", "CW"), "C": ("ZG", "CW", "GL")}
    for tid, want in chains.items():
        got = tuple(tiers[tid].chain) if tid in tiers else ()
        r.add("档位 " + tid + " 审批链", got == want, "期望 " + str(list(want)) + " 实际 " + str(list(got)))
    r.add("档位 A 只用符号阈值", "{{TH-A}}" in tiers["A"].threshold_expr, tiers["A"].threshold_expr)
    r.add(
        "档位 B 用两个符号阈值",
        "{{TH-A}}" in tiers["B"].threshold_expr and "{{TH-B}}" in tiers["B"].threshold_expr,
        tiers["B"].threshold_expr,
    )
    r.add(
        "档位 C 覆盖三条升级诱因",
        all(flag in model.escalate_flags for flag in ("rent_free", "payment_term_change", "clause_change")),
        "升级诱因：" + "、".join(model.escalate_flags),
    )
    r.add(
        "阈值表达式不含具体数值",
        not any(re.search(r"\d", t.threshold_expr.replace("TH-A", "").replace("TH-B", "")) for t in model.tiers),
        "；".join(t.id + "=" + t.threshold_expr for t in model.tiers),
    )
    r.add(
        "符号表定义齐全",
        set(model.symbols) >= {"threshold_tier_a", "threshold_tier_b", "validity_days"},
        "符号：" + "、".join(sorted(model.symbols)),
    )
    r.add(
        "SLA 时限为 24/48",
        {item.get("hours") for item in model.sla} == {24, 48},
        "SLA：" + "、".join(str(item.get("hours")) + "h→" + str(item.get("action")) for item in model.sla),
    )
    routing_md = os.path.join(docs_dir, "routing_table.md")
    if os.path.exists(routing_md):
        text = open(routing_md, encoding="utf-8").read()
        r.add("路由表文件存在", True, "docs/routing_table.md")
        r.add(
            "路由表覆盖三个档位",
            all(("档位 " + t) in text or ("| " + t + " |") in text for t in ("A", "B", "C")),
            "路由表含档位 A/B/C 行",
        )
        r.add("路由表含符号阈值", "{{TH-A}}" in text and "{{TH-B}}" in text, "路由表含 {{TH-A}}/{{TH-B}}")
    else:
        r.add("路由表文件存在", False, "缺少 docs/routing_table.md")
    r.add("路由表含不可跳级约束", "不得跳级" in model.rules.get("R-MATRIX", ""), model.rules.get("R-MATRIX", ""))
    return r


def check_ac3(model: Model) -> Result:
    r = Result("AC3", "状态枚举与流转")
    states = {s.code: s for s in model.states}
    r.add("状态数量=10", len(states) == 10, "状态 " + str(len(states)) + " 个：" + "、".join(s.name for s in model.states))
    terminal = {c for c, s in states.items() if s.terminal}
    r.add("终态集合", terminal == {"rejected", "accepted", "expired", "voided"}, "终态：" + "、".join(sorted(terminal)))

    bad = []
    for t in model.transitions:
        if t.src not in states or t.dst not in states:
            bad.append(t.id + " 端点非法")
        if not t.trigger or not t.role or not t.diag:
            bad.append(t.id + " 缺触发条件/岗位/图节点")
    r.add("流转定义完整", not bad, "问题：" + ("；".join(bad) if bad else "无"))
    r.add("流转数量≥15", len(model.transitions) >= 15, "流转 " + str(len(model.transitions)) + " 条")

    out_states = {t.src for t in model.transitions}
    missing = sorted(set(states) - out_states - terminal)
    r.add("非终态均有出口", not missing, "无出口：" + ("、".join(missing) if missing else "无"))
    from_terminal = [t.id for t in model.transitions if t.src in terminal]
    r.add("终态无出口", not from_terminal, "终态出口：" + ("、".join(from_terminal) if from_terminal else "无"))

    reach = {"draft"}
    changed = True
    while changed:
        changed = False
        for t in model.transitions:
            if t.src in reach and t.dst not in reach:
                reach.add(t.dst)
                changed = True
    r.add("全部状态可由草稿到达", reach == set(states), "未到达：" + "、".join(sorted(set(states) - reach)))

    diag_ok = all(t.diag in {n.id for n in model.nodes} for t in model.transitions)
    r.add("流转指向真实图节点", diag_ok, "流转的 diag 全部落在图上节点")

    back = set(terminal)
    changed = True
    while changed:
        changed = False
        for t in model.transitions:
            if t.dst in back and t.src not in back:
                back.add(t.src)
                changed = True
    r.add("所有状态可到达终态", back == set(states), "不能终止：" + "、".join(sorted(set(states) - back)))

    # 驳回与客户拒绝必须同口径「回线索流程」：各自落到一个终态，且两条回线索规则都写明
    pair = {t.id: t for t in model.transitions if t.id in ("T08", "T16")}
    rule_hit = "线索" in model.rules.get("R-REJECT", "") and "线索" in model.rules.get("R-VOID-LEAD", "")
    both_terminal = all(states[t.dst].terminal for t in pair.values()) and pair["T08"].dst != pair["T16"].dst
    r.add(
        "驳回与客户拒绝同口径回线索",
        len(pair) == 2 and rule_hit and both_terminal and "线索" in pair["T16"].trigger,
        "；".join(t.id + "(" + states[t.dst].name + ")：" + t.trigger for t in sorted(pair.values(), key=lambda x: x.id))
        + "；规则 R-REJECT/R-VOID-LEAD 均写明回线索=" + str(rule_hit),
    )
    return r


def check_ac4(model: Model, layout: Layout, docs_dir: str, repo_dir: str) -> Result:
    r = Result("AC4", "版本规则与无价格数值")
    version_nodes = [n for n in model.nodes if "版本" in n.title or "作废" in n.title]
    r.add("图中存在版本步骤", bool(version_nodes), "版本相关节点：" + "、".join(n.id + " " + n.title for n in version_nodes))
    r.add("版本规则条数≥4", len(model.version_rules) >= 4, "版本规则 " + str(len(model.version_rules)) + " 条")
    r.add(
        "版本号单调递增规则存在",
        any("v(n+1)" in vr.get("rule", "") or "递增" in vr.get("rule", "") for vr in model.version_rules),
        "；".join(vr.get("rule", "") for vr in model.version_rules),
    )
    r.add("有效期规则存在", "R-VALIDITY" in model.rules, model.rules.get("R-VALIDITY", ""))
    r.add(
        "生成 PDF 节点带版本号与有效期",
        any("有效期" in n.title and "版本号" in n.title for n in model.nodes),
        "；".join(n.title for n in model.nodes if "PDF" in n.title),
    )

    scan_files: list[str] = []
    for base in (os.path.join(repo_dir, "model"), docs_dir):
        for name in sorted(os.listdir(base)):
            if name.endswith((".md", ".yaml", ".yml")):
                scan_files.append(os.path.join(base, name))
    readme = os.path.join(repo_dir, "README.md")
    if os.path.exists(readme):
        scan_files.append(readme)

    hits = []
    for path in scan_files:
        with open(path, encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, start=1):
                if GUARDED_NUMERIC.search(line) or CURRENCY.search(line):
                    hits.append(os.path.basename(path) + ":" + str(lineno) + " " + line.strip()[:60])
    r.add("材料不含价格/折扣数值", not hits, "命中：" + ("；".join(hits) if hits else "无（扫描 " + str(len(scan_files)) + " 个文本文件）"))

    price_ctx = []
    for path in scan_files:
        with open(path, encoding="utf-8") as fh:
            for lineno, line in enumerate(fh, start=1):
                if PRICE_CONTEXT.search(line) or DISCOUNT_CTX.search(line):
                    price_ctx.append(os.path.basename(path) + ":" + str(lineno) + " " + line.strip()[:60])
    r.add(
        "「价格/金额/折扣+具体数字」模式未出现",
        not price_ctx,
        "命中：" + ("；".join(price_ctx) if price_ctx else "无（版号 v1、时限 24h/48h 不误报）"),
    )

    for rel in ("quote_approval_swimlane.png", "quote_approval_swimlane.pdf", "quote_approval_swimlane.drawio", "quote_approval_tables.xlsx"):
        path = os.path.join(docs_dir, rel)
        ok = os.path.exists(path) and os.path.getsize(path) > 2000
        r.add("产物存在 " + rel, ok, (str(os.path.getsize(path)) + " 字节") if os.path.exists(path) else "缺失")

    drawio_path = os.path.join(docs_dir, "quote_approval_swimlane.drawio")
    if os.path.exists(drawio_path):
        tree = ET.parse(drawio_path)
        cells = list(tree.getroot().iter("mxCell"))
        lanes = sum(1 for c in cells if "swimlane" in (c.get("style") or ""))
        rhombus = sum(1 for c in cells if "rhombus" in (c.get("style") or ""))
        vertex = sum(1 for c in cells if c.get("vertex") == "1")
        edge = sum(1 for c in cells if c.get("edge") == "1")
        r.add("drawio 可解析", True, "解析成功，单元格 " + str(len(cells)) + " 个")
        r.add("drawio 泳道数≥6", lanes >= 6, "swimlane 单元格 " + str(lanes) + " 个")
        r.add("drawio 菱形网关=2", rhombus == 2, "rhombus 单元格 " + str(rhombus) + " 个")
        r.add("drawio 连线覆盖全部边", edge == len(model.edges), "edge 单元格 " + str(edge) + " 条，模型边 " + str(len(model.edges)) + " 条")
        r.add("drawio 顶点覆盖全部节点", vertex - lanes == len(model.nodes), "节点顶点 " + str(vertex - lanes) + " 个，模型节点 " + str(len(model.nodes)) + " 个")
    else:
        r.add("drawio 可解析", False, "缺少 drawio 文件")
    return r


def run(repo_dir: str) -> dict:
    docs_dir = os.path.join(repo_dir, "docs")
    model = load_model(os.path.join(repo_dir, "model", "quote_approval.yaml"))
    layout = Layout(model)
    results = [
        check_ac1(model, layout),
        check_ac2(model, docs_dir),
        check_ac3(model),
        check_ac4(model, layout, docs_dir, repo_dir),
    ]
    payload = {
        "ac1_passed": results[0].passed,
        "ac2_passed": results[1].passed,
        "ac3_passed": results[2].passed,
        "ac4_passed": results[3].passed,
        "all_passed": all(x.passed for x in results),
        "checks_total": sum(len(x.checks) for x in results),
        "checks_failed": sum(1 for x in results for c in x.checks if not c["ok"]),
        "results": [{"id": x.id, "name": x.name, "passed": x.passed, "checks": x.checks} for x in results],
    }
    return payload


def render_report(payload: dict) -> str:
    lines = []
    for res in payload["results"]:
        lines.append("[" + ("PASS" if res["passed"] else "FAIL") + "] " + res["id"] + " " + res["name"])
        for c in res["checks"]:
            lines.append("    " + ("ok  " if c["ok"] else "FAIL") + " " + c["check"] + " :: " + c["detail"])
    lines.append("")
    lines.append(
        "汇总: " + str(payload["checks_total"]) + " 项检查，" + str(payload["checks_failed"]) + " 项失败，"
        + ("全部通过" if payload["all_passed"] else "存在失败")
    )
    return "\n".join(lines)


def write_report(repo_dir: str, payload: dict) -> str:
    out_dir = os.path.join(repo_dir, "evidence")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "validation.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    text = render_report(payload)
    path = os.path.join(out_dir, "validation.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    print(text)
    return path


def main(argv: list[str]) -> int:
    repo_dir = argv[1] if len(argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    payload = run(repo_dir)
    write_report(repo_dir, payload)
    return 0 if payload["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
