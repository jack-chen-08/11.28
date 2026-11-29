# 训练营申请提交接口（S6-ACAD-024）

会员空间平台 · 学院 v1 —— 小程序训练营申请的模板、草稿、提交、撤回、本人状态查询。
FastAPI + SQLAlchemy 2 + Alembic，PostgreSQL 16 为目标库。**单元/接口测试默认连真 PostgreSQL 16**（`TEST_DATABASE_URL`，表由 alembic 迁移建出，`AUTO_CREATE=0`）；没有 docker 的机器才退回临时 SQLite 做快速自检。

> 交付范围严格限定工单《本单范围》的五条接口与模板校验；会员小程序本体（S3-MINI）、
> 招商线索模块、运营工作台均按「接口桩 / mock」处理，对接点见第六节。

## 一、五分钟跑起来

```bash
python3.11 -m venv .venv && . .venv/bin/activate   # 已带 .venv 可直接跳过
pip install -r requirements.txt

make check        # 单元 + 接口测试（34 passed）
make smoke        # 真起 uvicorn 跑一遍全部验收项（10 项 PASS）
make dev          # http://127.0.0.1:8019/docs 交互式文档
```

`make check` 实测输出（2026-11-28，Python 3.14 环境，连跑 5 次均 34 passed）：

```
34 passed, 1 warning in 0.88s
```

`make smoke` 实测（真实进程 + 真实 HTTP，非 TestClient）：

```
PASS  服务已启动 /healthz
PASS  验收项1 缺 1 道必填题 → 422 且 completeness<100   [status=422 completeness=80]
PASS  验收项2 exe 附件 → 422
PASS  验收项2 第 6 个附件 → 422
PASS  正常提交 → 201 submitted
PASS  验收项4 课程运营待办出现一条「新的训练营申请」   [total=1]
PASS  提交后线索同步消费者写入招商线索
PASS  验收项3 interview 状态撤回 → 409   [status=409]
PASS  超过报名截止时间提交 → 409   [status=409]
FAILED=0
```

## 二、接口清单

前缀：`/api/mini/academy/sessions/{sid}/applications`，`sid` 同时接受课期 UUID 与课期编码。
全部接口需要小程序会话：请求头 `Authorization`，值为「Bearer」+会话令牌；本地桩令牌形如 `mini_<user_id>`。


| 方法 | 路径 | 说明 | 成功 |
|:--|:--|:--|:--|
| GET | `/template` | 申请表模板、截止时间、附件规则、我的当前状态 | 200 |
| PUT | `/draft` | 保存草稿，可多次覆盖（覆盖式写入） | 200 |
| POST | `/submit` | 提交；模板校验 + 完整度必须 100 | 201 |
| POST | `/{aid}/withdraw` | 撤回，仅 `submitted` / `screening` | 200 |
| GET | `/mine` | 本人在该课期的申请状态 | 200 |

请求体（草稿/提交相同）：

```json
{
  "answers": {"q_name": "张三", "q_role": "founder", "q_interests": ["supply", "talent"]},
  "attachments": [{"filename": "plan.pdf", "size": 102400, "content_type": "application/pdf"}]
}
```

`attachments` 只传元数据（文件名/字节数/MIME）。二进制由 S3-MINI 直传对象存储后回填，
本服务负责个数、类型、大小与归属校验 —— 见第六节对接点。

错误响应统一 `{"code", "message", "detail"}`：

| 场景 | HTTP | code |
|:--|:--|:--|
| 未登录 / 会话失效 | 401 | `UNAUTHORIZED` |
| 非会员未完成手机号授权 | 403 | `FORBIDDEN`（`detail.reason=PHONE_AUTH_REQUIRED`） |
| 课期不存在 | 404 | `NOT_FOUND` |
| 过报名截止提交、重复提交、状态不允许撤回 | 409 | `CONFLICT` |
| 模板校验不通过（含完整度 < 100） | 422 | `VALIDATION_FAILED`（`detail.completeness`、`detail.errors[]`） |

## 三、校验规则（工单原文 → 实现）

| 规则 | 实现 | 错误码 |
|:--|:--|:--|
| 必填题必须作答 | `services/academy.validate_answers` | `REQUIRED_MISSING` |
| 文本不超过 `max_length` | 同上 | `MAX_LENGTH_EXCEEDED` |
| 单选/多选值必须在 options 内 | 同上 | `INVALID_OPTION` |
| 附件 ≤5 个 | `validate_attachments` | `TOO_MANY_ATTACHMENTS` |
| 每个 ≤20MB | 同上（`MAX_ATTACHMENT_BYTES`） | `FILE_TOO_LARGE` |
| 只允许 pdf/jpg/png/pptx | 同上，扩展名不区分大小写 | `UNSUPPORTED_FILE_TYPE` |
| completeness = 已答必填 ÷ 必填总数 × 100（取整） | `compute_completeness`，**向下取整** | — |
| 提交要求 completeness == 100 | `routers/academy_applications.submit` | 422 |
| 过报名截止时间提交 → 409 | `services/academy.is_closed` | `CONFLICT` |
| 非会员先完成手机号授权登录 | `deps.current_user`（无 phone → 403） | `FORBIDDEN` |
| 提交成功 → 状态 submitted + 运营待办 + 线索同步 | `submit` 内三步同事务 | — |

