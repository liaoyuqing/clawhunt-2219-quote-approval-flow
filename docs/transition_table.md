# 状态流转表

> 由 model/quote_approval.yaml 自动生成，请勿手工编辑。

| 流转ID | 起始状态 | 触发条件 | 目标状态 | 操作岗位 | 图节点 | 守卫标识 |
| --- | --- | --- | --- | --- | --- | --- |
| T01 | 草稿（draft） | 招商提交审批申请且必填项齐全（理由/客户背景/竞争情况） | 待审批（pending_approval） | 招商 | N06 | application_complete |
| T02 | 草稿（draft） | 平台判定无需审批（无折扣、无免租期、无付款方式变更、无条款修改） | 已通过（approved） | 会员空间平台 | N05 | no_approval_required |
| T03 | 草稿（draft） | 招商主动作废（客户取消、信息错误） | 已作废（voided） | 招商 | N05 | no_inflight_approval |
| T04 | 待审批（pending_approval） | 平台完成档位计算并按权限矩阵路由到第一级审批人 | 审批中（in_approval） | 会员空间平台 | N07 | tier_routed |
| T05 | 审批中（in_approval） | 当前审批人同意且矩阵中仍有下一级 | 审批中（in_approval） | 审批人（按档位） | N09 | agree_and_more_levels |
| T06 | 审批中（in_approval） | 末级审批人同意 | 已通过（approved） | 审批人（按档位） | N09 | agree_and_chain_done |
| T07 | 审批中（in_approval） | 任一审批人退回修改并附修改要求 | 已退回（returned） | 审批人（按档位） | N09 | return_with_reason |
| T08 | 审批中（in_approval） | 任一审批人驳回并附驳回原因 | 已驳回（rejected） | 审批人（按档位） | N09 | reject_with_reason |
| T09 | 已退回（returned） | 招商修改后重新提交（同时生成新版本，旧版本置已作废保留） | 待审批（pending_approval） | 招商 | N16 | revision_saved |
| T10 | 已退回（returned） | 招商放弃修改并作废 | 已作废（voided） | 招商 | N16 | abandoned_by_sales |
| T11 | 待审批（pending_approval） | 审批受理前招商撤回 | 已作废（voided） | 招商 | N07 | withdrawn_before_route |
| T12 | 已通过（approved） | 平台生成带版本号与有效期的 PDF 并发送客户 | 已发送（sent） | 会员空间平台 | N12 | pdf_generated |
| T13 | 已通过（approved） | 发送前发现报价错误，招商主管作废 | 已作废（voided） | 招商主管 | N12 | void_before_send |
| T14 | 已发送（sent） | 客户在有效期内接受报价 | 已接受（accepted） | 客户 | N19 | within_validity |
| T15 | 已发送（sent） | 有效期届满且客户未响应 | 已过期（expired） | 会员空间平台 | N21 | validity_elapsed |
| T16 | 已发送（sent） | 客户明确拒绝报价：报价单置已作废（N20），随即经 E30 转入回线索流程节点 N35，线索置为可再跟进 | 已作废（voided） | 客户 | N20 | customer_refused |
| T17 | 已发送（sent） | 客户还价：当前版本作废并派生新版本重新审批 | 已作废（voided） | 客户 | N18 | customer_counters |

> 注：客户拒绝（T16）终止的是报价单本身；随后由图中的 N20 → N35（E30「回线索流程」）把线索交回招商线索池，属于单据状态之外的线索流转，因此不单列状态迁移，只在步骤说明表与流程图中体现。
