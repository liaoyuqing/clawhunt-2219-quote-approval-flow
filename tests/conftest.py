"""测试夹具：合成阈值配置、可控时钟、状态机工厂与仓库路径。"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from src.quote_sm import QuoteMachine, QuoteRequest, SlaPolicy, State, Thresholds  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
T0 = datetime(2026, 3, 2, 9, 0, 0)


@pytest.fixture(scope="session")
def synthetic() -> dict:
    with open(FIXTURES / "synthetic_config.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@pytest.fixture()
def thresholds(synthetic: dict) -> Thresholds:
    th = synthetic["thresholds"]
    return Thresholds(tier_a_max=Decimal(str(th["tier_a_max"])), tier_b_max=Decimal(str(th["tier_b_max"])))


@pytest.fixture()
def sla(synthetic: dict) -> SlaPolicy:
    conf = synthetic["sla"]
    return SlaPolicy(reminder_hours=int(conf["reminder_hours"]), escalate_hours=int(conf["escalate_hours"]))


class FakeClock:
    """可推进的假时钟，避免测试依赖真实时间。"""

    def __init__(self, start: datetime = T0) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> datetime:
        self.now = self.now + timedelta(**kwargs)
        return self.now


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture()
def validity(synthetic: dict) -> timedelta:
    return timedelta(days=int(synthetic["validity_days"]))


@pytest.fixture()
def make_machine(thresholds: Thresholds, sla: SlaPolicy, clock: FakeClock, validity: timedelta, synthetic: dict):
    counter = {"n": 0}

    def factory(request: QuoteRequest | None = None, auto_route: bool = False) -> QuoteMachine:
        counter["n"] += 1
        machine = QuoteMachine(
            quote_id=f"Q-{counter['n']:04d}",
            thresholds=thresholds,
            validity=validity,
            sla=sla,
            clock=clock,
        )
        machine.request = request
        return machine

    return factory


@pytest.fixture()
def repo() -> Path:
    return REPO


def application_payload() -> dict:
    return {
        "application_reason": "客户比价中，希望年度框架一次锁定",
        "customer_background": "同城连锁品牌，扩店节奏稳定",
        "competition": "同业竞品报价更低，需以账期与免租让步换取签约",
    }
