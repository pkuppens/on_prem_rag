import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

_logger = logging.getLogger(__name__)

import bcrypt as _bcrypt
from authlib.integrations.starlette_client import OAuth
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from .database import SessionLocal, init_db
from .models import Session as DBSession
from .models import User
from .roles import may_manage_users, parse_roles, validate_roles
from .schemas import AdminUserCreate, RolesUpdate, TokenOut, UserCreate, UserOut

ACCESS_TIMEOUT = timedelta(minutes=30)
SERVER_DEBUG = os.getenv("SERVER_DEBUG", "False").lower() == "true"

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

# OAuth2 setup for external providers
oauth = OAuth()

# Google OAuth2 configuration
if os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"):
    oauth.register(
        name="google",
        client_id=os.getenv("GOOGLE_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        authorize_url="https://accounts.google.com/o/oauth2/auth",
        access_token_url="https://oauth2.googleapis.com/token",
        client_kwargs={
            "scope": "openid email profile",
        },
    )

# Microsoft OAuth2 configuration
if os.getenv("MICROSOFT_CLIENT_ID") and os.getenv("MICROSOFT_CLIENT_SECRET"):
    tenant_id = os.getenv("MICROSOFT_TENANT_ID", "common")
    oauth.register(
        name="microsoft",
        client_id=os.getenv("MICROSOFT_CLIENT_ID"),
        client_secret=os.getenv("MICROSOFT_CLIENT_SECRET"),
        authorize_url=f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/authorize",
        access_token_url=f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token",
        client_kwargs={
            "scope": "openid profile email",
        },
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize database
    init_db()
    yield


app = FastAPI(title="Auth Service", lifespan=lifespan)

# Add CORS middleware to allow cross-origin requests from test app
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8002", "http://localhost:5173"],  # Test app and React dev server
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add session middleware for OAuth2 flows.
# SESSION_SECRET_KEY must be set explicitly in production.  If missing or using the
# insecure placeholder, a per-process random key is generated.  This means all
# OAuth2 sessions are lost on restart and is NOT suitable for production.
_SESSION_SECRET_PLACEHOLDER = "your-secret-key-change-this"
_session_secret_key = os.getenv("SESSION_SECRET_KEY", "")
if not _session_secret_key or _session_secret_key == _SESSION_SECRET_PLACEHOLDER:
    _logger.warning(
        "SESSION_SECRET_KEY is not set or uses the insecure placeholder value. "
        "A random key has been generated — all OAuth2 sessions will be lost on restart. "
        "Set SESSION_SECRET_KEY to a stable secret in production "
        '(generate with: python -c "import secrets; print(secrets.token_urlsafe(32))").'
    )
    _session_secret_key = secrets.token_urlsafe(32)
app.add_middleware(SessionMiddleware, secret_key=_session_secret_key)


def start_server() -> None:
    import uvicorn

    # Configure uvicorn logging to include timestamps
    log_config = uvicorn.config.LOGGING_CONFIG
    log_config["formatters"]["default"]["fmt"] = "%(asctime)s.%(msecs)03d %(levelprefix)s %(message)s"
    log_config["formatters"]["default"]["datefmt"] = "%Y-%m-%d %H:%M:%S"
    log_config["formatters"]["access"]["fmt"] = (
        '%(asctime)s.%(msecs)03d INFO:     %(client_addr)s - "%(request_line)s" %(status_code)s'
    )
    log_config["formatters"]["access"]["datefmt"] = "%Y-%m-%d %H:%M:%S"

    uvicorn.run("backend.auth_service.main:app", host="0.0.0.0", port=8001, reload=True, log_config=log_config)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_password_hash(password: str) -> str:
    """Return a bcrypt hash of *password* (unique salt per call, work-factor 12)."""
    return _bcrypt.hashpw(password.encode(), _bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    """Return True if *password* matches the stored bcrypt *hashed* value."""
    return _bcrypt.checkpw(password.encode(), hashed.encode())


def create_session(db: Session, user: User) -> DBSession:
    session = DBSession(user=user)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def get_current_user(db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)) -> User:
    session = db.query(DBSession).filter(DBSession.token == token).first()
    # DB stores naive UTC; use naive UTC for comparison
    _now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not session or _now - session.last_active > ACCESS_TIMEOUT:
        if session:
            db.delete(session)
            db.commit()
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    session.last_active = _now
    db.commit()
    return session.user


@app.post("/register", response_model=UserOut)
def register(user_in: UserCreate, db: Session = Depends(get_db)) -> User:
    if db.query(User).filter(User.username == user_in.username).first():
        raise HTTPException(status_code=400, detail="Username already registered")
    user = User(username=user_in.username, email=user_in.email, password_hash=get_password_hash(user_in.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.post("/login", response_model=TokenOut)
def login(form: UserCreate, db: Session = Depends(get_db)) -> TokenOut:
    user = db.query(User).filter(User.username == form.username).first()
    # Users from an external identity provider have no password hash
    if not user or not user.password_hash or not verify_password(form.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    session = create_session(db, user)
    return TokenOut(token=session.token)


@app.post("/logout")
def logout(db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)) -> None:
    session = db.query(DBSession).filter(DBSession.token == token).first()
    if session:
        db.delete(session)
        db.commit()


@app.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if not may_manage_users(current_user.roles or ""):
        raise HTTPException(status_code=403, detail="Only an administrator may manage users")
    return current_user


def _checked_roles(text: str) -> str:
    names = parse_roles(text)
    problem = validate_roles(names)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    return ",".join(dict.fromkeys(names))


def _user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="No such user")
    return user


def _must_keep_an_admin(db: Session, user: User, new_roles: str | None) -> None:
    """Refuse a change that would leave no user able to manage users."""
    others = [u for u in db.query(User).filter(User.id != user.id).all() if may_manage_users(u.roles or "")]
    if not others and (new_roles is None or not may_manage_users(new_roles)):
        raise HTTPException(status_code=409, detail="This would leave no administrator")


@app.get("/admin/users", response_model=list[UserOut])
def admin_list_users(db: Session = Depends(get_db), _: User = Depends(require_admin)) -> list[User]:
    return db.query(User).order_by(User.id).all()


@app.post("/admin/users", response_model=UserOut, status_code=201)
def admin_create_user(user_in: AdminUserCreate, db: Session = Depends(get_db), _: User = Depends(require_admin)) -> User:
    roles = _checked_roles(user_in.roles)
    if db.query(User).filter(User.username == user_in.username).first():
        raise HTTPException(status_code=400, detail="Username already registered")
    user = User(username=user_in.username, email=user_in.email, password_hash=get_password_hash(user_in.password), roles=roles)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.put("/admin/users/{user_id}/roles", response_model=UserOut)
def admin_set_roles(user_id: int, update: RolesUpdate, db: Session = Depends(get_db), _: User = Depends(require_admin)) -> User:
    user = _user_or_404(db, user_id)
    roles = _checked_roles(update.roles)
    _must_keep_an_admin(db, user, roles)
    user.roles = roles
    db.commit()
    db.refresh(user)
    return user


@app.delete("/admin/users/{user_id}", status_code=204)
def admin_delete_user(user_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)) -> None:
    user = _user_or_404(db, user_id)
    _must_keep_an_admin(db, user, None)
    for session in list(user.sessions):
        db.delete(session)
    db.delete(user)
    db.commit()


def sign_in_external_user(db: Session, user_info: dict) -> dict:
    """Return a new session for the account of a provider identity, creating the account on first sign-in.

    An account with a password is never taken over: its e-mail address was not verified at registration, so it does not
    prove that the account and the provider identity belong to the same person.
    """
    email = user_info["email"]
    user = db.query(User).filter(User.email == email).first()
    if user and user.password_hash:
        raise HTTPException(status_code=409, detail="This e-mail address belongs to a password account. Sign in with the password.")

    if not user:
        username = user_info.get("name") or email.split("@")[0]
        if db.query(User).filter(User.username == username).first():
            username = email  # display names are not unique, e-mail addresses are
        # Provider users have no local password
        user = User(username=username, email=email, password_hash=None, roles="user")
        db.add(user)
        db.commit()
        db.refresh(user)

    session = create_session(db, user)
    return {"status": "success", "token": session.token, "user": {"username": user.username, "email": user.email}}


@app.get("/oauth/google")
async def oauth_google(request: Request):
    """Initiate Google OAuth2 authentication flow."""
    if "google" not in oauth._clients:
        raise HTTPException(
            status_code=501,
            detail="Google OAuth2 not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET environment variables.",
        )

    redirect_uri = request.url_for("google_callback")
    return await oauth.google.authorize_redirect(request, redirect_uri)


@app.get("/oauth/google/callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    """Handle Google OAuth2 callback and create user session."""
    if "google" not in oauth._clients:
        raise HTTPException(status_code=501, detail="Google OAuth2 not configured")

    try:
        token = await oauth.google.authorize_access_token(request)
        user_info = token.get("userinfo")

        if not user_info or not user_info.get("email"):
            raise HTTPException(status_code=400, detail="Failed to get user information from Google")
    except Exception as e:
        error_detail = f"Google authentication failed: {str(e)}" if SERVER_DEBUG else "Google authentication failed"
        raise HTTPException(status_code=401, detail=error_detail) from e

    return sign_in_external_user(db, user_info)


@app.get("/oauth/outlook")
async def oauth_outlook(request: Request):
    """Initiate Microsoft OAuth2 authentication flow."""
    if "microsoft" not in oauth._clients:
        raise HTTPException(
            status_code=501,
            detail="Microsoft OAuth2 not configured. Set MICROSOFT_CLIENT_ID and MICROSOFT_CLIENT_SECRET environment variables.",
        )

    redirect_uri = request.url_for("outlook_callback")
    return await oauth.microsoft.authorize_redirect(request, redirect_uri)


@app.get("/oauth/outlook/callback")
async def outlook_callback(request: Request, db: Session = Depends(get_db)):
    """Handle Microsoft OAuth2 callback and create user session."""
    if "microsoft" not in oauth._clients:
        raise HTTPException(status_code=501, detail="Microsoft OAuth2 not configured")

    try:
        token = await oauth.microsoft.authorize_access_token(request)
        user_info = token.get("userinfo")

        if not user_info or not user_info.get("email"):
            raise HTTPException(status_code=400, detail="Failed to get user information from Microsoft")
    except Exception as e:
        error_detail = f"Microsoft authentication failed: {str(e)}" if SERVER_DEBUG else "Microsoft authentication failed"
        raise HTTPException(status_code=401, detail=error_detail) from e

    return sign_in_external_user(db, user_info)


@app.get("/oauth/providers")
def get_oauth_providers():
    """Get list of configured OAuth2 providers."""
    providers = []
    if "google" in oauth._clients:
        providers.append({"name": "google", "url": "/oauth/google"})
    if "microsoft" in oauth._clients:
        providers.append({"name": "microsoft", "url": "/oauth/outlook"})
    return {"providers": providers}


if __name__ == "__main__":
    start_server()
