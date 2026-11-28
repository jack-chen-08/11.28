"""校验 alembic 迁移生成的表结构与 ORM 模型一致（交付用：防「迁移和代码两张皮」）。

用法：DATABASE_URL=sqlite:////tmp/x.db python tools/check_schema.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, inspect

import app.models  # noqa: F401
from app.core.config import settings
from app.db.base import Base


def main() -> int:
    engine = create_engine(settings.database_url, future=True)
    insp = inspect(engine)
    existing = set(insp.get_table_names())
    problems: list[str] = []

    for table in Base.metadata.sorted_tables:
        if table.name not in existing:
            problems.append(f"缺表: {table.name}")
            continue
        db_cols = {c["name"]: c for c in insp.get_columns(table.name)}
        model_cols = {c.name: c for c in table.columns}
        for name in sorted(set(model_cols) - set(db_cols)):
            problems.append(f"{table.name} 缺列: {name}")
        for name in sorted(set(db_cols) - set(model_cols)):
            problems.append(f"{table.name} 多列: {name}")
        for name in sorted(set(db_cols) & set(model_cols)):
            db_nullable = bool(db_cols[name]["nullable"])
            model_nullable = bool(model_cols[name].nullable)
            if db_nullable != model_nullable:
                problems.append(f"{table.name}.{name} nullable 不一致: db={db_nullable} model={model_nullable}")

    total = len(Base.metadata.sorted_tables)
    if problems:
        print(f"SCHEMA MISMATCH ({len(problems)}) over {total} tables")
        for p in problems:
            print(" -", p)
        return 1
    print(f"SCHEMA OK: {total} tables, columns/nullable 与 ORM 模型一致 ({settings.database_url})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
