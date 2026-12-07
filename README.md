# 会员空间平台 · 报价审批流程泳道图（S1-BP-009）

标准报价、折扣申请与多级审批的完整流程泳道图，含状态枚举与审批路由规则。
本仓库是唯一事实源 + 自动渲染 + 自动校验的组合：**改模型即改图**，图和表不允许手工编辑。

## 交付物

| 交付物 | 路径 | 说明 |
| --- | --- | --- |
| 泳道图 PNG | `docs/quote_approval_swimlane.png` | 150 dpi 位图，用于文档与评审 |
| 泳道图 PDF | `docs/quote_approval_swimlane.pdf` | 矢量 PDF，可缩放打印 |
| 泳道图 drawio | `docs/quote_approval_swimlane.drawio` | 可在 drawio 中继续编辑（6 泳道 + 2 菱形网关 + 全部连线） |
| 泳道图 mermaid | `docs/quote_approval_swimlane.mmd` | 纯文本流程图，便于 code review 与 diff |
| 表格（Excel） | `docs/quote_approval_tables.xlsx` | 五张表：步骤说明 / 状态枚举 / 状态流转 / 审批路由 / 超时与版本规则 |
| 表格（Markdown） | `docs/*_table.md` | 与 Excel 同源的文本版，便于在仓库内检索 |
| 结构化模型 | `model/quote_approval.yaml` | 角色-节点-条件-时限的唯一事实源 |
| 校验报告 | `evidence/validation.txt`、`evidence/validation.json` | 55 项结构与合规检查的逐项结果 |

## 目录结构

```
model/quote_approval.yaml   角色（泳道）、节点、连线、状态、流转、档位、版本规则、业务规则
src/model.py                模型加载与只读视图（lane/node/edge/state/transition/tier）
src/layout.py               网格几何与逐条连线的正交折线路径
src/quote_sm.py             报价单状态机（10 状态 / 17 条合法迁移 / 档位判定 / SLA / 版本链）
src/render_figure.py        matplotlib 渲染 PNG 与矢量 PDF
src/render_drawio.py        生成 drawio（mxGraph）XML
src/render_mermaid.py       生成 mermaid 源码
src/render_tables.py        生成 Excel 与 Markdown 表
src/validate.py             AC1–AC4 结构校验 + 数值扫描，输出 evidence/validation.*
src/build_all.py            一键构建全部产物
tests/                      pytest：状态机、渲染产物、验收标准、材料合规
tools/run_evidence.py       一键重跑全部证据（构建 + 测试 + 产物清单，写 evidence/*.log）
docs/                       交付产物（渲染生成，勿手工改）
evidence/                   构建与校验证据（命令输出留档）
```

## 运行环境

- Python 3.11（在 3.11.9 上实测通过）
- 依赖：`matplotlib`、`openpyxl`、`PyYAML`、`Pillow`、`pytest`（见 `requirements.txt`）
- 中文字体：脚本自动从「Microsoft YaHei / SimHei / DengXian / SimSun」中挑选可用字体；
  若目标机器上一个都没有，图上的中文会退化为方框，此时安装任一中文字体即可。
- 不依赖 drawio CLI、graphviz、cairo 等任何外部二进制。

## 安装与构建

```bash
python -m pip install -r requirements.txt
python -m src.build_all
```

预期输出（节选）：

```
cjk_font=Microsoft YaHei
model: lanes=6 nodes=25 edges=30 states=10 transitions=17 tiers=3
layout: 41.45 x 16.45 单位 / 3233 x 1283 px @150dpi
drawio: quote_approval_swimlane.drawio 26652 B
validate: 55 checks, 0 failed, all_passed=True
```

## 测试

```bash
python -m pytest tests -q
```

测试分四组：

- `tests/test_state_machine.py`：10 状态与 17 条合法迁移、非法迁移、终态不可再迁、
  档位边界（含边界值取整）、逐级收口与跳级拦截、SLA 24h/48h 幂等、版本单调递增。
- `tests/test_renderers.py`：直接解析 drawio XML、mermaid 源码、Excel 工作表、PNG/PDF 字节头，
  拦住「模型改了但产物没重建」。
- `tests/test_acceptance.py`：AC1–AC4 全部检查项断言。
- `tests/test_materials.py`：材料里不得出现具体价格/折扣数值，也不得出现密钥、本机地址。

### 关于合成配置

状态机测试通过 `tests/fixtures/synthetic_config.yaml` 注入档位阈值与时限。
其中数值（`tier_a_max`、`tier_b_max`、`validity_days`）是**测试用的合成值**，
与客户真实阈值无关，仅用于验证「边界值落在哪个档位」的判定逻辑。
生产环境由客户配置注入，代码与图中都不出现任何具体金额或折扣数值。

## 阈值与符号约定

图中与表里的金额类判定一律使用符号标记，不写具体数值：

