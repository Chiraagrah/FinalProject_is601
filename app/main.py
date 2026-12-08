"""
FastAPI Main Application Module

This module defines the main FastAPI application, including:
- Application initialization and configuration
- API endpoints for user authentication with email two-step verification (OTP)
- API endpoints for the user's profile and password changes
- API endpoints for calculation management (BREAD operations)
- A usage report endpoint (calculation statistics)
- Web routes for HTML templates
- Database table creation on startup

The application follows a RESTful API design with proper separation of concerns:
- Routes handle HTTP requests and responses
- Models define database structure
- Schemas validate request/response data
- Dependencies handle authentication and database sessions
"""

from contextlib import asynccontextmanager  # Used for startup/shutdown events
from datetime import datetime, timezone
from uuid import UUID  # For type validation of UUIDs in path parameters
from typing import List

# FastAPI imports
from fastapi import FastAPI, Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles  # For serving static files (CSS, JS)
from fastapi.templating import Jinja2Templates  # For HTML templates

from sqlalchemy.orm import Session  # SQLAlchemy database session

import uvicorn  # ASGI server for running FastAPI apps

# Application imports
from app.auth.dependencies import get_current_active_user  # Authentication dependency
from app.auth.otp import (
    OTPError,
    create_login_challenge,
    mask_email,
    resend_login_challenge,
    send_login_otp_email,
    verify_login_challenge,
)
from app.core.config import settings
from app.models.calculation import Calculation  # Database model for calculations
from app.models.user import User  # Database model for users
from app.schemas.calculation import CalculationBase, CalculationResponse, CalculationUpdate  # API request/response schemas
from app.schemas.otp import LoginChallengeResponse, OTPResendRequest, OTPVerifyRequest
from app.schemas.report import CalculationSummary
from app.schemas.token import TokenResponse  # API token schema
from app.schemas.user import (  # User schemas
    MessageResponse,
    PasswordUpdate,
    UserCreate,
    UserLogin,
    UserResponse,
    UserUpdate,
)
from app.services.email import EmailDeliveryError
from app.services.reports import compute_summary
from app.database import Base, get_db, engine  # Database connection


