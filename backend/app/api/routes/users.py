from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.profile import UserProfile
from app.schemas.user import (
    ProfileUpdateRequest,
    ProfileResponse,
    UserSearchResult
)

router = APIRouter()


@router.get("/search", response_model=list[UserSearchResult])
def search_users(
    q: str = Query(default="", max_length=32),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    search_text = q.strip()

    if not search_text:
        return []

    search_pattern = f"%{search_text}%"

    results = (
        db.query(User, UserProfile)
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .filter(
            User.id != current_user.id,
            or_(
                User.username.ilike(search_pattern),
                User.full_name.ilike(search_pattern)
            )
        )
        .order_by(User.full_name.asc())
        .limit(20)
        .all()
    )

    return [
        {
            "user_id": user.id,
            "full_name": user.full_name,
            "username": user.username,
            "profile_picture_url": profile.profile_picture_url if profile else None
        }
        for user, profile in results
    ]


@router.get("/me", response_model=ProfileResponse)
def get_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    profile = db.query(UserProfile).filter(
        UserProfile.user_id == current_user.id
    ).first()

    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    return {
        "user_id": current_user.id,
        "full_name": current_user.full_name,
        "username": current_user.username,
        "bio": profile.bio,
        "profile_picture_url": profile.profile_picture_url,
        "created_at": current_user.created_at
    }


@router.patch("/me", response_model=ProfileResponse)
def update_profile(
    data: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    profile = db.query(UserProfile).filter(
        UserProfile.user_id == current_user.id
    ).first()

    if not profile:
        profile = UserProfile(user_id=current_user.id)
        db.add(profile)

    changes = data.model_dump(exclude_unset=True)

    if "full_name" in changes:
        if changes["full_name"] is None or not changes["full_name"].strip():
            raise HTTPException(status_code=400, detail="Full name cannot be empty")
        current_user.full_name = changes["full_name"].strip()

    if "bio" in changes:
        profile.bio = changes["bio"]

    if "profile_picture_url" in changes:
        profile.profile_picture_url = changes["profile_picture_url"]

    db.commit()
    db.refresh(profile)
    db.refresh(current_user)

    return {
        "user_id": current_user.id,
        "full_name": current_user.full_name,
        "username": current_user.username,
        "bio": profile.bio,
        "profile_picture_url": profile.profile_picture_url,
        "created_at": current_user.created_at
    }
