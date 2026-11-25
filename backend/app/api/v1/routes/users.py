import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.exceptions import BadRequestError, NotFoundError
from app.db.session import get_db
from app.models import User
from app.repositories import UserRepository
from app.schemas import AdminUserUpdate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserRead)
def read_me(user: User = Depends(get_current_user)) -> User:
    return user


@router.patch("/me", response_model=UserRead)
def update_me(body: UserUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    db.commit()
    return user


@router.get("", response_model=list[UserRead], dependencies=[Depends(require_admin)])
def list_users(
    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)
) -> list[User]:
    return list(UserRepository(db).list(offset, limit))


@router.patch("/{user_id}", response_model=UserRead)
def admin_update_user(
    user_id: uuid.UUID,
    body: AdminUserUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> User:
    target = UserRepository(db).get(user_id)
    if target is None:
        raise NotFoundError("User not found")
    if target.id == admin.id and (body.role not in (None, admin.role) or body.is_active is False):
        raise BadRequestError("Administrators cannot demote or deactivate themselves")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(target, field, value)
    db.commit()
    return target
