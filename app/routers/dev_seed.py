"""联调桩：MOCK_MODE=1 时才挂载。

用途只有两个：没有 S3-MINI / 运营后台时也能起服务自测；交付评审可照着 README
用几条 curl 复现全部验收项（含把申请推进到 interview 再验撤回 409）。
MOCK_MODE=0 时整个 router 返回 404。
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import raise_not_found
from app.db.session import get_session
from app.models.academy import Application, MiniUser, TrainingSession
from app.services import academy as svc

router = APIRouter(prefix="/api/dev", tags=["dev-stub"])


def _guard():
    if not settings.mock_mode:
        raise_not_found("dev stub disabled")


class SessionIn(BaseModel):
    code: str = Field(min_length=1)
    title: str = Field(default="训练营")
    deadline_in_days: int | None = 14
    registration_deadline: str | None = None
    template: dict[str, Any] | None = None
    org_id: str = "org-demo"
    site_id: str = "site-demo"


class UserIn(BaseModel):
    user_id: str | None = None
    phone: str | None = None
    nickname: str | None = "测试用户"
    is_member: bool = True
    member_id: str | None = None
    org_id: str = "org-demo"
    site_id: str = "site-demo"


@router.post("/sessions", status_code=201)
def create_session(payload: SessionIn, db: Session = Depends(get_session)):
    _guard()
    if payload.registration_deadline:
        deadline = svc.ensure_utc(svc.datetime.fromisoformat(payload.registration_deadline))
    else:
        deadline = svc.utcnow() + timedelta(days=payload.deadline_in_days or 0)
    template = payload.template or svc.DEFAULT_TEMPLATE
    session = TrainingSession(
        org_id=payload.org_id,
        site_id=payload.site_id,
        code=payload.code,
        title=payload.title,
        registration_deadline=deadline,
        template=template,
        template_version=int(template.get("version", 1)),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return {"data": {"id": session.id, "code": session.code, "registration_deadline": deadline.isoformat()}}


@router.post("/mini-users", status_code=201)
def create_user(payload: UserIn, db: Session = Depends(get_session)):
    _guard()
    user = MiniUser(
        org_id=payload.org_id,
        site_id=payload.site_id,
        phone=payload.phone,
        nickname=payload.nickname,
        is_member=payload.is_member,
        member_id=payload.member_id,
    )
    if payload.user_id:
        user.id = payload.user_id
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"data": {"id": user.id, "token": f"mini_{user.id}", "phone": user.phone, "is_member": user.is_member}}


@router.post("/applications/{aid}/status")
def force_status(aid: str, status: str = Body(embed=True), db: Session = Depends(get_session)):
    """把申请推进到任意状态（演示/验收用，生产不存在此接口）。"""
    _guard()
    application = db.get(Application, aid)
    if application is None:
        raise_not_found("application not found", application_id=aid)
    application.status = status
    db.commit()
    return {"data": {"id": application.id, "status": application.status}}
