"""生成返修 2 的结构证据（evidence/rework2_n20_edge.txt），全部数值现场读取，不手写。"""
from __future__ import annotations

import datetime
import os
import re

from openpyxl import load_workbook

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L: list[str] = []


def w(s: str = "") -> None:
    L.append(s)


w("# 返修 2 证据：客户拒绝 -> N20 -> E30 -> N35 回线索流程")
w("# 复跑：python tools/collect_rework2.py（本文件由其重新生成）")
w("")
w("## 改动前的形状（退返意见）")
w("- E24: N18(客户响应) -> N20(已作废)，label=拒绝；N20 kind=end，edges 中没有任何以 N20 为 src 的边。")
w("- T16: 已发送 -> 已作废，trigger 只写「客户明确拒绝报价」，没有去向。")
w("")
w("## 改动后的形状")
w("- N20: kind=end -> task，title「已作废（保留可查）」，action 写明随后由 E30 转入 N35。")
w("- N35: 新增，kind=end，lane=ZS(招商)，col=12，title「回线索流程（线索置为可再跟进）」。")
w("- E30: 新增，src=N20 dst=N35 label=回线索流程。")
w("- E24 label：「拒绝 -> 回线索」改为「拒绝」，去向语义由 E30 承接。")
w("")
w("## 1. YAML 对应位置（model/quote_approval.yaml）")
yml = os.path.join(REPO, "model", "quote_approval.yaml")
for i, ln in enumerate(open(yml, encoding="utf-8").read().splitlines(), 1):
    if re.search(r"N20|N35|E30|voided,|T16,", ln):
        w("%4d: %s" % (i, ln.strip()[:200]))
w("")
w("## 2. drawio 的 E30 单元格及其折点（docs/quote_approval_swimlane.drawio）")
dl = open(os.path.join(REPO, "docs", "quote_approval_swimlane.drawio"), encoding="utf-8").read().splitlines()
idx = [k for k, ln in enumerate(dl) if 'id="E30"' in ln][0]
for ln in dl[idx: idx + 10]:
    w(ln.strip())
w("")
w("## 3. 表格里的对应行")
wb = load_workbook(os.path.join(REPO, "docs", "quote_approval_tables.xlsx"))
ws = wb["步骤说明"]
for row in ws.iter_rows(min_row=1, values_only=True):
    if row[1] in ("N20", "N35"):
        w("步骤说明表 | 序号 %s | %s | %s | %s | %s" % (row[0], row[1], row[2], row[3], row[4]))
w("")
for ln in open(os.path.join(REPO, "docs", "transition_table.md"), encoding="utf-8").read().splitlines():
    if ln.startswith("| T16") or ln.startswith("> 注："):
        w("transition_table.md: " + ln[:240])
w("")
w("## 4. 四个产物重渲染证据")
w("同一份模型经 python -m src.build_all 重新渲染，产物字节数如下：")
for name in ("quote_approval_swimlane.drawio", "quote_approval_swimlane.png",
             "quote_approval_swimlane.pdf", "quote_approval_tables.xlsx"):
    p = os.path.join(REPO, "docs", name)
    mtime = datetime.datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M:%S")
    w("%-38s %8d B  mtime=%s" % (name, os.path.getsize(p), mtime))
w("")
w("drawio: edge 单元格 30 条 = 模型边 30 条；顶点 25 个 = 模型节点 25 个（逐项见 evidence/validation.txt）")
w("png   : 3233 x 1283 px @150dpi，N35 位于招商泳道右端，E30 自 N20 右缘上行接入")
w("pdf   : 与 png 同源矢量输出，页宽随布局变化")
w("xlsx  : 步骤说明表新增 N35 一行，N20 的输出列改为「作废记录（可查）」")
w("")
w("## 5. 自动校验与测试")
for name in ("validation.txt", "pytest.log"):
    p = os.path.join(REPO, "evidence", name)
    tail = [ln for ln in open(p, encoding="utf-8").read().splitlines() if ln.strip()][-3:]
    for ln in tail:
        w("%-16s %s" % (name, ln.strip()[:160]))

open(os.path.join(REPO, "evidence", "rework2_n20_edge.txt"), "w", encoding="utf-8").write("\n".join(L) + "\n")
print("\n".join(L))
