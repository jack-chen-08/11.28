"""小程序用户鉴权（S3-MINI 会员小程序 v1 的会话令牌）。

真实环境：微信登录后由 S3-MINI 颁发会话令牌，本服务只做「令牌 → 用户」解析。
MOCK_MODE=1 时直接接受 `mini_<user_id>`，方便本地与联调自测。
非会员未完成手机号授权 → 403 PHONE_AUTH_REQUIRED（前端据此拉起授权弹窗）。
"""
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import raise_phone_auth_required, raise_unauthorized
from app.db.session import get_session
from app.models.academy import MiniUser


def _token(authorization: str | None, x_mini_user: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(None, 1)[1].strip()
    return x_mini_user


def current_user(
    authorization: str | None = Header(default=None),
    x_mini_user: str | None = Header(default=None),
    db: Session = Depends(get_session),
) -> MiniUser:
    token = _token(authorization, x_mini_user)
    if not token:
        raise_unauthorized("mini program login required")

    if settings.mock_mode:
        token = token[5:] if token.startswith("mini_") else token
        user = db.get(MiniUser, token)
        if user is None:
            raise_unauthorized("unknown mini user")
    else:
        # 对接点：S3-MINI 会话校验接口。未就绪期间保持 MOCK_MODE=1。
        raise_unauthorized("session verification is not wired yet (set MOCK_MODE=1)")

    if not user.phone:
        raise_phone_auth_required()
    return user
