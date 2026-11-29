from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt_verifier import get_jwt_verifier
from app.auth.rate_limit import enforce_rate_limit
from app.modules.shops.models import ShopMembership
from app.modules.shops.repository import get_membership

bearer = HTTPBearer(auto_error=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


async def get_user_id(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_id = await get_jwt_verifier().verify(credentials.credentials)
    await enforce_rate_limit(request, user_id)
    return user_id


async def get_shop_membership(
    shop_id: UUID,
    user_id: str = Depends(get_user_id),
    session: AsyncSession = Depends(get_session),
) -> ShopMembership:
    membership = await get_membership(session, shop_id, user_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="Shop not found")
    return membership
