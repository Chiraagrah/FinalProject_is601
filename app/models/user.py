# app/models/user.py
"""
User Model Module

This module defines the User model for the application, handling:
- User authentication
- Password hashing
- Token generation and validation
- User registration

The User model is designed to follow security best practices:
- Secure password hashing
- JWT-based authentication
- Account status tracking
- Timezone-aware timestamps
"""

import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import Column, String, Boolean, DateTime, or_
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import relationship
from app.core.config import get_settings
from app.database import Base
from app.models.calculation import Calculation

settings = get_settings()

def utcnow():
    """
    Helper function to get current UTC datetime with timezone information.
    
    Using timezone-aware datetimes prevents issues with timezone
    differences and daylight saving time changes.
    
    Returns:
        datetime: Current UTC time with timezone info
    """
    return datetime.now(timezone.utc)

class User(Base):
    """
    User model with authentication and token management capabilities.
    
    This model represents a user in the system and provides methods for:
    - User registration and validation
    - Password hashing and verification
    - JWT token generation
    - Authentication
    
    It follows the Active Record pattern, where the model encapsulates
    both data and behavior related to users.
    """
    
    __tablename__ = "users"
    
    # Primary key and identifying fields
    id = Column(PG_UUID(as_uuid=True), 
                primary_key=True, 
                default=uuid.uuid4,  # Auto-generate UUIDs
                unique=True, 
                index=True)          # Index for faster lookups
    
    username = Column(String(50), 
                      unique=True,    # Prevent duplicate usernames 
                      nullable=False, 
                      index=True)     # Index for faster lookups and login
    
    email = Column(String, 
                   unique=True,       # Prevent duplicate emails
                   nullable=False, 
                   index=True)        # Index for faster lookups and login
    
    password = Column(String, 
                      nullable=False) # Stored as hashed, not plaintext
    
    # Personal information
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    
    # Status flags for account management
    is_active = Column(Boolean, 
                       default=True)  # For disabling accounts without deletion
    
    is_verified = Column(Boolean, 
                         default=False) # For email verification status
    
    # Timestamps - All timezone-aware
    created_at = Column(DateTime(timezone=True), 
                        default=utcnow, 
                        nullable=False)
    
    updated_at = Column(DateTime(timezone=True), 
                        default=utcnow, 
                        onupdate=utcnow,  # Auto-update on record changes
                        nullable=False)
    
    last_login = Column(DateTime(timezone=True), 
                        nullable=True)  # Track login activity

    # Set whenever the password changes; access tokens issued before this
    # moment are rejected, so a password change signs out every session.
    password_changed_at = Column(DateTime(timezone=True),
                                 nullable=True)
    
    # Relationships - one-to-many with Calculation model
    calculations = relationship("Calculation", 
                               back_populates="user", 
                               cascade="all, delete-orphan")  # Delete user's calculations when user is deleted
    
    def __init__(self, *args, **kwargs):
        """Initialize a new user, handling password hashing if provided."""
        if "hashed_password" in kwargs:
            kwargs["password"] = kwargs.pop("hashed_password")
        super().__init__(*args, **kwargs)

    def __str__(self):
        """String representation of the user."""
        return f"<User(name={self.first_name} {self.last_name}, email={self.email})>"

    def update(self, **kwargs):
        """
        Update user attributes and ensure updated_at is refreshed.
        
        Args:
            **kwargs: Attributes to update
            
        Returns:
            User: The updated user instance
        """
        for key, value in kwargs.items():
            setattr(self, key, value)
        self.updated_at = utcnow()
        return self

    @property
    def password_version(self) -> int:
        """
        Integer stamp of the last password change (0 if never changed).

        Embedded in access tokens as the ``pwv`` claim; a token whose stamp does
        not match the user's current one was issued before a password change.
        """
        if self.password_changed_at is None:
            return 0
        changed = self.password_changed_at
        if changed.tzinfo is None:
            changed = changed.replace(tzinfo=timezone.utc)
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        return (changed - epoch) // timedelta(microseconds=1)  # exact integer math

    @property
    def hashed_password(self):
        """Return the stored hashed password."""
        return self.password

    def verify_password(self, plain_password: str) -> bool:
        """
        Verify a plain-text password against this user's stored hashed password.
        
        Args:
            plain_password: The plain-text password to verify
            
        Returns:
            bool: True if password matches, False otherwise
        """
        from app.auth.jwt import verify_password
        return verify_password(plain_password, self.password)

    @classmethod
    def hash_password(cls, password: str) -> str:
        """
        Hash a plain-text password using the application's password hashing utility.
        
        Args:
            password: The plain-text password to hash
            
        Returns:
            str: The hashed password
        """
        from app.auth.jwt import get_password_hash
        return get_password_hash(password)

    @classmethod
    def register(cls, db, user_data: dict):
        """
        Register a new user.

        Args:
            db: SQLAlchemy database session
            user_data: Dictionary containing user registration data
            
        Returns:
            User: The newly created user instance
            
        Raises:
            ValueError: If password is invalid or username/email already exists
        """
        password = user_data.get("password")
        if not password or len(password) < 6:
            raise ValueError("Password must be at least 6 characters long")
        
        # Check for duplicate email or username
        existing_user = db.query(cls).filter(
            or_(cls.email == user_data["email"], cls.username == user_data["username"])
        ).first()
        if existing_user:
            raise ValueError("Username or email already exists")
        
        # Create new user instance
        hashed_password = cls.hash_password(password)
        user = cls(
            first_name=user_data["first_name"],
            last_name=user_data["last_name"],
            email=user_data["email"],
            username=user_data["username"],
            password=hashed_password,
            is_active=True,
            is_verified=False
        )
        db.add(user)
        return user

    @classmethod
    def verify_credentials(cls, db, username_or_email: str, password: str):
        """
        Look up a user by username or email and check the password.

        This is step one of the two-step login: it does NOT issue tokens.

        Returns:
            User | None: The user if the credentials are valid and the account is active.
        """
        user = db.query(cls).filter(
            or_(cls.username == username_or_email, cls.email == username_or_email)
        ).first()
        if not user or not user.verify_password(password) or not user.is_active:
            return None
        return user

    @classmethod
    def issue_tokens(cls, db, user: "User") -> dict:
        """
        Record the login and create access/refresh tokens for a verified user.

        Returns:
            dict: access_token, refresh_token, token_type, expires_at, user
        """
        user.last_login = utcnow()
        db.flush()

        claims = {"sub": str(user.id), "pwv": user.password_version}
        access_token = cls.create_access_token(claims)
        refresh_token = cls.create_refresh_token(claims)
        expires_at = utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_at": expires_at,
            "user": user
        }

    @classmethod
    def authenticate(cls, db, username_or_email: str, password: str):
        """
        Authenticate a user by username/email and password and issue tokens
        in one step (used internally and by tests; the HTTP login adds OTP).
        
        Returns:
            dict: Authentication result with tokens and user data, or None if authentication fails
        """
        user = cls.verify_credentials(db, username_or_email, password)
        if user is None:
            return None
        return cls.issue_tokens(db, user)

    def update_profile(self, db, **changes) -> "User":
        """
        Update profile fields (first_name, last_name, username, email).

        Raises:
            ValueError: If the new username or email belongs to another user.
        """
        allowed = {"first_name", "last_name", "username", "email"}
        changes = {k: v for k, v in changes.items() if k in allowed and v is not None}

        conflicts = []
        if "username" in changes and changes["username"] != self.username:
            conflicts.append(type(self).username == changes["username"])
        if "email" in changes and changes["email"] != self.email:
            conflicts.append(type(self).email == changes["email"])
        if conflicts:
            existing = db.query(type(self)).filter(
                or_(*conflicts), type(self).id != self.id
            ).first()
            if existing:
                raise ValueError("Username or email already exists")

        return self.update(**changes)

    def change_password(self, current_password: str, new_password: str) -> "User":
        """
        Change the password after confirming the current one.

        Raises:
            ValueError: If the current password is wrong or the new one is the same.
        """
        if not self.verify_password(current_password):
            raise ValueError("Current password is incorrect")
        if self.verify_password(new_password):
            raise ValueError("New password must be different from current password")
        self.password = self.hash_password(new_password)
        # Tokens carry the password version they were issued for (see
        # password_version); changing this invalidates every older token.
        self.password_changed_at = utcnow()
        self.updated_at = utcnow()
        return self

    @classmethod
    def create_access_token(cls, data: dict) -> str:
        """
        Create a JWT access token.
        
        Args:
            data: Token payload data
            
        Returns:
            str: JWT access token
        """
        from app.auth.jwt import create_token
        from app.schemas.token import TokenType
        extra = {"pwv": data["pwv"]} if "pwv" in data else None
        return create_token(data["sub"], TokenType.ACCESS, extra_claims=extra)

    @classmethod
    def create_refresh_token(cls, data: dict) -> str:
        """
        Create a JWT refresh token.
        
        Args:
            data: Token payload data
            
        Returns:
            str: JWT refresh token
        """
        from app.auth.jwt import create_token
        from app.schemas.token import TokenType
        extra = {"pwv": data["pwv"]} if "pwv" in data else None
        return create_token(data["sub"], TokenType.REFRESH, extra_claims=extra)

    @classmethod
    def verify_token(cls, token: str):
        """
        Verify a JWT token and return the user identifier.
        
        Args:
            token: JWT token to verify
            
        Returns:
            UUID: User ID if token is valid, None otherwise
        """
        from app.core.config import settings
        from jose import jwt, JWTError
        try:
            payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.ALGORITHM])
            sub = payload.get("sub")
            if sub is None:
                return None
            try:
                return uuid.UUID(sub)
            except (ValueError, TypeError):
                return None
        except JWTError:
            return None