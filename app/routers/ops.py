"""运营侧回读接口（课程运营工作台 / 线索核对）。

真实环境由工作台 JWT + 角色校验保护；本单只承接「待办是否生成」「线索是否写入」两条核对，
故在 MOCK_MODE 下开放只读查询，README 已标注上线前的鉴权动作。
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.models.academy import LeadSyncRecord, OpsTodo

router = APIRouter(prefix="/api/ops", tags=["ops"])


@router.get("/todos")
def list_todos(
    kind: str | None = Query(default=None),
    ref_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    db: Session = Depends(get_session),
):
    stmt = select(OpsTodo)
    if kind:
        stmt = stmt.where(OpsTodo.kind == kind)
    if ref_id:
        stmt = stmt.where(OpsTodo.ref_id == ref_id)
    if status:
        stmt = stmt.where(OpsTodo.status == status)
    rows = db.scalars(stmt.order_by(OpsTodo.created_at.desc())).all()
    return {
        "total": len(rows),
        "data": [
            {
                "id": r.id,
                "kind": r.kind,
                "title": r.title,
                "ref_type": r.ref_type,
                "ref_id": r.ref_id,
                "assignee_role": r.assignee_role,
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/leads")
def list_leads(application_id: str | None = Query(default=None), db: Session = Depends(get_session)):
    stmt = select(LeadSyncRecord)
    if application_id:
        stmt = stmt.where(LeadSyncRecord.application_id == application_id)
    rows = db.scalars(stmt.order_by(LeadSyncRecord.created_at.desc())).all()
    return {
        "total": len(rows),
        "data": [
            {
                "id": r.id,
                "application_id": r.application_id,
                "consumer": r.consumer,
                "status": r.status,
                "external_ref": r.external_ref,
                "payload": r.payload,
            }
            for r in rows
        ],
    }