状态机：`draft → submitted → screening → interview → accepted / rejected`，任意可撤回状态 → `withdrawn`，
`withdrawn` 可重新起草再提交。`interview` 及以后撤回一律 409。

## 四、验收项对照

| # | 验收项（工单原文） | 实现 | 测试 |
|:--|:--|:--|:--|
| 1 | 缺 1 道必填题时提交返回 422，且返回的 completeness < 100 | `submit` → `raise_validation`，body 带 `detail.completeness` | `tests/test_academy_applications.py::test_acceptance_1_missing_one_required_returns_422` |
| 2 | 上传 exe 附件或第 6 个附件被拒绝 | `validate_attachments` | `::test_acceptance_2_exe_attachment_rejected`、`::test_acceptance_2_sixth_attachment_rejected` |
| 3 | interview 状态下撤回返回 409 | `withdraw` 状态白名单 | `::test_acceptance_3_withdraw_in_interview_returns_409` |
| 4 | 提交成功后课程运营的待办中出现一条新记录 | `submit` 写 `ops_todos`，`GET /api/ops/todos` 回读 | `::test_submit_success_creates_todo_and_lead` |

证据文件：`docs/evidence/pytest.txt`、`docs/evidence/smoke.txt`、`docs/evidence/schema.txt`。

## 五、数据模型与迁移

