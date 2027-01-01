"""add durable file content and model usage

Revision ID: 5f4c1b2d8a90
Revises: a9d4c1e7f820
Create Date: 2027-01-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5f4c1b2d8a90"
down_revision: Union[str, Sequence[str], None] = "a9d4c1e7f820"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("file_content", sa.LargeBinary(), nullable=True))
    op.create_table(
        "model_usage",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("model", sa.String(length=255), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_model_usage_created_at"),
        "model_usage",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_model_usage_created_at"), table_name="model_usage")
    op.drop_table("model_usage")
    op.drop_column("documents", "file_content")
