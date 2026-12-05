"""验收标准测试：AC1–AC4 逐条断言（读 src/validate.py 的结构校验结果）。

本文件与 src/validate.py 的区别：validate 是给人看的报告，这里是测试入口。
两者都读同一份模型与同一批产物，任何一方失败都视为交付不合格。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.validate import run as run_validate

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def report() -> dict:
    return run_validate(str(REPO))


def _checks(report: dict, ac: str) -> dict:
    for item in report["results"]:
        if item["id"] == ac:
            return {c["check"]: c for c in item["checks"]}
    raise AssertionError("缺少 " + ac)


def test_report_covers_four_acceptance_criteria(report):
    assert [item["id"] for item in report["results"]] == ["AC1", "AC2", "AC3", "AC4"]
    assert report["checks_total"] >= 50


def test_all_checks_pass(report):
    failures = [
        item["id"] + "/" + c["check"]
        for item in report["results"]
        for c in item["checks"]
        if not c["ok"]
    ]
    assert failures == [], failures
    assert report["checks_failed"] == 0
    assert report["all_passed"] is True


def test_ac1_lanes_steps_and_two_gateways(report):
    checks = _checks(report, "AC1")
    assert all(c["ok"] for c in checks.values())
    assert "泳道数量" in checks and "处理步骤数量" in checks
    assert "排他网关数量" in checks
    assert "网关①为「是否需审批」" in checks and "网关②为「审批结果」" in checks
    assert "起点可达所有节点" in checks and "所有节点可到达终态" in checks


def test_ac2_routing_table_and_symbolic_thresholds(report):
    checks = _checks(report, "AC2")
    assert all(c["ok"] for c in checks.values())
    for key in ("档位 A 审批链", "档位 B 审批链", "档位 C 审批链"):
        assert key in checks
    assert checks["阈值表达式不含具体数值"]["ok"]
    assert checks["路由表含符号阈值"]["ok"]


def test_ac3_state_enumeration_and_transitions(report):
    checks = _checks(report, "AC3")
    assert all(c["ok"] for c in checks.values())
    assert checks["状态数量=10"]["ok"]
    assert checks["流转定义完整"]["ok"]
    assert checks["终态无出口"]["ok"]


def test_ac4_version_rules_and_no_numeric_prices(report):
    checks = _checks(report, "AC4")
    assert all(c["ok"] for c in checks.values())
    assert checks["版本号单调递增规则存在"]["ok"]
    assert checks["生成 PDF 节点带版本号与有效期"]["ok"]
    assert checks["材料不含价格/折扣数值"]["ok"]


def test_validation_evidence_files_exist_and_agree(report):
    text_path = REPO / "evidence" / "validation.txt"
    json_path = REPO / "evidence" / "validation.json"
    assert text_path.exists() and json_path.exists()
    text = text_path.read_text(encoding="utf-8")
    assert "[PASS] AC1" in text and "[PASS] AC4" in text
    assert "0 项失败" in text and "全部通过" in text
    stored = json.loads(json_path.read_text(encoding="utf-8"))
    assert stored["all_passed"] is True
    assert stored["checks_total"] == report["checks_total"]
