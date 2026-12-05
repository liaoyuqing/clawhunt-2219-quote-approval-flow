"""一键构建全部交付物：泳道图（PNG/PDF/drawio/mermaid）、表格、校验报告。

用法：python -m src.build_all [repo_dir]
"""
from __future__ import annotations

import os
import sys
import time

from .layout import Layout
from .model import load_model
from .render_drawio import render_drawio
from .render_figure import CJK_FONT, render
from .render_mermaid import render_mermaid
from .render_tables import build_tables
from .validate import run as run_validate, write_report


def main(argv: list[str]) -> int:
    repo = argv[1] if len(argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    docs = os.path.join(repo, "docs")
    evidence = os.path.join(repo, "evidence")
    os.makedirs(docs, exist_ok=True)
    os.makedirs(evidence, exist_ok=True)
    log: list[str] = []

    def say(msg: str) -> None:
        print(msg)
        log.append(msg)

    t0 = time.time()
    say("build: model/quote_approval.yaml + docs/")
    say("cjk_font=" + CJK_FONT)

    model = load_model(os.path.join(repo, "model", "quote_approval.yaml"))
    layout = Layout(model)
    say("model: lanes=%d nodes=%d edges=%d states=%d transitions=%d tiers=%d" % (
        len(model.lanes), len(model.nodes), len(model.edges), len(model.states), len(model.transitions), len(model.tiers)))
    say("layout: %.2f x %.2f 单位 / 文件 %.0f x %.0f px @150dpi" % (
        layout.width, layout.height, layout.width * 0.52 * 150, layout.height * 0.52 * 150))

    png, pdf = render(model, os.path.join(docs, "quote_approval_swimlane.png"), os.path.join(docs, "quote_approval_swimlane.pdf"))
    say("figure: " + os.path.basename(png) + " " + str(os.path.getsize(png)) + " B, " + os.path.basename(pdf) + " " + str(os.path.getsize(pdf)) + " B")

    drawio = render_drawio(model, layout, os.path.join(docs, "quote_approval_swimlane.drawio"))
    say("drawio: " + os.path.basename(drawio) + " " + str(os.path.getsize(drawio)) + " B")

    mmd = render_mermaid(model, os.path.join(docs, "quote_approval_swimlane.mmd"))
    say("mermaid: " + os.path.basename(mmd) + " " + str(os.path.getsize(mmd)) + " B")

    tables = build_tables(model, docs)
    for name, path in sorted(tables.items()):
        say("table: " + os.path.basename(path) + " " + str(os.path.getsize(path)) + " B")

    payload = run_validate(repo)
    write_report(repo, payload)
    say("validate: %d checks, %d failed, all_passed=%s" % (payload["checks_total"], payload["checks_failed"], payload["all_passed"]))
    say("elapsed: %.1fs" % (time.time() - t0))

    with open(os.path.join(evidence, "build_all.log"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(log) + "\n")
    return 0 if payload["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
