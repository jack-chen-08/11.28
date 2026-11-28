"""学院 v1 业务：申请表模板、完整度、模板校验、提交与撤回状态机。

校验与完整度都写成纯函数（不碰数据库），接口层只负责取数、落库、触发下游，
这样验收项可以逐条用单元测试钉住。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import raise_not_found
from app.models.academy import Application, TrainingSession

# —— 状态机 ——
STATUS_DRAFT = "draft"
STATUS_SUBMITTED = "submitted"      # 已提交，待运营筛选
STATUS_SCREENING = "screening"      # 初筛中
STATUS_INTERVIEW = "interview"      # 面试中
STATUS_ACCEPTED = "accepted"
STATUS_REJECTED = "rejected"
STATUS_WITHDRAWN = "withdrawn"

# 工单原文：「只在 submitted、screening 状态可撤回」
WITHDRAWABLE = {STATUS_SUBMITTED, STATUS_SCREENING}
# 已进入流程、不可再次提交的状态
LOCKED = {STATUS_SUBMITTED, STATUS_SCREENING, STATUS_INTERVIEW, STATUS_ACCEPTED, STATUS_REJECTED}

DEFAULT_TEMPLATE: dict[str, Any] = {
    "version": 1,
    "questions": [
        {"id": "q_name", "label": "姓名", "type": "text", "required": True, "max_length": 50},
        {"id": "q_company", "label": "企业名称", "type": "text", "required": True, "max_length": 100},
        {
            "id": "q_role",
            "label": "你的角色",
            "type": "single_choice",
            "required": True,
            "options": ["founder", "executive", "manager", "other"],
        },
        {
            "id": "q_interests",
            "label": "希望对接的资源",
            "type": "multi_choice",
            "required": True,
            "options": ["supply", "demand", "capital", "talent"],
        },
        {"id": "q_intro", "label": "企业/个人简介", "type": "textarea", "required": True, "max_length": 500},
        {"id": "q_remark", "label": "其他说明", "type": "textarea", "required": False, "max_length": 200},
    ],
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime | None) -> datetime | None:
    """sqlite 取回的时间可能不带时区，统一按 UTC 处理，避免 Windows/WSL 时区漂移。"""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def questions_of(session: TrainingSession) -> list[dict]:
    tpl = session.template or DEFAULT_TEMPLATE
    return tpl.get("questions") or DEFAULT_TEMPLATE["questions"]


def template_payload(session: TrainingSession) -> dict:
    return {
        "session_id": session.id,
        "session_code": session.code,
        "title": session.title,
        "template_version": session.template_version,
        "registration_deadline": ensure_utc(session.registration_deadline).isoformat(),
        "questions": questions_of(session),
        "rules": {
            "completeness_formula": "answered_required / total_required * 100 (round down to int)",
            "submit_requires_completeness": 100,
            "max_attachments": settings.max_attachments,
            "max_attachment_bytes": settings.max_attachment_bytes,
            "allowed_extension": list(settings.allowed_attachment_ext),
            "attachment_storage": "metadata only; bytes are uploaded to object storage by S3-MINI",
        },
    }


def get_session_or_404(db: Session, key: str) -> TrainingSession:
    """sid 既接受课期 UUID，也接受课期编码（小程序链接里用编码更友好）。"""
    session = db.get(TrainingSession, key)
    if session is None:
        session = db.scalar(select(TrainingSession).where(TrainingSession.code == key))
    if session is None or session.deleted_at is not None:
        raise_not_found("academy session not found", sid=key)
    return session


def get_application(db: Session, session_id: str, user_id: str) -> Application | None:
    return db.scalar(
        select(Application).where(
            Application.session_id == session_id,
            Application.user_id == user_id,
            Application.deleted_at.is_(None),
        )
    )


# —— 纯函数：完整度与模板校验 ——
def is_answered(question: dict, value: Any) -> bool:
    qtype = question.get("type")
    if qtype == "multi_choice":
        return isinstance(value, list) and any(str(v).strip() for v in value)
    if qtype == "single_choice":
        return isinstance(value, str) and value.strip() != ""
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip() != ""
    if isinstance(value, list):
        return len(value) > 0
    return True


def compute_completeness(questions: list[dict], answers: dict) -> int:
    """completeness = 已答必填题数 ÷ 必填题总数 × 100（取整）。无必填题按 100 计。"""
    required = [q for q in questions if q.get("required")]
    if not required:
        return 100
    answered = sum(1 for q in required if is_answered(q, answers.get(q["id"])))
    # 向下取整：4/5 = 80；缺 0.5 题不能凑成 100（工单要求「提交必须等于 100」）
    return answered * 100 // len(required)


def validate_answers(questions: list[dict], answers: dict) -> list[dict]:
    by_id = {q["id"]: q for q in questions}
    errors: list[dict] = []

    # 1) 必填题必须作答
    for q in questions:
        if q.get("required") and not is_answered(q, answers.get(q["id"])):
            errors.append({"question_id": q["id"], "code": "REQUIRED_MISSING", "message": "必填题未作答"})

    # 2) 文本长度、3) 选项合法性（未作答的题不重复报错）
    for qid, value in answers.items():
        q = by_id.get(qid)
        if q is None:
            errors.append({"question_id": qid, "code": "UNKNOWN_QUESTION", "message": "模板中不存在该题"})
            continue
        if not is_answered(q, value):
            continue

        qtype = q.get("type")
        if qtype in {"text", "textarea"}:
            if not isinstance(value, str):
                errors.append({"question_id": qid, "code": "INVALID_TYPE", "message": "应为文本"})
                continue
            max_length = q.get("max_length")
            if max_length and len(value) > max_length:
                errors.append(
                    {
                        "question_id": qid,
                        "code": "MAX_LENGTH_EXCEEDED",
                        "message": f"文本长度 {len(value)} 超过上限 {max_length}",
                        "max_length": max_length,
                        "actual": len(value),
                    }
                )
        elif qtype == "single_choice":
            options = q.get("options") or []
            if not isinstance(value, str) or value not in options:
                errors.append(
                    {"question_id": qid, "code": "INVALID_OPTION", "message": "取值不在选项内", "options": options}
                )
        elif qtype == "multi_choice":
            options = q.get("options") or []
            if not isinstance(value, list):
                errors.append({"question_id": qid, "code": "INVALID_TYPE", "message": "应为多选数组"})
                continue
            bad = [v for v in value if v not in options]
            if bad:
                errors.append(
                    {"question_id": qid, "code": "INVALID_OPTION", "message": "取值不在选项内", "invalid": bad, "options": options}
                )
    return errors


def _ext(filename: str) -> str:
    name = (filename or "").strip().lower()
    return name.rsplit(".", 1)[-1] if "." in name else ""


def validate_attachments(attachments: list[dict] | None) -> list[dict]:
    """附件：≤5 个、每个 ≤20MB、只允许 pdf/jpg/png/pptx（exe 等一律拒绝）。"""
    items = attachments or []
    errors: list[dict] = []

    if len(items) > settings.max_attachments:
        errors.append(
            {
                "field": "attachments",
                "code": "TOO_MANY_ATTACHMENTS",
                "message": f"附件最多 {settings.max_attachments} 个，实际 {len(items)} 个",
            }
        )

    allowed = set(settings.allowed_attachment_ext)
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append({"field": "attachments", "index": index, "code": "INVALID_ATTACHMENT", "message": "附件格式非法"})
            continue
        filename = str(item.get("filename") or "")
        size = item.get("size")
        ext = _ext(filename)
        if not filename or not isinstance(size, int):
            errors.append(
                {"field": "attachments", "index": index, "code": "INVALID_ATTACHMENT", "message": "缺少 filename/size"}
            )
            continue
        if ext not in allowed:
            errors.append(
                {
                    "field": "attachments",
                    "index": index,
                    "code": "UNSUPPORTED_FILE_TYPE",
                    "message": f"只允许 {sorted(allowed)}，收到 .{ext}",
                }
            )
        if size > settings.max_attachment_bytes:
            errors.append(
                {
                    "field": "attachments",
                    "index": index,
                    "code": "FILE_TOO_LARGE",
                    "message": f"单个附件上限 {settings.max_attachment_bytes} 字节",
                }
            )
        if size < 0:
            errors.append({"field": "attachments", "index": index, "code": "INVALID_ATTACHMENT", "message": "size 不能为负"})
    return errors


def is_closed(session: TrainingSession, now: datetime | None = None) -> bool:
    deadline = ensure_utc(session.registration_deadline)
    return (now or utcnow()) > deadline
