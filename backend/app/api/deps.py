from collections.abc import Generator
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pydantic import ValidationError
from sqlmodel import Session

from app.core import security
from app.core.config import settings
from app.core.db import engine
from app.models import TokenPayload, User

reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/login/access-token"
)


def get_db() -> Generator[Session]:
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_db)]
TokenDep = Annotated[str, Depends(reusable_oauth2)]


def get_current_user(session: SessionDep, token: TokenDep) -> User:
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[security.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
    except InvalidTokenError, ValidationError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录凭证无效，请重新登录",
        )
    user = session.get(User, token_data.sub)
    if not user or not user.is_active or user.credential_version != token_data.credential_version:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_current_user_for_update(session: SessionDep, token: TokenDep) -> User:
    return lock_credential_user(session=session, token=token)


def lock_credential_user(
    *, session: Session, token: str, target_id: UUID | None = None,
) -> User:
    user = get_current_user(session=session, token=token)
    version = user.credential_version
    # All multi-user credential writes acquire rows in the same UUID order.
    user_ids = {user.id}
    if target_id is not None:
        user_ids.add(target_id)
    for user_id in sorted(user_ids):
        locked_user = session.get(User, user_id, populate_existing=True, with_for_update=True)
        if user_id == user.id and locked_user is None:
            raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    if not user.is_active or user.credential_version != version:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录")
    return user


CredentialUser = Annotated[User, Depends(get_current_user_for_update)]


def require_business_user(current_user: CurrentUser) -> User:
    if current_user.must_change_password:
        raise HTTPException(status_code=403, detail="必须先修改密码")
    return current_user


BusinessUser = Annotated[User, Depends(require_business_user)]


def owned_shipment(session: Session, actor: User, shipment_id: UUID):
    from app.domain.shipments.service import owned_shipment as resolve

    return resolve(session, actor, shipment_id)


def get_current_active_superuser(current_user: BusinessUser) -> User:
    if not current_user.is_superuser:
        raise HTTPException(
            status_code=403, detail="The user doesn't have enough privileges"
        )
    return current_user


def get_credential_superuser(current_user: CredentialUser) -> User:
    return get_current_active_superuser(
        current_user=require_business_user(current_user=current_user)
    )


def get_admin_user_for_update(
    user_id: UUID, session: SessionDep, token: TokenDep,
) -> User:
    current_user = lock_credential_user(
        session=session, token=token, target_id=user_id,
    )
    return get_credential_superuser(current_user=current_user)
