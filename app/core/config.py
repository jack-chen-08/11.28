"""应用配置：全部从环境变量读，代码里不留密钥（工单《统一技术约定》）。"""
import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass
class Settings:
    app_name: str = os.getenv("APP_NAME", "order-1953")
    env: str = os.getenv("APP_ENV", "local")
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql+psycopg://app:app@localhost:5432/app"
    )
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    # 外部依赖未就绪时统一走桩：README 标注对接点与切换开关（验收项要求）
    mock_mode: bool = _bool("MOCK_MODE", True)
    # 默认 0：表一律由 alembic 迁移建出；只有显式 AUTO_CREATE=1 才 create_all（仅本地应急）
    auto_create: bool = _bool("AUTO_CREATE", False)
    # 上传网关（对象存储）未就绪时只落元数据，切 0 后走 STORAGE_ENDPOINT
    storage_endpoint: str = os.getenv("STORAGE_ENDPOINT", "")
    # 线索同步消费端（招商线索）；空 = 落本地表由消费者轮询
    lead_sync_url: str = os.getenv("LEAD_SYNC_URL", "")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    # —— 本单硬约束，写死在配置里，测试与接口共用同一份 ——
    max_attachments: int = _int("MAX_ATTACHMENTS", 5)              # 附件 ≤5 个
    max_attachment_bytes: int = _int("MAX_ATTACHMENT_BYTES", 20 * 1024 * 1024)  # 每个 ≤20MB
    allowed_attachment_ext: tuple[str, ...] = tuple(
        e.strip().lower()
        for e in os.getenv("ALLOWED_ATTACHMENT_EXT", "pdf,jpg,png,pptx").split(",")
        if e.strip()
    )
    # 训练营申请待办的接收角色
    course_operator_role: str = os.getenv("COURSE_OPERATOR_ROLE", "course_operator")
    extra: dict = field(default_factory=dict)


settings = Settings()
