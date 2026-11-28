"""小程序训练营申请接口。

前缀：/api/mini/academy/sessions/{sid}/applications
GET  /template          取申请表模板（含截止时间、附件规则）
PUT  /draft             保存草稿（可多次覆盖）
POST /submit            提交（模板校验 + 完整度必须 100；过截止 409）
POST /{aid}/withdraw    撤回（仅 submitted / screening；interview 等一律 409）
GET  /mine              查看本人在该课期的申请状态
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import raise_conflict, raise_not_found, raise_validation
from app.db.session import get_session
from app.deps import current_user
from app.models.academy import Application, MiniUser, OpsTodo
from app.services import academy as svc
from app.services import lead_sync

router = APIRouter(
    prefix="/api/mini/academy/sessions/{sid}/applications",
    tags=["academy-applications"],
)

TODO_KIND = "new_training_application"
TODO_TITLE = "新的训练营申请"


class ApplicationIn(BaseModel):
    answers: dict[str, Any] = Field(default_factory=dict)
    attachments: list[dict[str, Any]] = Field(default_factory=list)


def _serialize(application: Application, session) -> dict:
    questions = svc.questions_of(session)
    answers = application.answers or {}
    missing = [q["id"] for q in questions if q.get("required") and not svc.is_answered(q, answers.get(q["id"]))]
    return {
        "id": application.id,
        "session_id": application.session_id,
        "session_code": session.code,
        "status": application.status,
        "answers": answers,
        "attachments": application.attachments or [],
        "completeness": application.completeness,
        "missing_required": missing,
        "template_version": application.template_version,
        "submitted_at": svc.ensure_utc(application.submitted_at).isoformat() if application.submitted_at else None,
        "withdrawn_at": svc.ensure_utc(application.withdrawn_at).isoformat() if application.withdrawn_at else None,
        "can_withdraw": application.status in svc.WITHDRAWABLE,
        "can_resubmit": application.status == svc.STATUS_WITHDRAWN,
        "deadline": svc.ensure_utc(session.registration_deadline).isoformat(),
    }


def _get_or_create(db: Session, session, user: MiniUser) -> Application:
    application = svc.get_application(db, session.id, user.id)
    if application is not None:
        return application
    application = Application(
        org_id=session.org_id,
        site_id=session.site_id,
        created_by=user.id,
        session_id=session.id,
        user_id=user.id,
        status=svc.STATUS_DRAFT,
        answers={},
        attachments=[],
        completeness=0,
        template_version=session.template_version,
    )
    db.add(application)
    db.flush()
    return application


@router.get("/template")
def get_template(sid: str, db: Session = Depends(get_session), user: MiniUser = Depends(current_user)):
    session = svc.get_session_or_404(db, sid)
    payload = svc.template_payload(session)
    payload["closed"] = svc.is_closed(session)
    existing = svc.get_application(db, session.id, user.id)
    payload["mine"] = _serialize(existing, session) if existing else None
    return {"data": payload}


@router.put("/draft")
def save_draft(
    sid: str,
    payload: ApplicationIn = Body(default=ApplicationIn()),
    db: Session = Depends(get_session),
    user: MiniUser = Depends(current_user),
):
    session = svc.get_session_or_404(db, sid)
    application = _get_or_create(db, session, user)

    if application.status in svc.LOCKED:
        raise_conflict("application already submitted, draft is read-only", status=application.status)

    # 草稿阶段只拦非法结构（附件个数/类型/大小），不要求必填题齐全
    attachment_errors = svc.validate_attachments(payload.attachments)
    hard = [e for e in attachment_errors if e["code"] in {"TOO_MANY_ATTACHMENTS", "UNSUPPORTED_FILE_TYPE", "FILE_TOO_LARGE"}]
    if hard:
        completeness = svc.compute_completeness(svc.questions_of(session), payload.answers)
        raise_validation(hard, completeness, "attachment rejected")

    application.answers = payload.answers
    application.attachments = payload.attachments
    application.completeness = svc.compute_completeness(svc.questions_of(session), payload.answers)
    if application.status == svc.STATUS_WITHDRAWN:
        # 撤回后允许重新起草
        application.status = svc.STATUS_DRAFT
        application.withdrawn_at = None
    db.commit()
    db.refresh(application)
    return {"data": _serialize(application, session)}


@router.post("/submit", status_code=201)
def submit(
    sid: str,
    payload: ApplicationIn = Body(default=ApplicationIn()),
    db: Session = Depends(get_session),
    user: MiniUser = Depends(current_user),
):
    session = svc.get_session_or_404(db, sid)

    # 超过报名截止时间提交 → 409（工单原文）
    if svc.is_closed(session):
        raise_conflict(
            "registration closed",
            deadline=svc.ensure_utc(session.registration_deadline).isoformat(),
        )

    application = _get_or_create(db, session, user)
    if application.status in svc.LOCKED:
        raise_conflict("application already submitted", status=application.status)

    questions = svc.questions_of(session)
    # 未在提交体内重发的字段沿用草稿（小程序端只发增量也能提交）
    answers = {**(application.answers or {}), **payload.answers} if payload.answers else dict(application.answers or {})
    attachments = payload.attachments or list(application.attachments or [])

    errors = svc.validate_answers(questions, answers) + svc.validate_attachments(attachments)
    completeness = svc.compute_completeness(questions, answers)
    if errors or completeness < 100:
        raise_validation(errors, completeness)

    application.answers = answers
    application.attachments = attachments
    application.completeness = completeness
    application.status = svc.STATUS_SUBMITTED
    application.submitted_at = svc.utcnow()
    application.withdrawn_at = None
    application.template_version = session.template_version

    # 提交成功 → 课程运营工作台出现一条「新的训练营申请」待办
    todo = OpsTodo(
        org_id=application.org_id,
        site_id=application.site_id,
        created_by=application.user_id,
        kind=TODO_KIND,
        title=TODO_TITLE,
        ref_type="academy_application",
        ref_id=application.id,
        assignee_role=session.operator_role or settings.course_operator_role,
        status="pending",
    )
    db.add(todo)

    # 提交后由线索同步消费者写入招商线索
    lead = lead_sync.sync(db, application, user, session.code, session.title)

    db.commit()
    db.refresh(application)
    return {
        "data": _serialize(application, session),
        "todo": {"id": todo.id, "kind": todo.kind, "title": todo.title, "assignee_role": todo.assignee_role},
        "lead_sync": {"status": lead.status, "external_ref": lead.external_ref, "record_id": lead.id},
    }


@router.post("/{aid}/withdraw")
def withdraw(
    sid: str,
    aid: str,
    db: Session = Depends(get_session),
    user: MiniUser = Depends(current_user),
):
    session = svc.get_session_or_404(db, sid)
    application = db.get(Application, aid)
    if application is None or application.session_id != session.id or application.user_id != user.id:
        raise_not_found("application not found", application_id=aid)

    # 只在 submitted / screening 可撤回；interview 及以上 409
    if application.status not in svc.WITHDRAWABLE:
        raise_conflict(
            "withdraw not allowed in current status",
            status=application.status,
            allowed=sorted(svc.WITHDRAWABLE),
        )

    application.status = svc.STATUS_WITHDRAWN
    application.withdrawn_at = svc.utcnow()

    # 待办同步关闭，避免运营在已撤回的申请上白做工
    todo = (
        db.query(OpsTodo)
        .filter(OpsTodo.ref_type == "academy_application", OpsTodo.ref_id == application.id, OpsTodo.status == "pending")
        .first()
    )
    if todo is not None:
        todo.status = "cancelled"

    db.commit()
    db.refresh(application)
    return {"data": _serialize(application, session)}


@router.get("/mine")
def mine(sid: str, db: Session = Depends(get_session), user: MiniUser = Depends(current_user)):
    session = svc.get_session_or_404(db, sid)
    application = svc.get_application(db, session.id, user.id)
    if application is None:
        return {
            "data": None,
            "status": "not_started",
            "deadline": svc.ensure_utc(session.registration_deadline).isoformat(),
            "closed": svc.is_closed(session),
        }
    return {"data": _serialize(application, session), "status": application.status}
