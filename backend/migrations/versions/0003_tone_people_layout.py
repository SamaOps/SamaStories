"""tone, people and postcard layout

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-20 13:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tone', sa.String(length=30), server_default='', nullable=False))
        batch_op.add_column(sa.Column('people', sa.Text(), server_default='', nullable=False))
        batch_op.add_column(sa.Column('layout', sa.String(length=20), server_default='overlay', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('layout')
        batch_op.drop_column('people')
        batch_op.drop_column('tone')
