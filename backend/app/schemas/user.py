from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=100)
    bio: str | None = Field(default=None, max_length=500)
    profile_picture_url: str | None = Field(default=None, max_length=500)


class ProfileResponse(BaseModel):
    user_id: int
    full_name: str
    username: str
    bio: str | None
    profile_picture_url: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserSearchResult(BaseModel):
    user_id: int
    full_name: str
    username: str
    profile_picture_url: str | None