5 张表：`academy_sessions`（课期+模板）、`academy_applications`（申请，含 answers/attachments JSON）、
`ops_todos`（运营待办）、`lead_sync_records`（线索同步记录）、`mini_users`（小程序用户桩，真实归属 S3-MINI）。
统一字段 `id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）。

```bash
export DATABASE_URL='postgresql+psycopg://app:app@localhost:5432/app'
alembic upgrade head          # 迁移
python tools/check_schema.py  # 迁移结果与 ORM 模型逐列比对（防两张皮）
```

`tools/check_schema.py` 实测：`SCHEMA OK: 5 tables, columns/nullable 与 ORM 模型一致`。
`AUTO_CREATE=0` 时应用不会自动建表，必须走迁移。**测试也走这条路**：`tests/conftest.py` 先把库清空，
只执行 `alembic upgrade head` 建表，再跑用例（不调用 `Base.metadata.create_all`），
因此四条验收标准是在交付的迁移链（`0001_academy_v1` → `0002_soft_delete_ops_lead`）建出的 schema 上通过的。
真实 PostgreSQL 16 上的原始输出见 `docs/evidence/pytest_pg16.txt`、`smoke_pg16.txt`、`schema_pg16.txt`、`alembic_pg16.txt`、`pg16_version.txt`。

## 六、对接点与桩（MOCK_MODE）

| 对接点 | 当前实现 | 上线动作 |
|:--|:--|:--|
| S3-MINI 会员小程序会话 | `deps.current_user` 接受 `mini_<user_id>` 令牌 + 本地 `mini_users` 表 | `MOCK_MODE=0` 后改为调用 S3-MINI 会话校验接口；手机号授权状态由 S3-MINI 回传 |
| 附件二进制 | 只存元数据，校验个数/类型/大小 | 前端直传对象存储，后端校验元数据与实际对象大小一致（`STORAGE_ENDPOINT`） |
| 招商线索写入 | `services/lead_sync` 写 `lead_sync_records`，消费端轮询；失败降级 `pending` 不阻断提交 | 配 `LEAD_SYNC_URL` 直接 POST 线索服务并回填外部单号 |
| 课程运营待办 | 写本服务 `ops_todos` | 换成工作台待办服务的同一写入接口（字段已对齐 kind/title/ref/assignee_role） |
| 运营侧回读 `/api/ops/*` | MOCK_MODE 下开放只读 | 接入工作台 JWT + 角色校验；生产建议网关层限制来源 |

`/api/dev/*` 仅在 `MOCK_MODE=1` 挂载（建课期、建用户、推进状态），生产环境 `MOCK_MODE=0` 后 404。

## 七、配置项

| 变量 | 默认 | 说明 |
|:--|:--|:--|
| `DATABASE_URL` | `postgresql+psycopg://app:app@localhost:5432/app` | 目标库 |
| `REDIS_URL` | `redis://localhost:6379/0` | 预留（幂等/缓存），本单未强依赖 |
| `MOCK_MODE` | `1` | 1=桩（本地令牌、开发接口挂载）；0=真实对接 |
| `AUTO_CREATE` | `0` | 一律走 alembic 迁移建表；测试同样置 0（遗留脚本里显式置 1 才会 `create_all`） |
| `MAX_ATTACHMENTS` | `5` | 附件个数上限 |
| `MAX_ATTACHMENT_BYTES` | `20971520` | 单个附件上限（20MB） |
| `ALLOWED_ATTACHMENT_EXT` | `pdf,jpg,png,pptx` | 允许扩展名 |
| `LEAD_SYNC_URL` | 空 | 线索服务地址，空=本地落表 |
| `COURSE_OPERATOR_ROLE` | `course_operator` | 待办接收角色默认值 |

密钥/连接串只从环境变量读取，仓库内无任何凭据；测试数据全为虚构。

## 八、容器化（可选）

```bash
docker compose up --build   # postgres:16 + redis:7 + 本服务（自动 alembic upgrade head）
```

**容器栈已实测**（2026-11-28，真实 PostgreSQL 16，非模拟）：

```
镜像构建        Successfully tagged order-1953-api:latest
compose ps      1953-api-1 Up / 1953-db-1 Up (healthy) / 1953-redis-1 Up
api 启动日志    alembic ... Running upgrade -> 0001_academy_v1
                Uvicorn running on http://0.0.0.0:8000
GET /healthz    200 {"status":"ok","app":"order-1953","model":"mock"}
冒烟（打容器）  10 项 PASS / FAILED=0（四条验收项全过）
结构比对        SCHEMA OK: 5 tables（对 PG16 实例逐列比对，非 SQLite）
落库计数        applications=1  todos=1  leads=1
```

完整原始输出见 `docs/evidence/docker.txt`。实测时本机 8000 端口被占用，用临时 override 文件把端口改成 8011:8000；
仓库内的 `Dockerfile` / `docker-compose.yml` / 服务代码未因此改动。`docker.io` 直连在本机超时，实测时经可达镜像源拉取并本地打 tag，
`FROM python:3.11-slim` 与 `image: postgres:16 / redis:7` 字样保持原样。

## 九、真 PostgreSQL 16 上的验证（2026-11-29 返工）

返工要求：验证层必须与《统一技术约定》一致 —— 真库 + 迁移建表。落法是改测试夹具，不改业务代码。

```bash
export TEST_DATABASE_URL='postgresql+psycopg://app:app@127.0.0.1:15432/app'
.venv/bin/python -m alembic upgrade head          # 0002_soft_delete_ops_lead (head)
AUTO_CREATE=0 .venv/bin/python -m pytest -q       # 34 passed
DATABASE_URL="$TEST_DATABASE_URL" AUTO_CREATE=0 PORT=8033 bash tools/smoke.sh   # 10 项 PASS / FAILED=0
DATABASE_URL="$TEST_DATABASE_URL" .venv/bin/python tools/check_schema.py        # SCHEMA OK: 5 tables
```

实测（原始输出逐份存 `docs/evidence/`）：

| 项目 | 结果 | 证据文件 |
|:--|:--|:--|
| 服务端版本 | `PostgreSQL 16.16 (Debian 16.16-1.pgdg12+1) on x86_64-pc-linux-gnu` | `pg16_version.txt` |
| 迁移 | `0002_soft_delete_ops_lead (head)`，`Context impl PostgresqlImpl` | `alembic_pg16.txt` |
| pytest | **34 passed**（含四条 AC 用例），表由迁移建出 | `pytest_pg16.txt` |
| 冒烟（真 uvicorn） | 10 项 PASS / `FAILED=0` | `smoke_pg16.txt` |
| 结构比对 | `SCHEMA OK: 5 tables, columns/nullable 与 ORM 模型一致` | `schema_pg16.txt` |

连接串形态：`postgresql+psycopg://<user>:<password>@<host>:<port>/<db>`（psycopg 3 驱动，非 psycopg2）；
启动方式：`AUTO_CREATE=0` + `alembic upgrade head` 建表后起 `uvicorn app.main:app`，或直接用
`docker compose up`（compose 内服务同样 `AUTO_CREATE=0`，依赖 db 健康后自动迁移）。

复现容器：`docker run -d --name pg1953 -e POSTGRES_USER=app -e POSTGRES_PASSWORD=app -e POSTGRES_DB=app -p 15432:5432 pgvector/pgvector:pg16`。

## 十、边界（本单不做）

- 面试排期、录取/拒绝的运营动作（属学院 v1 其它工单）。
- 附件二进制存储与病毒扫描（属上传网关工单）。
- 小程序前端页面（属 S3-MINI / 学院前端工单）。

## 十、验收对照与证据

四条验收项逐项对照（含原文、实现位置、用例名、证据文件）见 **`docs/ACCEPTANCE.md`**；
原始执行输出见 `docs/evidence/pytest.txt`、`docs/evidence/smoke.txt`、`docs/evidence/schema.txt`、`docs/evidence/docker.txt`。
