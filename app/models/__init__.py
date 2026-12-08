# app/models/__init__.py
"""Import every model so Base.metadata knows all tables (create_all / Alembic)."""
from .calculation import Calculation  # noqa: F401
from .user import User  # noqa: F401
from .otp import LoginOTP  # noqa: F401
