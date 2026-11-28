"""招商线索同步：提交成功后由消费端写入线索。

本单只负责「提交后触发同步 + 留下可核对的记录」，线索池本身属招商模块工单。
LEAD_SYNC_URL 为空或 MOCK_MODE=1 时落 lead_sync_records 表（消费者轮询/回读），
真实环境改成 POST 到线索服务，并记下外部单号。
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.academy import Application, LeadSyncRecord, MiniUser

log = logging.getLogger("order1953.lead_sync")

# 测试断言用：下游调用计数（mock 模式下必须为 1，不允许重复推送）
CALLS = {"count": 0}


def reset_calls() -> None:
    CALLS["count"] = 0


def build_payload(application: Application, user: MiniUser, session_code: str, session_title: str) -> dict:
    answers = application.answers or {}
    return {
        "source": "academy_training_camp",
        "application_id": application.id,
        "session_code": session_code,
        "session_title": session_title,
        "user_id": user.id,
        "phone": user.phone,
        "nickname": user.nickname,
        "name": answers.get("q_name"),
        "company": answers.get("q_company"),
        "role": answers.get("q_role"),
        "interests": answers.get("q_interests") or [],
        "intro": answers.get("q_intro"),
        "is_member": user.is_member,
        "member_id": user.member_id,
    }


def sync(db: Session, application: Application, user: MiniUser, session_code: str, session_title: str) -> LeadSyncRecord:
    payload = build_payload(application, user, session_code, session_title)
    CALLS["count"] += 1

    record = LeadSyncRecord(
        org_id=application.org_id,
        site_id=application.site_id,
        created_by=None,  # 系统任务写入，无操作人
        application_id=application.id,
        consumer="lead_sync_consumer",
        payload=payload,
        status="synced",
        external_ref=f"mock-lead-{uuid.uuid4().hex[:12]}",
    )
    if settings.lead_sync_url:
        # 对接点：真实线索服务。失败只降级为 pending，不阻断用户提交。
        try:
            import urllib.request, json  # 局部导入，避免 mock 模式多余依赖

            req = urllib.request.Request(
                settings.lead_sync_url,
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode() or "{}")
            record.status = "synced"
            record.external_ref = str(body.get("id") or body.get("lead_id") or "") or record.external_ref
        except Exception as exc:  # noqa: BLE001 - 下游异常不阻断提交
            log.warning("lead sync failed, keep pending: %s", exc)
            record.status = "pending"
            record.external_ref = None
    db.add(record)
    db.flush()
    return record