# ------------------------------------------------------------------------------
# Create tables on startup using the lifespan event
# ------------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager for FastAPI.
    
    This runs when the application starts and creates all database tables
    defined in SQLAlchemy models. It's an alternative to using Alembic
    for simpler applications.
    
    Args:
        app: FastAPI application instance
    """
    print("Creating tables...")
    Base.metadata.create_all(bind=engine)
    print("Tables created successfully!")
    yield  # This is where application runs
    # Cleanup code would go here (after yield), but we don't need any

# Initialize the FastAPI application with metadata and lifespan
app = FastAPI(
    title="Calculations API",
    description="API for managing calculations",
    version="1.0.0",
    lifespan=lifespan  # Pass our lifespan context manager
)

# ------------------------------------------------------------------------------
# Static Files and Templates Configuration
# ------------------------------------------------------------------------------
# Mount the static files directory for serving CSS, JS, and images
app.mount("/static", StaticFiles(directory="static"), name="static")

# Set up Jinja2 templates directory for HTML rendering
templates = Jinja2Templates(directory="templates")


# ------------------------------------------------------------------------------
# Web (HTML) Routes
# ------------------------------------------------------------------------------
# Our web routes use HTML responses with Jinja2 templates
# These provide a user-friendly web interface alongside the API

@app.get("/", response_class=HTMLResponse, tags=["web"])
def read_index(request: Request):
    """
    Landing page.
    
    Displays the welcome page with links to register and login.
    """
    return templates.TemplateResponse(request=request, name="index.html")

@app.get("/login", response_class=HTMLResponse, tags=["web"])
def login_page(request: Request):
    """
    Login page.
    
    Displays a form for users to enter credentials and log in.
    """
    return templates.TemplateResponse(request=request, name="login.html")

@app.get("/register", response_class=HTMLResponse, tags=["web"])
def register_page(request: Request):
    """
    Registration page.
    
    Displays a form for new users to create an account.
    """
    return templates.TemplateResponse(request=request, name="register.html")

@app.get("/dashboard", response_class=HTMLResponse, tags=["web"])
def dashboard_page(request: Request):
    """
    Dashboard page, listing calculations & new calculation form.
    
    This is the main interface after login, where users can:
    - See all their calculations
    - Create a new calculation
    - Access links to view/edit/delete calculations
    
    JavaScript in this page calls the API endpoints to fetch and display data.
    """
    return templates.TemplateResponse(request=request, name="dashboard.html")

@app.get("/dashboard/view/{calc_id}", response_class=HTMLResponse, tags=["web"])
def view_calculation_page(request: Request, calc_id: str):
    """
    Page for viewing a single calculation (Read).
    
    Part of the BREAD (Browse, Read, Edit, Add, Delete) pattern:
    - This is the Read page
    
    Args:
        request: The FastAPI request object (required by Jinja2)
        calc_id: UUID of the calculation to view
        
    Returns:
        HTMLResponse: Rendered template with calculation ID passed to frontend
    """
    return templates.TemplateResponse(request=request, name="view_calculation.html", context={"calc_id": calc_id})

@app.get("/dashboard/edit/{calc_id}", response_class=HTMLResponse, tags=["web"])
def edit_calculation_page(request: Request, calc_id: str):
    """
    Page for editing a calculation (Update).
    
    Part of the BREAD (Browse, Read, Edit, Add, Delete) pattern:
    - This is the Edit page
    
    Args:
        request: The FastAPI request object (required by Jinja2)
        calc_id: UUID of the calculation to edit
        
    Returns:
        HTMLResponse: Rendered template with calculation ID passed to frontend
    """
    return templates.TemplateResponse(request=request, name="edit_calculation.html", context={"calc_id": calc_id})


@app.get("/profile", response_class=HTMLResponse, tags=["web"])
def profile_page(request: Request):
    """
    Profile page.

    Lets the signed-in user update their name, username and email,
    and change their password. Data is loaded via the /users/me API.
    """
    return templates.TemplateResponse(request=request, name="profile.html")


# ------------------------------------------------------------------------------
# Health Endpoint
# ------------------------------------------------------------------------------
@app.get("/health", tags=["health"])
def read_health():
    """Health check."""
    return {"status": "ok"}


# ------------------------------------------------------------------------------
# User Registration Endpoint
# ------------------------------------------------------------------------------
@app.post(
    "/auth/register", 
    response_model=UserResponse, 
    status_code=status.HTTP_201_CREATED,
    tags=["auth"]
)
def register(user_create: UserCreate, db: Session = Depends(get_db)):
    """
    Create a new user account.
    """
    user_data = user_create.model_dump(exclude={"confirm_password"})
    try:
        user = User.register(db, user_data)
        db.commit()
        db.refresh(user)
        return user
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


# ------------------------------------------------------------------------------
# User Login Endpoints (two-step: password, then emailed code)
# ------------------------------------------------------------------------------
def _challenge_response(otp, user: User, message: str) -> LoginChallengeResponse:
    return LoginChallengeResponse(
        otp_required=True,
        challenge_id=otp.id,
        email_hint=mask_email(user.email),
        expires_at=otp.expires_at,
        resend_available_in=settings.OTP_RESEND_COOLDOWN_SECONDS,
        message=message,
    )


def _otp_http_error(exc: OTPError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@app.post("/auth/login", response_model=LoginChallengeResponse, tags=["auth"])
def login_json(user_login: UserLogin, db: Session = Depends(get_db)):
    """
    Step 1 of 2: check username/email and password.

    On success no tokens are returned. A one-time code is emailed to the user
    and the response contains a `challenge_id` to send to `/auth/verify-otp`.
    """
    user = User.verify_credentials(db, user_login.username, user_login.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    otp, code = create_login_challenge(db, user)
    try:
        send_login_otp_email(user, code)
    except EmailDeliveryError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    db.commit()
    db.refresh(otp)

    return _challenge_response(otp, user, f"A verification code was sent to {mask_email(user.email)}")


@app.post("/auth/verify-otp", response_model=TokenResponse, tags=["auth"])
def verify_otp(payload: OTPVerifyRequest, db: Session = Depends(get_db)):
    """
    Step 2 of 2: verify the emailed code and receive the access/refresh tokens.
    """
    try:
        user = verify_login_challenge(db, payload.challenge_id, payload.otp)
    except OTPError as exc:
        raise _otp_http_error(exc)

    auth_result = User.issue_tokens(db, user)
    db.commit()  # persists consumed_at + last_login

    expires_at = auth_result["expires_at"]
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    return TokenResponse(
        access_token=auth_result["access_token"],
        refresh_token=auth_result["refresh_token"],
        token_type="bearer",
        expires_at=expires_at,
        user_id=user.id,
        username=user.username,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        is_active=user.is_active,
        is_verified=user.is_verified
    )


@app.post("/auth/resend-otp", response_model=LoginChallengeResponse, tags=["auth"])
def resend_otp(payload: OTPResendRequest, db: Session = Depends(get_db)):
    """
    Send a new code for a pending login (rate limited and capped).
    """
    try:
        otp, code = resend_login_challenge(db, payload.challenge_id)
    except OTPError as exc:
        raise _otp_http_error(exc)

    user = otp.user
    try:
        send_login_otp_email(user, code)
    except EmailDeliveryError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    db.commit()
    db.refresh(otp)

    return _challenge_response(otp, user, f"A new verification code was sent to {mask_email(user.email)}")


@app.post("/auth/token", tags=["auth"])
def login_form(form_data: OAuth2PasswordRequestForm = Depends()):
    """
    OAuth2 password-form login (used by Swagger's Authorize dialog).

    Disabled: a password alone is not enough because every login needs the
    emailed code. Use `/auth/login` then `/auth/verify-otp`, and paste the
    returned `access_token` into the Authorize dialog.
    """
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Two-step verification is required. Use /auth/login, then /auth/verify-otp.",
    )


# ------------------------------------------------------------------------------
# Profile Endpoints
# ------------------------------------------------------------------------------
@app.get("/users/me", response_model=UserResponse, tags=["profile"])
def read_profile(current_user: User = Depends(get_current_active_user)):
    """Return the signed-in user's profile."""
    return current_user


@app.put("/users/me", response_model=UserResponse, tags=["profile"])
def update_profile(
    profile_update: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Update first/last name, username and email.

    Changing the email requires `current_password`, because login codes are
    sent there: a stolen session must not be able to redirect them.
    """
    changes = profile_update.model_dump(exclude_unset=True, exclude={"current_password"})
    changes = {k: v for k, v in changes.items() if v is not None}

    if "email" in changes and changes["email"].lower() != current_user.email.lower():
        if not profile_update.current_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is required to change your email address",
            )
        if not current_user.verify_password(profile_update.current_password):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect",
            )

    try:
        current_user.update_profile(db, **changes)
        db.commit()
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    db.refresh(current_user)
    return current_user


@app.post("/users/me/change-password", response_model=MessageResponse, tags=["profile"])
def change_password(
    password_update: PasswordUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Change the password (stored as a new bcrypt hash).

    Every existing session is signed out: tokens issued before the change
    are rejected, so the user must log in again (with a new emailed code).
    """
    try:
        current_user.change_password(password_update.current_password, password_update.new_password)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    db.commit()
    return MessageResponse(message="Password updated successfully. Please sign in again.")


# ------------------------------------------------------------------------------
# Reports Endpoint
# ------------------------------------------------------------------------------
@app.get("/reports/summary", response_model=CalculationSummary, tags=["reports"])
def calculation_summary(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Usage statistics for the signed-in user's calculations: totals, counts per
    operation, averages, result range, and the most recent calculations.
    """
    calculations = db.query(Calculation).filter(Calculation.user_id == current_user.id).all()
    return compute_summary(calculations)


# ------------------------------------------------------------------------------
# Calculations Endpoints (BREAD)
# ------------------------------------------------------------------------------
# Create (Add) Calculation
@app.post(
    "/calculations",
    response_model=CalculationResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["calculations"],
)
def create_calculation(
    calculation_data: CalculationBase,
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Create a new calculation for the authenticated user.
    Automatically computes the 'result'.
    """
    try:
        new_calculation = Calculation.create(
            calculation_type=calculation_data.type,
            user_id=current_user.id,
            inputs=calculation_data.inputs,
        )
        new_calculation.result = new_calculation.get_result()

        db.add(new_calculation)
        db.commit()
        db.refresh(new_calculation)
        return new_calculation

    except ValueError as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


# Browse / List Calculations
@app.get("/calculations", response_model=List[CalculationResponse], tags=["calculations"])
def list_calculations(
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    List all calculations belonging to the current authenticated user.
    """
    calculations = (
        db.query(Calculation)
        .filter(Calculation.user_id == current_user.id)
        .order_by(Calculation.created_at.desc())
        .all()
    )
    return calculations


# Read / Retrieve a Specific Calculation by ID
@app.get("/calculations/{calc_id}", response_model=CalculationResponse, tags=["calculations"])
def get_calculation(
    calc_id: str,
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Retrieve a single calculation by its UUID, if it belongs to the current user.
    """
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")

    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")

    return calculation


# Edit / Update a Calculation
@app.put("/calculations/{calc_id}", response_model=CalculationResponse, tags=["calculations"])
def update_calculation(
    calc_id: str,
    calculation_update: CalculationUpdate,
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Update the inputs (and thus the result) of a specific calculation.
    """
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")

    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")

    if calculation_update.inputs is not None:
        calculation.inputs = calculation_update.inputs
        try:
            calculation.result = calculation.get_result()
        except ValueError as e:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    calculation.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    db.refresh(calculation)
    return calculation


# Delete a Calculation
@app.delete("/calculations/{calc_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["calculations"])
def delete_calculation(
    calc_id: str,
    current_user = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Delete a calculation by its UUID, if it belongs to the current user.
    """
    try:
        calc_uuid = UUID(calc_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid calculation id format.")

    calculation = db.query(Calculation).filter(
        Calculation.id == calc_uuid,
        Calculation.user_id == current_user.id
    ).first()
    if not calculation:
        raise HTTPException(status_code=404, detail="Calculation not found.")

    db.delete(calculation)
    db.commit()
    return None


# ------------------------------------------------------------------------------
# Main Block to Run the Server
# ------------------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8001, log_level="info")
