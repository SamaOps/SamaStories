"""interpretations and pencil

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-27 12:35:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('interpretations', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('pencil', sa.Boolean(), server_default='0', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('pencil')
        batch_op.drop_column('interpretations')