| 符号 | 含义 | 出现位置 |
| --- | --- | --- |
| `{{TH-A}}` | 档位 A 的折扣幅度上限（超过即升档） | 档位 A/B 判定表达式、路由表 |
| `{{TH-B}}` | 档位 B 的折扣幅度上限（超过即升到 C） | 档位 B/C 判定表达式、路由表 |
| `{{QUOTE_VALIDITY_DAYS}}` | 报价单有效期天数 | 有效性规则、生成 PDF 步骤 |

金额一律以「分」为整数存储（`amount_storage`），不使用浮点，不做四舍五入到角分以外的处理。

## 泳道与角色

| 泳道 | 岗位 | 职责 |
| --- | --- | --- |
| 潜在客户 / 会员企业 | 客户 | 签收报价、响应（接受 / 还价 / 拒绝） |
| 招商 | 招商 | 发起报价、选房与会员计划、提交审批申请、按退回意见修改、接收退回线索池的线索并再跟进 |
| 招商主管 | 招商主管 | 第一级审批（档位 A 的唯一审批人） |
| 财务 | 财务 | 维护价目表、第二级审批（档位 B/C） |
| 管理层 | 管理层 | 第三级审批（档位 C） |
| 会员空间平台 | 平台服务 | 标准报价计算、档位路由、超时监控、生成 PDF、版本管理 |

## 两个排他网关

1. **① 是否需审批**：只要涉及折扣、免租期、付款方式变更、合同条款修改中的任一项，就走审批；
   全都不涉及才免审直通（直接出单）。注意：**折扣再小也要审批**，只是档位低、审批级数少。
2. **② 审批结果**：同意（矩阵完成 → 生成 PDF）/ 同意（还有下一级 → 转下一审批人）/
   退回修改（回招商改稿，派生新版本）/ 驳回（终止，回线索流程）。

## 审批档位

| 档位 | 判定 | 审批链 |
| --- | --- | --- |
| A | 折扣幅度 ≤ `{{TH-A}}`，且不涉及免租期、付款方式变更、条款修改 | 招商主管 |
| B | `{{TH-A}}` < 折扣幅度 ≤ `{{TH-B}}`，且不涉及上述三项 | 招商主管 → 财务 |
| C | 折扣幅度 > `{{TH-B}}`，或涉及免租期 / 付款方式变更 / 条款修改（任一命中） | 招商主管 → 财务 → 管理层 |

不得跳级：档位 B/C 必须按顺序逐级同意，最后一级用「收口」动作结案。
超时规则：同一级超过 24 小时未处理，提醒当前审批人；超过 48 小时，抄送其上级。
每级只升级一次，升级不改变审批顺序。

## 报价单状态（10 个）

草稿 → 待审批 → 审批中 →（已通过 / 已退回 / 已驳回）→ 已发送 →（已接受 / 已过期），
另有任意可作废阶段落到已作废。终态：已驳回、已接受、已过期、已作废，终态不再接受任何事件。

客户响应的三种去向（图上出自 N18「客户响应」）：

| 客户响应 | 图上去向 | 结果 |
| --- | --- | --- |
| 接受 | E23 → N19「已接受 → 进入签约」 | 生成签约任务，报价单归档 |
| 还价 | E26 → N16 改稿 → N17「新版本 v(n+1)」→ N06 重新提交审批 | 旧版本作废保留，新版本重走档位路由 |
| 拒绝 | E24 → N20「已作废（保留可查）」→ E30「回线索流程」→ N35「回线索流程（线索置为可再跟进）」 | 报价单作废留档，线索回到招商线索池置为可再跟进（拒绝原因与时间留痕） |

拒绝与审批驳回（E16 → N14「已驳回 → 回线索」）是同一口径：都终止本报价并回到线索流程，只是触发角色不同。
客户拒绝这一支在图上是一条**真实出边**而不是只写在文字里：N20 由终止节点改为「已作废（保留可查）」中间节点，
经 E30 指向招商泳道的终止节点 N35，画面上能一路跟到线索池。

逐条触发条件与操作岗位见 `docs/state_table.md`、`docs/transition_table.md`。

## 版本规则

- 每次修改（退回改稿、客户还价）都派生新版本 v(n+1)，版本号单调递增且不复用；
- 旧版本置为「已作废」但保留可查，不得物理删除；
- 重新提交后从待审批开始，重新走档位路由；
- 报价单编号 + 版本号唯一，PDF 文件名携带版本号；
- 报价单必须带有效期，到期未响应置为已过期。

## 复现证据

```bash
python tools/run_evidence.py
```

一条命令依次跑构建、全部测试、产物清单，把日志写回 `evidence/`：
`build_all.log`（构建输出）、`validation.txt` / `validation.json`（55 项检查）、
`pytest.log`（测试全量输出）、`render_smoke.log`（产物清单、字节数与模型规模）。
退出码为 0 表示构建校验与测试全部通过。

`docs/transition_table.md` 表尾另有一条注：客户拒绝终止的是报价单状态，
随后 N20 → N35 的线索交回属于单据状态之外的流转，因此状态表只到「已作废」，
而流程图与步骤说明表里能看到这条真实出边。
