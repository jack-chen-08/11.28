# 验收对照表 —— 工单 #1953【S6-ACAD-024】会员空间平台 · 小程序训练营申请提交接口与完整度校验

验收项按工单 `acceptance_criteria` **逐字照抄**。证据文件由 `make evidence` 生成，均为真实执行输出。

## 一、四条验收项

| # | 验收项（原文） | 实现位置 | 验证方法 | 证据 |
|:--|:--|:--|:--|:--|
| 1 | 缺 1 道必填题时提交返回 422，且返回的 completeness < 100（测试通过） | `app/services/academy.py::validate_answers` / `completeness`，`app/routers/academy_applications.py::submit` | `pytest tests/test_academy_applications.py::test_acceptance_1_missing_one_required_returns_422`；冒烟第 3 行 | `docs/evidence/pytest.txt`、`docs/evidence/smoke.txt` |
| 2 | 上传 exe 附件或第 6 个附件被拒绝（测试通过） | `app/services/academy.py::validate_attachments`（扩展名白名单、个数 ≤5、单个 ≤20MB） | `pytest ...::test_acceptance_2_exe_attachment_rejected`、`::test_acceptance_2_sixth_attachment_rejected`；冒烟第 4、5 行 | 同上 |
| 3 | interview 状态下撤回返回 409（测试通过） | `app/services/academy.py::WITHDRAWABLE` 状态机 + `app/routers/academy_applications.py::withdraw` | `pytest ...::test_acceptance_3_withdraw_in_interview_returns_409`；冒烟第 9 行 | 同上 |
| 4 | 提交成功后课程运营的待办中出现一条新记录（测试断言） | `app/routers/academy_applications.py::submit` 事务内写入 `ops_todos` | `pytest ...::test_submit_success_creates_todo_and_lead`；冒烟第 7 行 | 同上 |

## 二、本单范围（五条接口）

| 方法 | 路径 | 说明 | 测试 |
|:--|:--|:--|:--|
| GET | `/api/mini/academy/sessions/{sid}/applications/template` | 取申请表模板与附件规则 | `test_template_payload_has_rules`、`test_template_requires_login` |
| PUT | `/api/mini/academy/sessions/{sid}/applications/draft` | 保存草稿，可多次覆盖 | `test_draft_can_be_overwritten`、`test_mine_reports_draft_state` |
| POST | `/api/mini/academy/sessions/{sid}/applications/submit` | 校验后提交，状态转 submitted | `test_submit_uses_saved_draft`、`test_duplicate_submit_conflicts` |
| POST | `/api/mini/academy/sessions/{sid}/applications/{aid}/withdraw` | 仅 submitted / screening 可撤回 | `test_withdraw_allowed_in_submitted_and_screening`、`test_withdraw_from_draft_conflicts` |
| GET | `/api/mini/academy/sessions/{sid}/applications/mine` | 本人该课期申请状态 | `test_mine_reports_draft_state`、`test_other_users_application_is_isolated` |

## 三、工单另外写明的硬性规则（均有用例）

| 规则（原文要点） | 实现 | 用例 |
|:--|:--|:--|
| 必填题必须作答；文本不超 `max_length`；单选/多选值必须在 `options` 内 | 模板驱动校验，错误逐条返回 `field/index/code/message` | `test_text_over_max_length_rejected`、`test_choice_value_outside_options_rejected`、`test_multi_choice_value_outside_options_rejected`、`test_validate_answers_reports_unknown_question` |
| 附件 ≤5 个，每个 ≤20MB，只允许 pdf、jpg、png、pptx | 扩展名大小写归一后比对白名单；`size` 以字节计 | `test_attachment_over_20mb_rejected`、`test_five_attachments_at_limit_pass`、`test_attachment_rules_boundaries` |
| completeness = 已答必填题数 ÷ 必填题总数 × 100（取整），提交要求等于 100 | 向下取整（`math.floor`），缺 1 题永不为 100 | `test_completeness_counts_only_required_questions`、`test_completeness_rounds_down_never_to_100_with_a_gap`、`test_completeness_is_100_when_no_required_questions` |
| 超过报名截止时间提交返回 409 | `DEADLINE_PASSED`，naive/aware 时间统一按 UTC 比较 | `test_submit_after_deadline_returns_409`、`test_deadline_comparison_handles_naive_datetime` |
| 非会员需先完成手机号授权登录 | `app/deps.py` 取当前用户；未授权手机号 → 403 `PHONE_AUTH_REQUIRED` | `test_non_member_without_phone_is_rejected` |
| 提交后由线索同步消费者写入招商线索 | `app/services/lead_sync.py`，落 `lead_sync_records`；下游失败降级 `pending` 不阻断提交 | `test_submit_success_creates_todo_and_lead` |
| 提交成功后状态为 submitted，并生成一条站内待办「新的训练营申请」 | 同事务写入 `ops_todos`，`assignee_role` 取课期运营角色 | `test_submit_success_creates_todo_and_lead` |

## 四、交付物对照

| 工单要求 | 交付位置 | 状态 |
|:--|:--|:--|
| 接口代码 | `app/routers/academy_applications.py`、`app/services/academy.py`、`app/models/academy.py` | 已完成 |
| 模板校验函数 | `app/services/academy.py`（`validate_answers` / `validate_attachments` / `completeness`） | 已完成 |
| 接口测试 | `tests/`（34 条，含 4 条验收项专测） | 34 passed，连跑 5 次 |
| README（运行与测试方法） | `README.md`（含实测输出、字段表、对接点、边界） | 已完成 |
| 数据库迁移 | `alembic/versions/0001_academy_v1.py` | `migrate` + `check_schema` 通过 |

## 五、复现命令

```bash
make check     # 34 passed
make smoke     # 真起 uvicorn，10 项 PASS / FAILED=0
make evidence  # 重生成 docs/evidence/{pytest,smoke,schema}.txt
```

另已做**干净克隆复跑**：从远程仓库 `--depth 1` 重新 clone 到空目录后执行 `pytest -q`，同样 `34 passed`（2026-11-28），
说明仓库内提交的文件自足，不依赖本机未提交的文件。

> 说明：`docker compose` 栈已实测通过（真实 PostgreSQL 16）：镜像构建成功、`alembic upgrade head` 在容器内执行、
> 打容器跑全量冒烟 10 项 PASS / FAILED=0、`check_schema` 对 PG16 逐列比对通过、数据落库计数 apps=1/todos=1/leads=1。
> 原始输出见 `docs/evidence/docker.txt`。容器化非本单验收项，属额外加固。
