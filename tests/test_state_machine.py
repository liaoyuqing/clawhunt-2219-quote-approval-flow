"""状态迁移测试：合法/非法迁移、档位边界、逐级收口、SLA 与版本。

覆盖 AC3（10 状态与流转触发条件）与 AC4（版本规则）的可执行部分，
并验证代码枚举与 model/quote_approval.yaml 不漂移。
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from conftest import application_payload
from src.quote_sm import (
    EVENTS,
    LEGAL,
    STATE_LABELS,
    TERMINAL_STATES,
    AuthorizationError,
    GuardFailed,
    IllegalTransition,
    QuoteRequest,
    SlaPolicy,
    State,
    Thresholds,
    load_model_states,
    load_model_tiers,
    tier_chain,
    tier_for,
)

ENUM_EXPECTED = [
    ("draft", "草稿", False),
    ("pending_approval", "待审批", False),
    ("in_approval", "审批中", False),
    ("returned", "已退回", False),
    ("rejected", "已驳回", True),
    ("approved", "已通过", False),
    ("sent", "已发送", False),
    ("accepted", "已接受", True),
    ("expired", "已过期", True),
    ("voided", "已作废", True),
]


# ---------- 枚举与模型一致性 ----------
def test_state_enum_has_ten_states():
    assert len(State) == 10
    assert len(LEGAL) == 17
    assert TERMINAL_STATES == {State.REJECTED, State.ACCEPTED, State.EXPIRED, State.VOIDED}


def test_enum_matches_model_yaml():
    model_states = load_model_states()
    assert len(model_states) == 10
    assert model_states == ENUM_EXPECTED
    for code, name, _terminal in model_states:
        assert State(code).label == name


def test_tier_chains_match_model_yaml():
    assert load_model_tiers() == [("A", ("ZG",)), ("B", ("ZG", "CW")), ("C", ("ZG", "CW", "GL"))]
    for tier, chain in load_model_tiers():
        assert tier_chain(tier) == chain


def test_every_state_reachable_from_draft():
    seen = {State.DRAFT}
    frontier = [State.DRAFT]
    while frontier:
        cur = frontier.pop()
        for (event, src), dst in LEGAL.items():
            if src is cur and dst not in seen:
                seen.add(dst)
                frontier.append(dst)
    assert seen == set(State), f"不可达状态：{sorted(s.value for s in set(State) - seen)}"


def test_non_terminal_states_have_outgoing_and_terminal_have_none():
    for state in State:
        outgoing = [evt for (evt, src) in LEGAL if src is state]
        if state in TERMINAL_STATES:
            assert outgoing == [], f"终态 {state.value} 不应有出口"
        else:
            assert outgoing, f"非终态 {state.value} 缺少出口"


def test_every_state_can_reach_terminal():
    for state in State:
        seen = {state}
        frontier = [state]
        hit = False
        while frontier and not hit:
            cur = frontier.pop()
            for (_evt, src), dst in LEGAL.items():
                if src is not cur:
                    continue
                if dst in TERMINAL_STATES:
                    hit = True
                    break
                if dst not in seen:
                    seen.add(dst)
                    frontier.append(dst)
        assert hit or state in TERMINAL_STATES, f"状态 {state.value} 无法到达终态"


def test_state_labels_are_unique_chinese():
    assert len(set(STATE_LABELS.values())) == 10
    for label in STATE_LABELS.values():
        assert label and all(ord(ch) > 0x2E80 for ch in label)


# ---------- 非法迁移 ----------
ILLEGAL_CASES = [
    ("approve", State.DRAFT),
    ("approve_final", State.DRAFT),
    ("route", State.DRAFT),
    ("send", State.DRAFT),
    ("customer_accept", State.APPROVED),
    ("submit_approval", State.IN_APPROVAL),
    ("resubmit", State.DRAFT),
    ("expire", State.APPROVED),
    ("route", State.IN_APPROVAL),
    ("send", State.SENT),
    ("customer_accept", State.ACCEPTED),
]


@pytest.mark.parametrize("event,state", ILLEGAL_CASES)
def test_illegal_transitions_raise(event, state, make_machine):
    machine = make_machine()
    machine.state = state
    with pytest.raises(IllegalTransition) as excinfo:
        machine.fire(event, actor="ZS")
    assert state.value in str(excinfo.value)
    assert event in str(excinfo.value)


@pytest.mark.parametrize("state", sorted(TERMINAL_STATES, key=lambda s: s.value))
@pytest.mark.parametrize("event", list(EVENTS))
def test_terminal_states_reject_every_event(event, state, make_machine):
    machine = make_machine()
    machine.state = state
    with pytest.raises(IllegalTransition) as excinfo:
        machine.fire(event, actor="ZS", reason="测试", comment="测试")
    assert "终态" in str(excinfo.value)


def test_unknown_event_raises(make_machine):
    machine = make_machine()
    with pytest.raises(IllegalTransition):
        machine.fire("teleport", actor="ZS")


# ---------- 主流程 ----------
def _submit(machine, request):
    machine.request = request
    machine.fire("submit_approval", actor="ZS", **application_payload())
    return machine


def test_tier_a_single_level_flow(make_machine, clock):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=960_000)
    machine = _submit(make_machine(), request)
    assert machine.state is State.PENDING_APPROVAL
    machine.fire("route")
    assert machine.state is State.IN_APPROVAL
    assert machine.tier == "A"
    assert machine.chain == ("ZG",)
    assert machine.current_approver == "ZG"
    machine.approve("ZG", "折扣在授权范围内，同意")
    assert machine.state is State.APPROVED
    machine.fire("send")
    assert machine.state is State.SENT
    assert machine.expires_at == clock.now + machine.validity
    machine.fire("customer_accept")
    assert machine.state is State.ACCEPTED
    assert len(machine.history) == 5


def test_tier_b_requires_two_levels_in_order(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=900_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    assert machine.tier == "B" and machine.chain == ("ZG", "CW")
    with pytest.raises(AuthorizationError) as excinfo:
        machine.approve("CW", "财务越级同意")
    assert "无权审批" in str(excinfo.value)
    machine.approve("ZG", "业务侧同意")
    assert machine.state is State.IN_APPROVAL
    assert machine.current_approver == "CW"
    machine.approve("CW", "财务确认收款条件")
    assert machine.state is State.APPROVED
    assert machine.completed == ["ZG", "CW"]


def test_tier_c_requires_three_levels(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=800_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    assert machine.tier == "C" and machine.chain == ("ZG", "CW", "GL")
    machine.approve("ZG", "业务同意")
    machine.approve("CW", "财务同意")
    assert machine.current_approver == "GL"
    machine.approve("GL", "管理层同意")
    assert machine.state is State.APPROVED
    assert machine.completed == ["ZG", "CW", "GL"]


def test_cannot_close_early_with_approve_final(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=800_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    with pytest.raises(GuardFailed) as excinfo:
        machine.fire("approve_final", actor="ZG")
    assert "不能跳过" in str(excinfo.value)
    assert machine.state is State.IN_APPROVAL


def test_cannot_agree_without_comment(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=960_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    with pytest.raises(GuardFailed):
        machine.approve("ZG", "   ")


@pytest.mark.parametrize(
    "missing",
    [
        {"application_reason": "", "customer_background": "有", "competition": "有"},
        {"application_reason": "有", "customer_background": "", "competition": "有"},
        {"application_reason": "有", "customer_background": "有", "competition": ""},
    ],
)
def test_submit_requires_three_fields(make_machine, missing):
    machine = make_machine(QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=900_000))
    with pytest.raises(GuardFailed) as excinfo:
        machine.fire("submit_approval", actor="ZS", **missing)
    assert "必填项缺失" in str(excinfo.value)
    assert machine.state is State.DRAFT


def test_return_requires_reason_and_goes_to_returned(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=900_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    with pytest.raises(GuardFailed) as excinfo:
        machine.return_for_revision("ZG", "")
    assert "修改要求" in str(excinfo.value)
    machine.return_for_revision("ZG", "请补充客户预算证明")
    assert machine.state is State.RETURNED


def test_reject_requires_reason_and_terminates(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=900_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    with pytest.raises(GuardFailed):
        machine.reject("ZG", "")
    machine.reject("ZG", "折扣超出授权且无竞争依据")
    assert machine.state is State.REJECTED
    with pytest.raises(IllegalTransition):
        machine.fire("send")


# ---------- 档位边界 ----------
@pytest.mark.parametrize(
    "requested,expected",
    [
        (1_000_000, "A"),
        (950_000, "A"),
        (949_999, "B"),
        (880_000, "B"),
        (879_999, "C"),
    ],
)
def test_tier_boundaries_are_inclusive_then_exclusive(requested, expected, thresholds):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=requested)
    assert tier_for(request, thresholds) == expected


@pytest.mark.parametrize("flag", ["rent_free", "payment_term_change", "clause_change"])
def test_escalation_flags_force_tier_c(flag, thresholds):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=1_000_000, **{flag: True})
    assert tier_for(request, thresholds) == "C"


def test_discount_ratio_is_exact_decimal(thresholds):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=949_999)
    assert request.discount_ratio == Decimal("0.050001")
    assert isinstance(request.discount_ratio, Decimal)


def test_thresholds_reject_bad_configuration():
    with pytest.raises(ValueError):
        Thresholds(tier_a_max=Decimal("0.10"), tier_b_max=Decimal("0.10"))
    with pytest.raises(ValueError):
        Thresholds(tier_a_max=Decimal("0"), tier_b_max=Decimal("0.1"))


def test_quote_request_rejects_amount_above_list():
    with pytest.raises(ValueError):
        QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=1_000_001)


def test_no_approval_path_when_no_discount(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=1_000_000)
    machine = make_machine(request)
    machine.fire("conclude_no_approval")
    assert machine.state is State.APPROVED
    machine.fire("send")
    assert machine.state is State.SENT


def test_no_approval_path_blocked_when_discount_present(make_machine):
    # 排他网关：只要存在折扣，哪怕低于最低授权档也必须走审批
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=960_000)
    machine = make_machine(request)
    with pytest.raises(GuardFailed) as excinfo:
        machine.fire("conclude_no_approval")
    assert "必须走审批" in str(excinfo.value)
    assert machine.state is State.DRAFT


def test_no_approval_path_blocked_when_escalation_flag(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=1_000_000, rent_free=True)
    with pytest.raises(GuardFailed):
        make_machine(request).fire("conclude_no_approval")


# ---------- SLA ----------
def _in_approval(make_machine, clock, requested=900_000):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=requested)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    return machine


def test_sla_reminder_at_24h_and_escalation_at_48h(make_machine, clock, sla):
    machine = _in_approval(make_machine, clock)
    assert machine.sla_actions() == []
    clock.advance(hours=23)
    assert machine.sla_actions() == []
    clock.advance(hours=1)
    assert machine.sla_actions() == ["reminder"]
    assert machine.sla_actions() == []
    clock.advance(hours=23)
    assert machine.sla_actions() == []
    clock.advance(hours=1)
    assert machine.sla_actions() == ["escalation"]
    assert machine.sla_actions() == []


def test_sla_actions_idempotent_per_level(make_machine, clock):
    machine = _in_approval(make_machine, clock)
    clock.advance(hours=48)
    assert machine.sla_actions() == ["reminder", "escalation"]
    for _ in range(5):
        assert machine.sla_actions() == []


def test_sla_clock_restarts_after_level_change(make_machine, clock):
    machine = _in_approval(make_machine, clock)
    clock.advance(hours=30)
    assert machine.sla_actions() == ["reminder"]
    machine.approve("ZG", "业务同意，转财务")
    assert machine.sla_fired == set()
    assert machine.sla_actions() == []
    clock.advance(hours=24)
    assert machine.sla_actions() == ["reminder"]


def test_sla_silent_outside_approval(make_machine, clock):
    machine = make_machine()
    clock.advance(hours=100)
    assert machine.sla_actions() == []


def test_sla_policy_validation():
    with pytest.raises(ValueError):
        SlaPolicy(reminder_hours=48, escalate_hours=24)
    with pytest.raises(ValueError):
        SlaPolicy(reminder_hours=0, escalate_hours=24)


# ---------- 版本规则 ----------
def test_resubmit_after_return_creates_new_version(make_machine, clock):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=900_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    machine.return_for_revision("ZG", "请补充客户预算证明")
    old = machine.versions[-1]
    clock.advance(minutes=30)
    machine.fire("resubmit", actor="ZS")
    assert machine.version == 2
    assert old.state is State.VOIDED
    assert old.void_reason
    # 重新提交同时派生新版本并回到待审批（新版本重新走档位路由）
    assert machine.state is State.PENDING_APPROVAL
    assert [v.number for v in machine.versions] == [1, 2]
    assert machine.tier is None and machine.chain == () and machine.completed == []


def test_versions_monotonic_never_reused(make_machine, clock):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=900_000)
    machine = _submit(make_machine(), request)
    for i in range(3):
        machine.fire("route")
        machine.return_for_revision("ZG", f"第{i + 1}次退回")
        clock.advance(minutes=10)
        machine.fire("resubmit", actor="ZS")
    numbers = [v.number for v in machine.versions]
    assert numbers == sorted(numbers) == list(range(1, len(numbers) + 1))
    assert numbers[-1] == 4
    assert all(v.state is State.VOIDED for v in machine.versions[:-1])


def test_customer_counter_voids_current_version_and_supports_new_one(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=960_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    machine.approve("ZG", "同意")
    machine.fire("send")
    machine.fire("customer_counter")
    assert machine.state is State.VOIDED
    assert machine.versions[-1].state is State.VOIDED
    machine.new_version(reason="客户还价，派生新版本")
    assert machine.version == 2 and machine.state is State.DRAFT


def test_new_version_resets_sent_and_expiry(make_machine, clock):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=960_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    machine.approve("ZG", "同意")
    machine.fire("send")
    assert machine.expires_at is not None
    machine.new_version("客户还价")
    assert machine.sent_at is None and machine.expires_at is None
    assert machine.state is State.DRAFT


# ---------- 有效期 ----------
def test_expire_requires_due_date(make_machine, clock, validity):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=960_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    machine.approve("ZG", "同意")
    machine.fire("send")
    with pytest.raises(GuardFailed) as excinfo:
        machine.fire("expire")
    assert "未到有效期" in str(excinfo.value)
    clock.advance(days=validity.days)
    machine.fire("expire")
    assert machine.state is State.EXPIRED


def test_accept_after_expiry_is_blocked(make_machine, clock, validity):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=960_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    machine.approve("ZG", "同意")
    machine.fire("send")
    clock.advance(days=validity.days, hours=1)
    with pytest.raises(GuardFailed) as excinfo:
        machine.fire("customer_accept")
    assert "已过有效期" in str(excinfo.value)


# ---------- 作废 ----------
def test_void_requires_reason(make_machine):
    machine = make_machine()
    with pytest.raises(GuardFailed):
        machine.fire("void", actor="ZS", reason="")
    machine.fire("void", actor="ZS", reason="客户取消扩店计划")
    assert machine.state is State.VOIDED


def test_void_role_depends_on_state(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=900_000)
    machine = _submit(make_machine(), request)
    assert machine.state is State.PENDING_APPROVAL
    with pytest.raises(AuthorizationError) as excinfo:
        machine.fire("void", actor="CW", reason="财务作废")
    assert "作废只能由" in str(excinfo.value)
    machine.fire("void", actor="ZS", reason="客户取消扩店计划")
    assert machine.state is State.VOIDED


def test_approval_by_non_approver_role_is_rejected(make_machine):
    request = QuoteRequest(list_amount_cents=1_000_000, requested_amount_cents=960_000)
    machine = _submit(make_machine(), request)
    machine.fire("route")
    with pytest.raises(AuthorizationError) as excinfo:
        machine.approve("ZS", "招商自己批")
    assert "只能由审批岗位执行" in str(excinfo.value)
