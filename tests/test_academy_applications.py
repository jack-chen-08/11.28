"""逐条覆盖工单验收项 + 本单范围内的硬约束。"""
from __future__ import annotations

import pytest

from tests.conftest import _new_session, _new_user


# —————————————————— 鉴权：非会员需先完成手机号授权 ——————————————————
def test_template_requires_login(ctx):
    r = ctx.client.get(f"{ctx.base}/template")
    assert r.status_code == 401
    assert r.json()["code"] == "UNAUTHORIZED"


def test_non_member_without_phone_is_rejected(ctx):
    user = _new_user(ctx.client, phone=None, is_member=False)
    r = ctx.client.get(f"{ctx.base}/template", headers={"Authorization": f"Bearer {user['token']}"})
    assert r.status_code == 403
    assert r.json()["detail"]["reason"] == "PHONE_AUTH_REQUIRED"


def test_template_payload_has_rules(ctx):
    r = ctx.client.get(f"{ctx.base}/template", headers=ctx.headers)
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["session_id"] == ctx.sid
    assert any(q["id"] == "q_name" for q in data["questions"])
    assert data["rules"]["max_attachments"] == 5
    assert data["rules"]["max_attachment_bytes"] == 20 * 1024 * 1024
    assert set(data["rules"]["allowed_extension"]) == {"pdf", "jpg", "png", "pptx"}
    assert data["closed"] is False
    assert data["mine"] is None


# —————————————————— 草稿：可多次覆盖 ——————————————————
def test_draft_can_be_overwritten(ctx, answers):
    r1 = ctx.client.put(f"{ctx.base}/draft", json={"answers": {"q_name": "张三"}}, headers=ctx.headers)
    assert r1.status_code == 200
    assert r1.json()["data"]["status"] == "draft"
    assert r1.json()["data"]["completeness"] == 20  # 1/5 必填题

    r2 = ctx.client.put(f"{ctx.base}/draft", json={"answers": answers}, headers=ctx.headers)
    assert r2.status_code == 200
    body = r2.json()["data"]
    assert body["answers"]["q_company"] == answers["q_company"]
    assert body["completeness"] == 100


def test_mine_reports_draft_state(ctx):
    assert ctx.client.get(f"{ctx.base}/mine", headers=ctx.headers).json()["status"] == "not_started"
    ctx.client.put(f"{ctx.base}/draft", json={"answers": {"q_name": "张三"}}, headers=ctx.headers)
    body = ctx.client.get(f"{ctx.base}/mine", headers=ctx.headers).json()
    assert body["status"] == "draft"
    assert body["data"]["completeness"] == 20
    assert body["data"]["can_withdraw"] is False


# —————————————————— 验收项 1：缺 1 道必填题 → 422 且 completeness < 100 ——————————————————
def test_acceptance_1_missing_one_required_returns_422(ctx, answers):
    partial = dict(answers)
    partial.pop("q_intro")
    r = ctx.client.post(f"{ctx.base}/submit", json={"answers": partial}, headers=ctx.headers)
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["code"] == "VALIDATION_FAILED"
    assert body["detail"]["completeness"] == 80
    assert body["detail"]["completeness"] < 100
    assert any(e["code"] == "REQUIRED_MISSING" and e["question_id"] == "q_intro" for e in body["detail"]["errors"])


# —————————————————— 验收项 2：exe 附件 / 第 6 个附件被拒绝 ——————————————————
def test_acceptance_2_exe_attachment_rejected(ctx, answers):
    r = ctx.client.post(
        f"{ctx.base}/submit",
        json={"answers": answers, "attachments": [{"filename": "payload.exe", "size": 1024, "content_type": "application/octet-stream"}]},
        headers=ctx.headers,
    )
    assert r.status_code == 422, r.text
    codes = [e["code"] for e in r.json()["detail"]["errors"]]
    assert "UNSUPPORTED_FILE_TYPE" in codes


