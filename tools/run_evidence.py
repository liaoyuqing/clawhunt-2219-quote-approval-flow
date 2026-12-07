"""一键重跑全部证据：构建 -> 测试 -> 产物清单，日志写入 evidence/。

用法：python tools/run_evidence.py
退出码：构建校验与测试全部通过时为 0，否则为 1。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(REPO, "docs")
EVIDENCE = os.path.join(REPO, "evidence")


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> int:
    os.makedirs(EVIDENCE, exist_ok=True)

    build = run([sys.executable, "-m", "src.build_all"])
    print(build.stdout.strip().splitlines()[-1] if build.stdout.strip() else "build: no output")

    tests = run([sys.executable, "-m", "pytest", "tests", "-q"])
    pytest_log = os.path.join(EVIDENCE, "pytest.log")
    with open(pytest_log, "w", encoding="utf-8") as fh:
        fh.write((tests.stdout + tests.stderr).strip() + "\n")
    tail = (tests.stdout + tests.stderr).strip().splitlines()
    print("pytest: " + (tail[-1] if tail else "no output"))

    sizes = []
    for name in sorted(os.listdir(DOCS)):
        path = os.path.join(DOCS, name)
        if os.path.isfile(path):
            sizes.append((name, os.path.getsize(path)))
    report = json.load(open(os.path.join(EVIDENCE, "validation.json"), encoding="utf-8"))
    with open(os.path.join(REPO, "model", "quote_approval.yaml"), encoding="utf-8") as fh:
        import yaml
        raw = yaml.safe_load(fh)
    model_line = "lanes=%d nodes=%d edges=%d states=%d transitions=%d tiers=%d" % (
        len(raw["lanes"]), len(raw["nodes"]), len(raw["edges"]), len(raw["states"]),
        len(raw["transitions"]), len(raw["routing"]["tiers"]))

    smoke = os.path.join(EVIDENCE, "render_smoke.log")
    with open(smoke, "w", encoding="utf-8") as fh:
        fh.write("# 产物清单（python tools/run_evidence.py 之后实测，单位：字节）\n")
        fh.write("# 复跑：python tools/run_evidence.py\n")
        for name, size in sizes:
            fh.write("%s  %d\n" % (name, size))
        fh.write("\n# 模型规模：" + model_line + "\n")
        fh.write("# 校验：%d checks, %d failed, all_passed=%s（见 evidence/validation.txt）\n" % (
            report["checks_total"], report["checks_failed"], report["all_passed"]))
        fh.write("# 测试：见 evidence/pytest.log\n")
        fh.write("# 说明：PDF 内嵌生成时间、xlsx 内嵌 docProps 时间戳，重建后这两个文件的字节数会变（内容不变）\n")
    print("smoke: %d 个产物，模型 %s" % (len(sizes), model_line))

    ok = build.returncode == 0 and tests.returncode == 0
    print("evidence: build_exit=%d test_exit=%d all_ok=%s" % (build.returncode, tests.returncode, ok))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
