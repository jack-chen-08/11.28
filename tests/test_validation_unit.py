"""纯函数单测：完整度、模板校验、附件规则（不启服务，毫秒级）。"""
from datetime import datetime, timezone

from app.core.config import settings
from app.services.academy import (
    DEFAULT_TEMPLATE,
    compute_completeness,
    ensure_utc,
    is_answered,
    is_closed,
    validate_answers,
    validate_attachments,
)

QUESTIONS = DEFAULT_TEMPLATE["questions"]


def test_completeness_counts_only_required_questions():
    assert compute_completeness(QUESTIONS, {}) == 0
    assert compute_completeness(QUESTIONS, {"q_name": "张三"}) == 20
    assert compute_completeness(QUESTIONS, {"q_name": "张三", "q_remark": "只有非必填"}) == 20
    full = {"q_name": "张三", "q_company": "示例", "q_role": "founder", "q_interests": ["supply"], "q_intro": "abc"}
    assert compute_completeness(QUESTIONS, full) == 100


def test_completeness_rounds_down_never_to_100_with_a_gap():
    questions = [{"id": f"q{i}", "type": "text", "required": True} for i in range(3)]
    assert compute_completeness(questions, {"q0": "a", "q1": "b"}) == 66
    assert compute_completeness(questions, {}) == 0


def test_completeness_is_100_when_no_required_questions():
    assert compute_completeness([{"id": "q0", "type": "text", "required": False}], {}) == 100


def test_is_answered_treats_blank_as_unanswered():
    assert is_answered({"type": "text"}, "   ") is False
    assert is_answered({"type": "text"}, "x") is True
    assert is_answered({"type": "multi_choice"}, []) is False
    assert is_answered({"type": "multi_choice"}, ["a"]) is True
    assert is_answered({"type": "single_choice"}, "") is False


def test_validate_answers_reports_unknown_question():
    errors = validate_answers(QUESTIONS, {"q_name": "张三", "q_ghost": "x"})
    assert any(e["code"] == "UNKNOWN_QUESTION" and e["question_id"] == "q_ghost" for e in errors)


def test_validate_answers_skips_length_check_on_unanswered():
    # 未作答的文本题只报 REQUIRED_MISSING，不额外报长度错误
    errors = validate_answers(QUESTIONS, {})
    assert {e["code"] for e in errors} == {"REQUIRED_MISSING"}


def test_attachment_rules_boundaries():
    assert validate_attachments([{"filename": "a.pdf", "size": settings.max_attachment_bytes}]) == []
    assert validate_attachments([{"filename": "a.pdf", "size": settings.max_attachment_bytes + 1}])[0]["code"] == "FILE_TOO_LARGE"
    assert validate_attachments([{"filename": "a.exe", "size": 1}])[0]["code"] == "UNSUPPORTED_FILE_TYPE"
    assert validate_attachments([{"filename": "noext", "size": 1}])[0]["code"] == "UNSUPPORTED_FILE_TYPE"
    assert validate_attachments([{"filename": "a.pdf"}])[0]["code"] == "INVALID_ATTACHMENT"
    assert len(validate_attachments([{"filename": f"{i}.pdf", "size": 1} for i in range(6)])) == 1


def test_deadline_comparison_handles_naive_datetime():
    class S:
        registration_deadline = datetime(2020, 1, 1)  # sqlite 取回常为 naive

    assert ensure_utc(S.registration_deadline).tzinfo is timezone.utc
    assert is_closed(S()) is True


def test_deadline_future_is_open():
    class S:
        registration_deadline = datetime(2999, 1, 1, tzinfo=timezone.utc)

    assert is_closed(S()) is False
