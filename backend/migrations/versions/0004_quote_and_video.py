"""quote on postcards, video clips

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-20 15:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('show_quote', sa.Boolean(), server_default='0', nullable=False))
    with op.batch_alter_table('photos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('video_asset_id', sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('photos', schema=None) as batch_op:
        batch_op.drop_column('video_asset_id')
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_column('show_quote')
