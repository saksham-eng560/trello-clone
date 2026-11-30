from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError

from app import auth
from app.auth import CurrentUser
from app.db import SessionDep
from app.errors import conflict
from app.models import User
from app.ratelimit import limiter
from app.schemas import LoginBody, SignupBody, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


# slowapi needs `request` in the signature and its decorator *below* the route's.
@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
def signup(request: Request, response: Response, body: SignupBody, session: SessionDep):
    """Create an account and log it in."""
    user = User(email=body.email, password_hash=auth.hash_password(body.password))
    session.add(user)
    try:
        session.flush()  # the unique email index decides, even for two signups at once
    except IntegrityError:
        raise conflict("An account with this email already exists") from None
    token = auth.start_session(session, user)
    session.commit()
    auth.set_session_cookie(response, request, token)
    return user


@router.post("/login", response_model=UserOut)
@limiter.limit("10/minute")
def login(request: Request, response: Response, body: LoginBody, session: SessionDep):
    user = auth.authenticate(session, body.email, body.password)
    if user is None:  # one message for both cases, so emails cannot be probed
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    token = auth.start_session(session, user)
    session.commit()
    auth.set_session_cookie(response, request, token)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, session: SessionDep):
    """Revoke this browser's session. Safe to call when already logged out."""
    token = request.cookies.get(auth.COOKIE_NAME)
    if token:
        auth.end_session(session, token)
        session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    auth.clear_session_cookie(response, request)
    return response


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user
