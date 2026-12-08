from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict

class RegisterIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=80)
    username: str = Field(min_length=2, max_length=40, pattern=r"^.*\+.*$")
    password: str = Field(min_length=8, max_length=128)

class LoginIn(BaseModel):
    username: str
    password: str

class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"

class UserOut(BaseModel):
    id: int
    full_name: str
    username: str
    bio: str = ""
    avatar_url: str | None = None
    model_config = ConfigDict(from_attributes=True)

class ProfileUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=80)
    bio: str = Field(default="", max_length=160)
    avatar_url: str | None = Field(default=None, max_length=500)

class MessageIn(BaseModel):
    recipient_username: str
    body: str = Field(min_length=1, max_length=4000)

class MessageOut(BaseModel):
    id: int
    sender_id: int
    recipient_id: int
    body: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)