def test_acceptance_2_sixth_attachment_rejected(ctx, answers):
    attachments = [{"filename": f"doc{i}.pdf", "size": 1024} for i in range(6)]
    r = ctx.client.post(
        f"{ctx.base}/submit", json={"answers": answers, "attachments": attachments}, headers=ctx.headers
    )
    assert r.status_code == 422, r.text
    codes = [e["code"] for e in r.json()["detail"]["errors"]]
    assert "TOO_MANY_ATTACHMENTS" in codes


def test_attachment_over_20mb_rejected(ctx, answers):
    r = ctx.client.post(
        f"{ctx.base}/submit",
        json={"answers": answers, "attachments": [{"filename": "big.pdf", "size": 20 * 1024 * 1024 + 1}]},
        headers=ctx.headers,
    )
    assert r.status_code == 422
    assert "FILE_TOO_LARGE" in [e["code"] for e in r.json()["detail"]["errors"]]


def test_five_attachments_at_limit_pass(ctx, answers):
    attachments = [
        {"filename": "a.pdf", "size": 1024},
        {"filename": "b.jpg", "size": 20 * 1024 * 1024},
        {"filename": "c.png", "size": 10},
        {"filename": "d.pptx", "size": 2048},
        {"filename": "e.PNG", "size": 4096},  # 大写扩展名同样放行（工单允许 png）
    ]
    r = ctx.client.post(
        f"{ctx.base}/submit", json={"answers": answers, "attachments": attachments}, headers=ctx.headers
    )
    assert r.status_code == 201, r.text
    assert len(r.json()["data"]["attachments"]) == 5


# —————————————————— 文本长度 / 选项合法性 ——————————————————
def test_text_over_max_length_rejected(ctx, answers):
    answers["q_name"] = "名" * 51  # max_length=50
    r = ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers)
    assert r.status_code == 422
    assert "MAX_LENGTH_EXCEEDED" in [e["code"] for e in r.json()["detail"]["errors"]]


def test_choice_value_outside_options_rejected(ctx, answers):
    answers["q_role"] = "investor"  # 不在 options 内
    r = ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers)
    assert r.status_code == 422
    assert "INVALID_OPTION" in [e["code"] for e in r.json()["detail"]["errors"]]


def test_multi_choice_value_outside_options_rejected(ctx, answers):
    answers["q_interests"] = ["supply", "rocket"]
    r = ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers)
    assert r.status_code == 422
    err = [e for e in r.json()["detail"]["errors"] if e["code"] == "INVALID_OPTION"]
    assert err and err[0]["invalid"] == ["rocket"]


# —————————————————— 提交成功：submitted + 待办 + 线索（验收项 4） ——————————————————
def test_submit_success_creates_todo_and_lead(ctx, answers):
    r = ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers)
    assert r.status_code == 201, r.text
    data = r.json()["data"]
    assert data["status"] == "submitted"
    assert data["completeness"] == 100
    assert data["submitted_at"] is not None
    assert data["can_withdraw"] is True

    # 验收项 4：课程运营待办出现一条新记录
    todos = ctx.client.get("/api/ops/todos", params={"ref_id": data["id"]}).json()
    assert todos["total"] == 1
    todo = todos["data"][0]
    assert todo["kind"] == "new_training_application"
    assert todo["title"] == "新的训练营申请"
    assert todo["status"] == "pending"
    assert todo["assignee_role"] == "course_operator"

    # 提交后线索同步消费者写入招商线索
    leads = ctx.client.get("/api/ops/leads", params={"application_id": data["id"]}).json()
    assert leads["total"] == 1
    assert leads["data"][0]["status"] == "synced"
    assert leads["data"][0]["payload"]["phone"] == "13800000000"
    assert leads["data"][0]["payload"]["company"] == answers["q_company"]


