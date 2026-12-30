"""extend document metadata and storage

Revision ID: a9d4c1e7f820
Revises: 7d3a6b2c1f50
Create Date: 2026-12-31
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a9d4c1e7f820"
down_revision: Union[str, Sequence[str], None] = "7d3a6b2c1f50"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("original_filename", sa.String(length=255), nullable=True))
    op.add_column("documents", sa.Column("stored_filename", sa.String(length=255), nullable=True))
    op.add_column("documents", sa.Column("file_extension", sa.String(length=32), nullable=True))
    op.add_column("documents", sa.Column("file_size", sa.Integer(), nullable=True))
    op.add_column("documents", sa.Column("storage_path", sa.String(length=1024), nullable=True))
    op.add_column("documents", sa.Column("uploaded_by_user_id", sa.UUID(), nullable=True))
    op.add_column("documents", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_foreign_key(
        "fk_documents_uploaded_by",
        "documents",
        "users",
        ["uploaded_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_documents_is_deleted", "documents", ["is_deleted"])
    op.create_index("ix_documents_uploaded_by_user_id", "documents", ["uploaded_by_user_id"])


def downgrade() -> None:
    op.drop_index("ix_documents_uploaded_by_user_id", "documents")
    op.drop_index("ix_documents_is_deleted", "documents")
    op.drop_constraint("fk_documents_uploaded_by", "documents", type_="foreignkey")
    op.drop_column("documents", "is_deleted")
    op.drop_column("documents", "updated_at")
    op.drop_column("documents", "uploaded_by_user_id")
    op.drop_column("documents", "storage_path")
    op.drop_column("documents", "file_size")
    op.drop_column("documents", "file_extension")
    op.drop_column("documents", "stored_filename")
    op.drop_column("documents", "original_filename")
