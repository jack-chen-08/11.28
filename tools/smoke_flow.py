"""真实起服务的冒烟流程：逐条走一遍 4 个验收项（不依赖 pytest）。

用法：bash tools/smoke.sh   → 起 uvicorn → 跑本脚本 → 关服务，输出写 docs/evidence/smoke.txt
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid

BASE = f"http://127.0.0.1:{os.getenv('PORT', '8019')}"
FAILED: list[str] = []


def call(path, method="GET", body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:  # noqa: BLE001
            return e.code, {"raw": raw[:300]}


def check(name, cond, extra=""):
    print(("PASS  " if cond else "FAIL  ") + name + (f"   [{extra}]" if extra else ""))
    if not cond:
        FAILED.append(name)


ANSWERS = {
    "q_name": "张三",
    "q_company": "示例科技有限公司",
    "q_role": "founder",
    "q_interests": ["supply", "talent"],
    "q_intro": "做农业机器人，希望对接供应链与资本。",
}


def main() -> int:
    st, h = call("/healthz")
    check("服务已启动 /healthz", st == 200 and h.get("status") == "ok", str(h))

    code = f"smoke-{uuid.uuid4().hex[:6]}"
    st, s = call("/api/dev/sessions", "POST", {"code": code, "title": "训练营", "deadline_in_days": 14})
    sid = s["data"]["id"]
    st, u = call("/api/dev/mini-users", "POST", {"phone": "13800000000"})
    token = u["data"]["token"]
    base = f"/api/mini/academy/sessions/{sid}/applications"

    st, tpl = call(f"{base}/template", token=token)
    check("GET /template 返回模板与附件规则", st == 200 and tpl["data"]["rules"]["max_attachments"] == 5)

    # 验收项 1
    partial = dict(ANSWERS)
    partial.pop("q_intro")
    st, r = call(f"{base}/submit", "POST", {"answers": partial}, token=token)
    check(
        "验收项1 缺 1 道必填题 → 422 且 completeness<100",
        st == 422 and r["detail"]["completeness"] == 80,
        f"status={st} completeness={r.get('detail', {}).get('completeness')}",
    )

    # 验收项 2
    st, r = call(f"{base}/submit", "POST", {"answers": ANSWERS, "attachments": [{"filename": "x.exe", "size": 10}]}, token=token)
    check("验收项2 exe 附件 → 422", st == 422 and any(e["code"] == "UNSUPPORTED_FILE_TYPE" for e in r["detail"]["errors"]))
    st, r = call(
        f"{base}/submit",
        "POST",
        {"answers": ANSWERS, "attachments": [{"filename": f"{i}.pdf", "size": 1} for i in range(6)]},
        token=token,
    )
    check("验收项2 第 6 个附件 → 422", st == 422 and any(e["code"] == "TOO_MANY_ATTACHMENTS" for e in r["detail"]["errors"]))

    # 正常提交 + 验收项 4
    st, r = call(f"{base}/submit", "POST", {"answers": ANSWERS}, token=token)
    check("正常提交 → 201 submitted", st == 201 and r["data"]["status"] == "submitted", f"status={st}")
    app_id = r["data"]["id"] if st == 201 else ""
    st, todos = call(f"/api/ops/todos?ref_id={app_id}")
    check(
        "验收项4 课程运营待办出现一条「新的训练营申请」",
        st == 200 and todos["total"] == 1 and todos["data"][0]["title"] == "新的训练营申请",
        f"total={todos.get('total')}",
    )
    st, leads = call(f"/api/ops/leads?application_id={app_id}")
    check("提交后线索同步消费者写入招商线索", st == 200 and leads["total"] == 1 and leads["data"][0]["status"] == "synced")

    # 验收项 3
    call(f"/api/dev/applications/{app_id}/status", "POST", {"status": "interview"})
    st, r = call(f"{base}/{app_id}/withdraw", "POST", token=token)
    check("验收项3 interview 状态撤回 → 409", st == 409 and r["detail"]["status"] == "interview", f"status={st}")

    # 截止时间
    code2 = f"smoke-past-{uuid.uuid4().hex[:6]}"
    st, s2 = call("/api/dev/sessions", "POST", {"code": code2, "title": "已截止", "deadline_in_days": -1})
    base2 = f"/api/mini/academy/sessions/{s2['data']['id']}/applications"
    st, r = call(f"{base2}/submit", "POST", {"answers": ANSWERS}, token=token)
    check("超过报名截止时间提交 → 409", st == 409 and r["message"] == "registration closed", f"status={st}")

    print()
    print(f"FAILED={len(FAILED)}" + ("" if not FAILED else " → " + ", ".join(FAILED)))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
