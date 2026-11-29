from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ... import audit
from ...auth import authenticate, create_token, current_user
from ...database import get_db
from ...models import User
from ...schemas.auth import LoginRequest, TokenResponse, UserRead

router = APIRouter()


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = authenticate(db, body.username, body.password)
    if user is None:
        audit.record(db, entity_type="user", entity_id=body.username[:64], action="login_failed")
        db.commit()
        raise HTTPException(401, "Invalid username or password", headers={"WWW-Authenticate": "Bearer"})
    token, expires = create_token(user)
    audit.record(db, entity_type="user", entity_id=user.id, action="login", actor=user.username,
                 actor_role=user.role.value)
    db.commit()
    return TokenResponse(access_token=token, expires_in=expires, user=UserRead.model_validate(user))


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(current_user)):
    return user
