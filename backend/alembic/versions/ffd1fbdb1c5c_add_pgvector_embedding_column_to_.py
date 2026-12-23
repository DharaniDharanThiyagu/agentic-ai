
"""add pgvector embedding column to document_chunks

Revision ID: ffd1fbdb1c5c
Revises: dc907e544608
Create Date: 2026-12-22 00:21:19.461250
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR

# revision identifiers, used by Alembic.
revision: str = 'ffd1fbdb1c5c'
down_revision: Union[str, Sequence[str], None] = 'dc907e544608'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column(
        'document_chunks',
        sa.Column('embedding', VECTOR(384), nullable=True)
    )

def downgrade() -> None:
    op.drop_column('document_chunks', 'embedding')