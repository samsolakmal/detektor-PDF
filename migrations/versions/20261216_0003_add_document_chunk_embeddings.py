"""Add JSON embeddings to document chunks."""

from alembic import op
import sqlalchemy as sa


revision = "20261216_0003"
down_revision = "20261209_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "document_chunks",
        sa.Column("embedding", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("document_chunks", "embedding")