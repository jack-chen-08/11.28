import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 用临时文件库而不是 sqlite:// 内存库：TestClient 在独立线程跑应用，
# 内存库会按连接分家（详见 README「为什么不是 sqlite://」）。
_TMP = pathlib.Path(tempfile.mkdtemp(prefix="order1953-")) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}"
os.environ["MOCK_MODE"] = "1"
os.environ["AUTO_CREATE"] = "1"
os.environ["LEAD_SYNC_URL"] = ""
os.environ.setdefault("APP_ENV", "test")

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
