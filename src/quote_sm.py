"""报价单状态机：状态枚举、审批档位路由、逐级审批、超时升级与版本递增。

设计约束（与 model/quote_approval.yaml 一一对应）：
* 10 个状态，任何未在 LEGAL 中声明的迁移一律 IllegalTransition；
* 档位阈值只从配置注入（Thresholds），代码中不存在任何具体折扣或价格数值；
* 金额一律以「分」为整数（int），不使用浮点；
* 每次修改都生成新版本，旧版本置为已作废但保留可查。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum

import yaml

MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "model", "quote_approval.yaml")


class State(str, Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    IN_APPROVAL = "in_approval"
    RETURNED = "returned"
    REJECTED = "rejected"
    APPROVED = "approved"
    SENT = "sent"
    ACCEPTED = "accepted"
    EXPIRED = "expired"
    VOIDED = "voided"

    @property
    def label(self) -> str:
        return STATE_LABELS[self]


STATE_LABELS: dict[State, str] = {
    State.DRAFT: "草稿",
    State.PENDING_APPROVAL: "待审批",
    State.IN_APPROVAL: "审批中",
    State.RETURNED: "已退回",
    State.REJECTED: "已驳回",
    State.APPROVED: "已通过",
    State.SENT: "已发送",
    State.ACCEPTED: "已接受",
    State.EXPIRED: "已过期",
    State.VOIDED: "已作废",
}


class IllegalTransition(Exception):
    """状态或事件不匹配：非法的状态迁移。"""

    def __init__(self, state: State, event: str, detail: str = ""):
        self.state = state
        self.event = event
        super().__init__(f"非法迁移：状态 {state.label}({state.value}) 不接受事件 {event}。{detail}".strip())


class AuthorizationError(Exception):
    """操作岗位与当前待办岗位不一致（越权或跳级审批）。"""


class GuardFailed(Exception):
    """迁移的前置条件不满足。"""


# (事件, 源状态) -> 目标状态；未列出即为非法迁移。
LEGAL: dict[tuple[str, State], State] = {
    ("submit_approval", State.DRAFT): State.PENDING_APPROVAL,
    ("conclude_no_approval", State.DRAFT): State.APPROVED,
    ("void", State.DRAFT): State.VOIDED,
    ("void", State.PENDING_APPROVAL): State.VOIDED,
    ("void", State.RETURNED): State.VOIDED,
    ("void", State.APPROVED): State.VOIDED,
    ("route", State.PENDING_APPROVAL): State.IN_APPROVAL,
    ("approve", State.IN_APPROVAL): State.IN_APPROVAL,
    ("approve_final", State.IN_APPROVAL): State.APPROVED,
    ("return_for_revision", State.IN_APPROVAL): State.RETURNED,
    ("reject", State.IN_APPROVAL): State.REJECTED,
    ("resubmit", State.RETURNED): State.PENDING_APPROVAL,
    ("send", State.APPROVED): State.SENT,
    ("customer_accept", State.SENT): State.ACCEPTED,
    ("customer_reject", State.SENT): State.VOIDED,
    ("customer_counter", State.SENT): State.VOIDED,
    ("expire", State.SENT): State.EXPIRED,
}

EVENTS = tuple(sorted({evt for evt, _ in LEGAL}))
TERMINAL_STATES = frozenset({State.ACCEPTED, State.REJECTED, State.EXPIRED, State.VOIDED})
APPROVER_ROLES = ("ZG", "CW", "GL")


@dataclass(frozen=True)
class Thresholds:
    """档位阈值：由客户配置注入的分数（Decimal）。测试使用合成配置，非客户真实数值。"""

    tier_a_max: Decimal
    tier_b_max: Decimal

    def __post_init__(self) -> None:
        if self.tier_a_max <= 0 or self.tier_b_max <= 0:
            raise ValueError("阈值必须为正数配置")
        if self.tier_a_max >= self.tier_b_max:
            raise ValueError("档位 A 阈值必须小于档位 B 阈值")


@dataclass(frozen=True)
class QuoteRequest:
    """一次报价参数。金额均为「分」整数；折扣幅度为派生值。"""

    list_amount_cents: int
    requested_amount_cents: int
    rent_free: bool = False
    payment_term_change: bool = False
    clause_change: bool = False
    plan_id: str = ""
    room_id: str = ""

    def __post_init__(self) -> None:
        if self.list_amount_cents <= 0:
            raise ValueError("标价必须为正整数分")
        if self.requested_amount_cents < 0:
            raise ValueError("报价不得为负")
        if self.requested_amount_cents > self.list_amount_cents:
            raise ValueError("报价不得高于标价，超出标价须走加价审批分支")

    @property
    def discount_ratio(self) -> Decimal:
        diff = self.list_amount_cents - self.requested_amount_cents
        return (Decimal(diff) / Decimal(self.list_amount_cents)).quantize(Decimal("0.000001"))

    @property
    def has_escalation_flag(self) -> bool:
        return self.rent_free or self.payment_term_change or self.clause_change


def tier_for(request: QuoteRequest, thresholds: Thresholds) -> str:
    """档位判定：任一特殊条件命中即 C；否则折扣幅度 <= TH-A 为 A，(TH-A, TH-B] 为 B，超过 TH-B 为 C。"""
    if request.has_escalation_flag:
        return "C"
    ratio = request.discount_ratio
    if ratio <= thresholds.tier_a_max:
        return "A"
    if ratio <= thresholds.tier_b_max:
        return "B"
    return "C"


def tier_chain(tier: str) -> tuple[str, ...]:
    chains = {"A": ("ZG",), "B": ("ZG", "CW"), "C": ("ZG", "CW", "GL")}
    try:
        return chains[tier]
    except KeyError as exc:
        raise ValueError(f"未知档位：{tier}") from exc


@dataclass(frozen=True)
class SlaPolicy:
    reminder_hours: int = 24
    escalate_hours: int = 48

    def __post_init__(self) -> None:
        if not 0 < self.reminder_hours < self.escalate_hours:
            raise ValueError("必须满足 0 < 提醒时限 < 抄送时限")


@dataclass
class VersionRecord:
    number: int
    state: State
    created_at: datetime
    void_reason: str | None = None


@dataclass
class QuoteMachine:
    """单个报价单（含版本链）的状态机。"""

    quote_id: str
    thresholds: Thresholds
    validity: timedelta
    sla: SlaPolicy = field(default_factory=SlaPolicy)
    clock: object = field(default=datetime.now)

    state: State = State.DRAFT
    request: QuoteRequest | None = None
    tier: str | None = None
    chain: tuple[str, ...] = ()
    completed: list[str] = field(default_factory=list)
    history: list[tuple[str, State, State, datetime]] = field(default_factory=list)
    versions: list[VersionRecord] = field(default_factory=list)
    approval_started_at: datetime | None = None
    sla_fired: set[str] = field(default_factory=set)
    sent_at: datetime | None = None
    expires_at: datetime | None = None
    current_approver: str | None = None
    approver_notes: list[tuple[str, str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._begin_version()

    # --- 时钟与版本 -----------------------------------------------------
    def _now(self) -> datetime:
        return self.clock() if callable(self.clock) else datetime.now()

    def _begin_version(self) -> None:
        self.versions.append(VersionRecord(number=len(self.versions) + 1, state=self.state, created_at=self._now()))

    @property
    def version(self) -> int:
        return len(self.versions)

    def new_version(self, reason: str) -> int:
        """派生新版本：旧版本置为已作废（保留可查），新版本回到草稿。"""
        if not self.versions:
            raise RuntimeError("版本链为空")
        self.versions[-1].state = State.VOIDED
        self.versions[-1].void_reason = reason
        self.state = State.DRAFT
        self._begin_version()
        self.tier = None
        self.chain = ()
        self.completed = []
        self.current_approver = None
        self.approval_started_at = None
        self.sla_fired.clear()
        self.sent_at = None
        self.expires_at = None
        return self.version

    # --- 迁移 -----------------------------------------------------------
    def fire(self, event: str, actor: str | None = None, **payload) -> State:
        src = self.state
        if src in TERMINAL_STATES:
            raise IllegalTransition(src, event, "终态不再接受任何事件")
        target = LEGAL.get((event, src))
        if target is None:
            raise IllegalTransition(src, event)
        self._require_actor(actor, event, src)
        handler = getattr(self, f"_on_{event}", None)
        if handler is not None:
            handler(**payload)
        self.history.append((event, src, target, self._now()))
        self.state = target
        if self.versions:
            self.versions[-1].state = target
        return self.state

    def _require_actor(self, actor: str | None, event: str, src: State) -> None:
        if event in {"approve", "approve_final", "return_for_revision", "reject"}:
            if actor not in APPROVER_ROLES:
                raise AuthorizationError(f"事件 {event} 只能由审批岗位执行，收到 {actor!r}")
            if self.current_approver != actor:
                raise AuthorizationError(
                    f"当前待办岗位为 {self.current_approver!r}，{actor!r} 无权审批（不得跳级或越权）"
                )
            return
        if event == "void":
            allowed = ("ZS",) if src in (State.DRAFT, State.PENDING_APPROVAL, State.RETURNED) else ("ZG",)
            if actor not in allowed:
                raise AuthorizationError(f"状态 {src.label} 的作废只能由 {allowed} 执行，收到 {actor!r}")

    # --- 各事件的前置条件 -----------------------------------------------
    def _on_submit_approval(self, application_reason: str = "", customer_background: str = "", competition: str = "") -> None:
        missing = [
            name
            for name, value in (
                ("申请理由", application_reason),
                ("客户背景", customer_background),
                ("竞争情况", competition),
            )
            if not str(value).strip()
        ]
        if missing:
            raise GuardFailed(f"审批申请必填项缺失：{', '.join(missing)}")

    def _on_conclude_no_approval(self) -> None:
        if self.request is None:
            raise GuardFailed("缺少报价请求")
        if self.request.has_escalation_flag:
            raise GuardFailed("涉及免租期/付款方式变更/条款修改，必须走审批，不能免审直通")
        if self.request.requested_amount_cents != self.request.list_amount_cents:
            raise GuardFailed("存在折扣（哪怕低于最低授权档），必须走审批，不能免审直通")

    def _on_route(self) -> None:
        if self.request is None:
            raise GuardFailed("缺少报价请求")
        self.tier = tier_for(self.request, self.thresholds)
        self.chain = tier_chain(self.tier)
        self.completed = []
        self.current_approver = self.chain[0]
        self.approval_started_at = self._now()
        self.sla_fired.clear()

    def _on_approve(self) -> None:
        if len(self.completed) + 1 >= len(self.chain):
            raise GuardFailed("已是审批链末级，应使用 approve_final（不得跳级收口）")
        self.completed.append(self.current_approver or "")
        self.current_approver = self.chain[len(self.completed)]
        self.approval_started_at = self._now()
        self.sla_fired.clear()

    def _on_approve_final(self) -> None:
        if len(self.completed) + 1 < len(self.chain):
            raise GuardFailed("审批链仍有下一级，不能跳过（档位 B/C 必须逐级）")
        self.completed.append(self.current_approver or "")
        self.current_approver = None

    def _on_return_for_revision(self, reason: str = "") -> None:
        if not reason.strip():
            raise GuardFailed("退回修改必须写明修改要求")

    def _on_reject(self, reason: str = "") -> None:
        if not reason.strip():
            raise GuardFailed("驳回必须写明原因")

    def _on_resubmit(self) -> None:
        self.new_version(reason="退回修改后重新提交")

    def _on_send(self) -> None:
        self.sent_at = self._now()
        self.expires_at = self.sent_at + self.validity

    def _on_expire(self) -> None:
        if self.expires_at is None or self._now() < self.expires_at:
            raise GuardFailed("未到有效期，不能置为已过期")

    def _on_customer_accept(self) -> None:
        if self.expires_at is None or self._now() > self.expires_at:
            raise GuardFailed("已过有效期，客户不能再接受")

    def _on_customer_counter(self) -> None:
        pass

    def _on_customer_reject(self) -> None:
        pass

    def _on_void(self, reason: str = "") -> None:
        if not reason.strip():
            raise GuardFailed("作废必须写明原因")
        if self.versions:
            self.versions[-1].void_reason = reason

    # --- 审批便捷入口 ---------------------------------------------------
    def approve(self, actor: str, comment: str) -> State:
        if not str(comment).strip():
            raise GuardFailed("同意必须留下审批意见")
        self.approver_notes.append((actor, "同意", comment))
        if len(self.completed) + 1 >= len(self.chain):
            return self.fire("approve_final", actor)
        return self.fire("approve", actor)

    def return_for_revision(self, actor: str, reason: str) -> State:
        self.approver_notes.append((actor, "退回修改", reason))
        return self.fire("return_for_revision", actor, reason=reason)

    def reject(self, actor: str, reason: str) -> State:
        self.approver_notes.append((actor, "驳回", reason))
        return self.fire("reject", actor, reason=reason)

    # --- 超时 -----------------------------------------------------------
    def sla_actions(self, now: datetime | None = None) -> list[str]:
        """返回本时刻应触发的升级动作；同一级只触发一次（幂等）。"""
        if self.state is not State.IN_APPROVAL or self.approval_started_at is None:
            return []
        now = now or self._now()
        elapsed = now - self.approval_started_at
        actions: list[str] = []
        if elapsed >= timedelta(hours=self.sla.reminder_hours) and "reminder" not in self.sla_fired:
            self.sla_fired.add("reminder")
            actions.append("reminder")
        if elapsed >= timedelta(hours=self.sla.escalate_hours) and "escalation" not in self.sla_fired:
            self.sla_fired.add("escalation")
            actions.append("escalation")
        return actions

    def reachable_states(self) -> set[State]:
        return {dst for (_, src), dst in LEGAL.items() if src is self.state}


def load_model_states(path: str | None = None) -> list[tuple[str, str, bool]]:
    """从 YAML 读取 (code, name, terminal)，供测试比对代码与模型是否漂移。"""
    with open(path or MODEL_PATH, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return [(s["code"], s["name"], bool(s["terminal"])) for s in raw["states"]]


def load_model_tiers(path: str | None = None) -> list[tuple[str, tuple[str, ...]]]:
    with open(path or MODEL_PATH, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return [(t["id"], tuple(t["chain"])) for t in raw["routing"]["tiers"]]
