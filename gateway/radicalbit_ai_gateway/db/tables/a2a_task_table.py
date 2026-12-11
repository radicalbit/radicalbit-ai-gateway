from datetime import datetime
from uuid import UUID as PyUUID

from sqlalchemy import INTEGER, TIMESTAMP, UUID, VARCHAR, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from radicalbit_ai_gateway.db.dao.base_dao import BaseDAO
from radicalbit_ai_gateway.db.database import BaseTable, Reflected


class A2aTask(Reflected, BaseTable, BaseDAO):
    """An A2A task seen through a route: who owns it and its last known state.

    Keyed per agent: task ids are minted by the agents, so two could collide.
    The owner key and group have no foreign key: a task outlives them.
    """

    __tablename__ = 'a2a_task'
    __table_args__ = (
        # A caller lists its own tasks on a route
        Index(
            'ix_a2a_task_PROJECT_UUID_ROUTE_NAME_OWNER_KEY_UUID',
            'PROJECT_UUID',
            'ROUTE_NAME',
            'OWNER_KEY_UUID',
        ),
    )

    project_uuid: Mapped[PyUUID] = mapped_column(
        'PROJECT_UUID',
        UUID(as_uuid=True),
        ForeignKey('project.UUID', ondelete='CASCADE'),
        nullable=False,
        primary_key=True,
    )
    route_name: Mapped[str] = mapped_column(
        'ROUTE_NAME', VARCHAR(), nullable=False, primary_key=True
    )
    agent_alias: Mapped[str] = mapped_column(
        'AGENT_ALIAS', VARCHAR(), nullable=False, primary_key=True
    )
    task_id: Mapped[str] = mapped_column(
        'TASK_ID', VARCHAR(), nullable=False, primary_key=True
    )
    context_id: Mapped[str | None] = mapped_column(
        'CONTEXT_ID', VARCHAR(), nullable=True
    )
    # The A2A task state, e.g. TASK_STATE_WORKING
    state: Mapped[str | None] = mapped_column('STATE', VARCHAR(), nullable=True)
    owner_key_uuid: Mapped[PyUUID] = mapped_column(
        'OWNER_KEY_UUID', UUID(as_uuid=True), nullable=False
    )
    owner_group_uuid: Mapped[PyUUID] = mapped_column(
        'OWNER_GROUP_UUID', UUID(as_uuid=True), nullable=False
    )
    hops: Mapped[int] = mapped_column('HOPS', INTEGER(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        'CREATED_AT', TIMESTAMP(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        'UPDATED_AT', TIMESTAMP(timezone=True), nullable=False
    )
