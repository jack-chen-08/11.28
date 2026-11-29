#!/usr/bin/env bash
# 真实起服务跑一遍验收流程（不是 TestClient）：uvicorn → smoke_flow.py → 关服务
set -uo pipefail
cd "$(dirname "$0")/.."

PORT="${PORT:-8019}"
export PORT
export DATABASE_URL="${DATABASE_URL:-sqlite:///$PWD/.smoke.db}"
export MOCK_MODE=1
export AUTO_CREATE="${AUTO_CREATE:-0}"   # 表由 alembic 迁移建出；只有显式置 1 才 create_all
export APP_ENV=smoke
mkdir -p docs/evidence

.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning &
UV_PID=$!
trap 'kill $UV_PID 2>/dev/null' EXIT

for _ in $(seq 1 60); do
  if .venv/bin/python - "$PORT" <<'PY' >/dev/null 2>&1
import sys, urllib.request
urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/healthz", timeout=2)
PY
  then break; fi
  sleep 0.5
done

set -o pipefail
{
  echo "# 真实服务冒烟（uvicorn 127.0.0.1:$PORT，DATABASE_URL=$DATABASE_URL）"
  echo "# $(date -Is)"
  echo
  .venv/bin/python tools/smoke_flow.py
} 2>&1 | tee docs/evidence/smoke.txt

exit "${PIPESTATUS[0]}"
