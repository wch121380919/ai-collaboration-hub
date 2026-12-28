"""Auth router: login with username/password, returns a JWT."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import security
from ..database import get_db
from ..deps import get_current_user
from ..models import User
from ..schemas import LoginRequest, LoginResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username).first()
    if user is None or not security.verify_password(payload.password, user.salt,
                                                    user.password_hash):
        raise HTTPException(401, "invalid username or password")
    return LoginResponse(access_token=security.create_jwt(user.username, user.role),
                         username=user.username)


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"username": user.username, "role": user.role}
