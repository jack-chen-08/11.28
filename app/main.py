from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.core.errors import AppError, app_error_handler, unhandled_handler
from app.core.logging import setup_logging
from app.db.base import Base
from app.db.session import engine
from app.routers import academy_applications, dev_seed, health, ops

setup_logging(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.auto_create:
        import app.models  # noqa: F401  注册模型到 Base.metadata

        Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, unhandled_handler)
app.include_router(health.router)
app.include_router(academy_applications.router)
app.include_router(ops.router)
if settings.mock_mode:
    app.include_router(dev_seed.router)
