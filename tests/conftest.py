import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 默认跑在 PostgreSQL 16 上（工单《统一技术约定》）；没给 TEST_DATABASE_URL 时退回临时 SQLite，
# 只用于没有 docker 的机器做快速自检。两条路径的 schema 都由 alembic 迁移建出，不用 create_all。
_TEST_DB = os.environ.get("TEST_DATABASE_URL") or "sqlite:///%s" % (
    pathlib.Path(tempfile.mkdtemp(prefix="order1953-")) / "test.db"
)
os.environ["DATABASE_URL"] = _TEST_DB
os.environ["MOCK_MODE"] = "1"
os.environ["AUTO_CREATE"] = "0"
os.environ["LEAD_SYNC_URL"] = ""
os.environ.setdefault("APP_ENV", "test")


def _reset_and_migrate() -> None:
    """用迁移自身重置库（downgrade base -> upgrade head）：
    不跑裸 SQL、不依赖具体的库名，被测 schema 只可能来自交付的 0001 迁移。"""
    from alembic import command
    from alembic.config import Config as AlembicConfig

    cfg = AlembicConfig(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", _TEST_DB)
    command.downgrade(cfg, "base")   # 空库上是 no-op；有残表时按 0001 的 downgrade 逆序清理
    command.upgrade(cfg, "head")


_reset_and_migrate()

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def _new_session(client, **overrides):
    payload = {"code": f"camp-{uuid.uuid4().hex[:8]}", "title": "训练营", "deadline_in_days": 14}
    payload.update(overrides)
    r = client.post("/api/dev/sessions", json=payload)
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _new_user(client, **overrides):
    payload = {"phone": "13800000000", "nickname": "测试用户", "is_member": True}
    payload.update(overrides)
    r = client.post("/api/dev/mini-users", json=payload)
    assert r.status_code == 201, r.text
    return r.json()["data"]


@pytest.fixture()
def ctx(client):
    session = _new_session(client)
    user = _new_user(client)
    return SimpleNamespace(
        client=client,
        sid=session["id"],
        code=session["code"],
        token=user["token"],
        uid=user["id"],
        base=f"/api/mini/academy/sessions/{session['id']}/applications",
        headers={"Authorization": f"Bearer {user['token']}"},
    )


@pytest.fixture()
def answers():
    return {
        "q_name": "张三",
        "q_company": "示例科技有限公司",
        "q_role": "founder",
        "q_interests": ["supply", "talent"],
        "q_intro": "做农业机器人，希望对接供应链与资本。",
        "q_remark": "无",
    }
