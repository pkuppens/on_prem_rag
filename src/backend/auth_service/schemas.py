from pydantic import BaseModel


class UserCreate(BaseModel):
    username: str
    email: str | None = None
    password: str


class AdminUserCreate(UserCreate):
    """A user created by an administrator, who also chooses the roles."""

    roles: str = "user"


class RolesUpdate(BaseModel):
    roles: str


class UserOut(BaseModel):
    id: int
    username: str
    email: str | None
    roles: str

    class Config:
        from_attributes = True


class TokenOut(BaseModel):
    token: str


class OAuthRedirect(BaseModel):
    url: str
