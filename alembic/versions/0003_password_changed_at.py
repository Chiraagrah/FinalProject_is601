"""Track password changes so older tokens can be revoked.

Adds ``users.password_changed_at``. Tokens embed the password version they were
issued for; after a change, older tokens are rejected.

Revision ID: 0003_password_changed_at
Revises: 0002_login_otps
Create Date: 2026-12-07
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_password_changed_at"
down_revision: Union[str, None] = "0002_login_otps"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("users")}
    if "password_changed_at" not in columns:
        op.add_column(
            "users",
            sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    op.drop_column("users", "password_changed_at")
