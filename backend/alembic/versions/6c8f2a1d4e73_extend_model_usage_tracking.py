"""extend model usage tracking

Revision ID: 6c8f2a1d4e73
Revises: 5f4c1b2d8a90
Create Date: 2027-01-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6c8f2a1d4e73"
down_revision: Union[str, Sequence[str], None] = "5f4c1b2d8a90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("model_usage", sa.Column("usage_available", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("model_usage", sa.Column("operation", sa.String(length=100), nullable=False, server_default="unknown"))
    op.add_column("model_usage", sa.Column("user_id", sa.UUID(), nullable=True))
    op.add_column("model_usage", sa.Column("correlation_id", sa.String(length=255), nullable=True))
    op.add_column("model_usage", sa.Column("request_id", sa.String(length=255), nullable=True))
    op.create_foreign_key(
        "fk_model_usage_user_id",
        "model_usage",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_model_usage_usage_available", "model_usage", ["usage_available"])
    op.create_index("ix_model_usage_operation", "model_usage", ["operation"])
    op.create_index("ix_model_usage_user_id", "model_usage", ["user_id"])
    op.create_index("ix_model_usage_correlation_id", "model_usage", ["correlation_id"])
    op.create_index("ix_model_usage_request_id", "model_usage", ["request_id"], unique=True)
    op.alter_column("model_usage", "usage_available", server_default=None)
    op.alter_column("model_usage", "operation", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_model_usage_request_id", table_name="model_usage")
    op.drop_index("ix_model_usage_correlation_id", table_name="model_usage")
    op.drop_index("ix_model_usage_user_id", table_name="model_usage")
    op.drop_index("ix_model_usage_operation", table_name="model_usage")
    op.drop_index("ix_model_usage_usage_available", table_name="model_usage")
    op.drop_constraint("fk_model_usage_user_id", "model_usage", type_="foreignkey")
    op.drop_column("model_usage", "request_id")
    op.drop_column("model_usage", "correlation_id")
    op.drop_column("model_usage", "user_id")
    op.drop_column("model_usage", "operation")
    op.drop_column("model_usage", "usage_available")
