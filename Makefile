check:
	.venv/bin/python -m pytest -q

# 真实起服务（uvicorn）跑全部验收项
smoke:
	bash tools/smoke.sh

# 迁移 → 结构一致性校验
migrate:
	.venv/bin/python -m alembic upgrade head
	.venv/bin/python tools/check_schema.py

# 交付证据：单测 + 冒烟 + 结构校验，一次产出到 docs/evidence/
evidence:
	mkdir -p docs/evidence
	{ echo "# pytest"; echo "$$(.venv/bin/python -V)"; .venv/bin/python -m pytest -q 2>&1 | tail -n 15; } | tee docs/evidence/pytest.txt
	bash tools/smoke.sh
	DATABASE_URL=$${DATABASE_URL:-sqlite:///./.smoke.db} .venv/bin/python tools/check_schema.py | tee docs/evidence/schema.txt

dev:
	.venv/bin/uvicorn app.main:app --reload --port 8019

.PHONY: check smoke migrate evidence dev
