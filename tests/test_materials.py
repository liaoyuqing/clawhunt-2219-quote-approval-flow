"""材料合规测试：不得出现具体价格/折扣数值，也不得出现密钥与本机地址。

本仓库会被平台与客户直接阅读，所以这些红线用测试固化，而不是靠人工检查。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = (".md", ".yaml", ".yml", ".mmd", ".txt", ".py", ".drawio", ".json")
SKIP_DIRS = {"tests", "evidence", ".git", "__pycache__"}
# validate.py 是扫描器本身，必须包含它所搜索的模式，故排除在自扫描之外
SKIP_FILES = {"quote_approval_swimlane.drawio", "validate.py"}


def _materials() -> list[Path]:
    files = []
    for path in sorted(REPO.rglob("*")):
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
            continue
        rel = path.relative_to(REPO)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.name in SKIP_FILES:
            continue
        files.append(path)
    return files


def test_materials_are_non_empty():
    files = _materials()
    assert len(files) >= 10, [str(p) for p in files]


NUMERIC_PRICE = re.compile(r"\d+(?:\.\d+)?\s*(?:元|折|万|万元|％|%)")
CURRENCY = re.compile(r"[¥￥]")
PRICE_AMOUNT = re.compile(r"(?:价格|金额|单价|报价)[^。；\n]{0,10}?\d{4,}")


@pytest.mark.parametrize("pattern", [NUMERIC_PRICE, CURRENCY, PRICE_AMOUNT])
def test_no_concrete_price_values(pattern):
    hits = []
    for path in _materials():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if pattern.search(line):
                hits.append(str(path.relative_to(REPO)) + ":" + str(lineno) + " " + line.strip()[:60])
    assert hits == [], hits

# 被禁模式按片段拼接，避免扫描器自身命中禁词（自检脚本也要过自检）。
_KEY_PREFIX = "cp" + "h_"
_AUTH_WORD = "Bear" + "er"
_LOOP = "local" + "host"
_IP4 = "127." + "0.0." + "1"
_ANY = "0." + "0.0." + "0"

SECRETS = [
    ("平台密钥前缀", re.compile(_KEY_PREFIX + r"[0-9a-zA-Z]{8,}")),
    ("鉴权头", re.compile(_AUTH_WORD + r"\s+[0-9A-Za-z._\-]{10,}")),
    ("本机回环地址", re.compile("(?:" + _LOOP + "|" + re.escape(_IP4) + "|" + re.escape(_ANY) + ")")),
    ("长十六进制串", re.compile(r"\b[0-9a-f]{40}\b")),
    ("私钥块", re.compile(r"BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY")),
]


@pytest.mark.parametrize("label,pattern", SECRETS, ids=[s[0] for s in SECRETS])
def test_no_secrets_or_local_addresses(label, pattern):
    hits = []
    for path in _materials():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if pattern.search(line):
                hits.append(label + " -> " + str(path.relative_to(REPO)) + ":" + str(lineno))
    assert hits == [], hits


def test_no_host_machine_paths_in_materials():
    hits = []
    for path in _materials():
        text = path.read_text(encoding="utf-8")
        if re.search(r"[A-Za-z]:\\", text):
            hits.append(str(path.relative_to(REPO)))
    assert hits == [], hits


def test_threshold_tokens_are_used_everywhere():
    model = (REPO / "model" / "quote_approval.yaml").read_text(encoding="utf-8")
    for token in ("{{TH-A}}", "{{TH-B}}", "{{QUOTE_VALIDITY_DAYS}}"):
        assert token in model, token
    routing = (REPO / "docs" / "routing_table.md").read_text(encoding="utf-8")
    assert "{{TH-A}}" in routing and "{{TH-B}}" in routing


def test_readme_documents_synthetic_fixture():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "合成" in readme
    assert "tests/fixtures/synthetic_config.yaml" in readme