def test_submit_uses_saved_draft(ctx, answers):
    ctx.client.put(f"{ctx.base}/draft", json={"answers": answers}, headers=ctx.headers)
    r = ctx.client.post(f"{ctx.base}/submit", json={}, headers=ctx.headers)
    assert r.status_code == 201, r.text
    assert r.json()["data"]["answers"]["q_company"] == answers["q_company"]


def test_duplicate_submit_conflicts(ctx, answers):
    first = ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers)
    assert first.status_code == 201
    second = ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers)
    assert second.status_code == 409
    assert second.json()["code"] == "CONFLICT"


def test_submit_after_deadline_returns_409(ctx, answers):
    past = _new_session(ctx.client, deadline_in_days=-1)
    base = f"/api/mini/academy/sessions/{past['id']}/applications"
    r = ctx.client.post(f"{base}/submit", json={"answers": answers}, headers=ctx.headers)
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "CONFLICT"
    assert r.json()["message"] == "registration closed"


# —————————————————— 验收项 3：interview 状态撤回 → 409 ——————————————————
def test_acceptance_3_withdraw_in_interview_returns_409(ctx, answers):
    app_id = ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers).json()["data"]["id"]
    ctx.client.post(f"/api/dev/applications/{app_id}/status", json={"status": "interview"})
    r = ctx.client.post(f"{ctx.base}/{app_id}/withdraw", headers=ctx.headers)
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "CONFLICT"
    assert r.json()["detail"]["status"] == "interview"


@pytest.mark.parametrize("status", ["submitted", "screening"])
def test_withdraw_allowed_in_submitted_and_screening(ctx, answers, status):
    app_id = ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers).json()["data"]["id"]
    if status == "screening":
        ctx.client.post(f"/api/dev/applications/{app_id}/status", json={"status": "screening"})
    r = ctx.client.post(f"{ctx.base}/{app_id}/withdraw", headers=ctx.headers)
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    assert body["status"] == "withdrawn"
    assert body["withdrawn_at"] is not None
    assert body["can_resubmit"] is True

    # 撤回后运营待办同步关闭，避免白做工
    todos = ctx.client.get("/api/ops/todos", params={"ref_id": app_id}).json()
    assert todos["total"] == 1
    assert todos["data"][0]["status"] == "cancelled"


def test_withdraw_from_draft_conflicts(ctx):
    ctx.client.put(f"{ctx.base}/draft", json={"answers": {"q_name": "张三"}}, headers=ctx.headers)
    aid = ctx.client.get(f"{ctx.base}/mine", headers=ctx.headers).json()["data"]["id"]
    r = ctx.client.post(f"{ctx.base}/{aid}/withdraw", headers=ctx.headers)
    assert r.status_code == 409
    assert r.json()["detail"]["status"] == "draft"


# —————————————————— 隔离：他人申请不可见/不可撤 ——————————————————
def test_other_users_application_is_isolated(ctx, answers):
    ctx.client.post(f"{ctx.base}/submit", json={"answers": answers}, headers=ctx.headers)
    other = _new_user(ctx.client, phone="13900000000")
    other_headers = {"Authorization": f"Bearer {other['token']}"}
    mine = ctx.client.get(f"{ctx.base}/mine", headers=other_headers).json()
    assert mine["status"] == "not_started"

    first_aid = ctx.client.get(f"{ctx.base}/mine", headers=ctx.headers).json()["data"]["id"]
    r = ctx.client.post(f"{ctx.base}/{first_aid}/withdraw", headers=other_headers)
    assert r.status_code == 404


def test_unknown_session_returns_404(ctx):
    r = ctx.client.get("/api/mini/academy/sessions/not-a-real-sid/applications/template", headers=ctx.headers)
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"


def test_session_code_can_be_used_as_sid(ctx):
    r = ctx.client.get(f"/api/mini/academy/sessions/{ctx.code}/applications/mine", headers=ctx.headers)
    assert r.status_code == 200
