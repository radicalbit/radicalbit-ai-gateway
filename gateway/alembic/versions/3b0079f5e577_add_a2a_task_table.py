"""add_a2a_task_table

The A2A tasks seen through a route: owner and last known state.

Revision ID: 3b0079f5e577
Revises: f3a4b5c6d7e8
Create Date: 2026-12-11 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '3b0079f5e577'
down_revision: Union[str, Sequence[str], None] = 'f3a4b5c6d7e8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'a2a_task',
        sa.Column('PROJECT_UUID', sa.UUID(), nullable=False),
        sa.Column('ROUTE_NAME', sa.VARCHAR(), nullable=False),
        sa.Column('AGENT_ALIAS', sa.VARCHAR(), nullable=False),
        sa.Column('TASK_ID', sa.VARCHAR(), nullable=False),
        sa.Column('CONTEXT_ID', sa.VARCHAR(), nullable=True),
        sa.Column('STATE', sa.VARCHAR(), nullable=True),
        # No foreign keys: a task outlives its owner key and group
        sa.Column('OWNER_KEY_UUID', sa.UUID(), nullable=False),
        sa.Column('OWNER_GROUP_UUID', sa.UUID(), nullable=False),
        sa.Column('HOPS', sa.INTEGER(), nullable=False),
        sa.Column('CREATED_AT', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('UPDATED_AT', sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            'PROJECT_UUID',
            'ROUTE_NAME',
            'AGENT_ALIAS',
            'TASK_ID',
            name=op.f('pk_a2a_task'),
        ),
        sa.ForeignKeyConstraint(
            ['PROJECT_UUID'],
            ['project.UUID'],
            name=op.f('fk_a2a_task_PROJECT_UUID_project'),
            ondelete='CASCADE',
        ),
    )
    op.create_index(
        'ix_a2a_task_PROJECT_UUID_ROUTE_NAME_OWNER_KEY_UUID',
        'a2a_task',
        ['PROJECT_UUID', 'ROUTE_NAME', 'OWNER_KEY_UUID'],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        'ix_a2a_task_PROJECT_UUID_ROUTE_NAME_OWNER_KEY_UUID', table_name='a2a_task'
    )
    op.drop_table('a2a_task')
