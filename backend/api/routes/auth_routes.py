from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from database.db import get_db
from database.models import UserModel

from service.auth_service import (
    security,
    UserCreate,
    UserLogin,
    Token,
    UserResponse,
    register_user,
    login_user,
    refresh_user_token,
    get_current_user,
    delete_current_user
)

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    user_data: UserCreate,
    db: Session = Depends(get_db)
):
    return register_user(user_data, db)


@router.post("/login", response_model=Token)
def login(
    login_data: UserLogin,
    db: Session = Depends(get_db)
):
    return login_user(login_data, db)


@router.post("/refresh", response_model=Token)
def refresh_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    return refresh_user_token(credentials, db)


@router.get("/me", response_model=UserResponse)
def get_my_profile(
    current_user: UserModel = Depends(get_current_user)
):
    return current_user


@router.get("/protected")
def protected_route(
    current_user: UserModel = Depends(get_current_user)
):
    return {
        "message": f"Hello {current_user.full_name}",
        "email": current_user.email,
        "phone_number": current_user.phone_number
    }


@router.delete("/delete-account")
def delete_account(
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return delete_current_user(current_user, db)