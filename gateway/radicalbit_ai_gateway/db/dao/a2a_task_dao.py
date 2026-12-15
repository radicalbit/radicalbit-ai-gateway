import datetime as dt
from datetime import UTC
from typing import Any
from uuid import UUID

from fastapi_pagination import Page, Params
from fastapi_pagination.ext.sqlalchemy import apaginate
from sqlalchemy import Row, Select, func, select
from sqlalchemy.dialects.postgresql import insert

from radicalbit_ai_gateway.db.database import Database, filter_if
from radicalbit_ai_gateway.db.tables.a2a_task_table import A2aTask
from radicalbit_ai_gateway.db.tables.group_table import Group
from radicalbit_ai_gateway.db.tables.key_table import Key
from radicalbit_ai_gateway.models.a2a_task import A2aTaskOwner, A2aTaskUpdate


class A2aTaskDAO:
    def __init__(self, database: Database):
        self.db = database

    async def get(
        self, project_uuid: UUID, route_name: str, agent_alias: str, task_id: str
    ) -> A2aTask | None:
        async with self.db.begin_session() as session:
            return await session.scalar(
                select(A2aTask).where(
                    A2aTask.project_uuid == project_uuid,
                    A2aTask.route_name == route_name,
                    A2aTask.agent_alias == agent_alias,
                    A2aTask.task_id == task_id,
                )
            )

    async def upsert(
        self,
        project_uuid: UUID,
        route_name: str,
        agent_alias: str,
        update: A2aTaskUpdate,
        owner: A2aTaskOwner,
        hops: int,
    ) -> None:
        """Insert the task with ``owner`` and ``hops`` on first sight; else
        refresh only its context and state, keeping the known ones when the
        update does not say.

        Owner, hops and creation time never change: the owner is whoever the
        gateway first saw the task for.
        """
        now = dt.datetime.now(tz=UTC)
        stmt = insert(A2aTask).values(
            project_uuid=project_uuid,
            route_name=route_name,
            agent_alias=agent_alias,
            task_id=update.task_id,
            context_id=update.context_id,
            state=update.state,
            owner_key_uuid=owner.key_uuid,
            owner_group_uuid=owner.group_uuid,
            hops=hops,
            created_at=now,
            updated_at=now,
        )
        # The table is reflected: its columns are keyed by their own names
        excluded = stmt.excluded
        stmt = stmt.on_conflict_do_update(
            index_elements=[
                A2aTask.project_uuid,
                A2aTask.route_name,
                A2aTask.agent_alias,
                A2aTask.task_id,
            ],
            set_={
                A2aTask.context_id: func.coalesce(
                    excluded['CONTEXT_ID'], A2aTask.context_id
                ),
                A2aTask.state: func.coalesce(excluded['STATE'], A2aTask.state),
                A2aTask.updated_at: excluded['UPDATED_AT'],
            },
        )
        async with self.db.begin_session() as session:
            await session.execute(stmt)

    async def list_by_owner(
        self,
        project_uuid: UUID,
        route_name: str,
        owner_key_uuid: UUID,
        agent_alias: str | None = None,
    ) -> list[A2aTask]:
        """List the tasks a key owns on a route, oldest first."""
        stmt = select(A2aTask).where(
            A2aTask.project_uuid == project_uuid,
            A2aTask.route_name == route_name,
            A2aTask.owner_key_uuid == owner_key_uuid,
        )
        stmt = filter_if(
            stmt, agent_alias is not None, A2aTask.agent_alias == agent_alias
        )
        async with self.db.begin_session() as session:
            result = await session.scalars(stmt.order_by(A2aTask.created_at))
            return list(result.all())

    @staticmethod
    def _with_owner_names() -> Select[A2aTask, str, str]:
        """Select tasks with their owner's key and group names, null once
        deleted (outer joins: the names are typed ``str`` but may be null).
        """
        return (
            select(
                A2aTask,
                Key.name.label('owner_key_name'),
                Group.name.label('owner_group_name'),
            )
            .outerjoin(Key, Key.uuid == A2aTask.owner_key_uuid)
            .outerjoin(Group, Group.uuid == A2aTask.owner_group_uuid)
        )

    async def get_with_owner_names(
        self, project_uuid: UUID, route_name: str, agent_alias: str, task_id: str
    ) -> Row[*tuple[Any, ...]] | None:
        stmt = self._with_owner_names().where(
            A2aTask.project_uuid == project_uuid,
            A2aTask.route_name == route_name,
            A2aTask.agent_alias == agent_alias,
            A2aTask.task_id == task_id,
        )
        async with self.db.begin_session() as session:
            return (await session.execute(stmt)).first()

    async def list_paginated(
        self,
        project_uuid: UUID,
        route_names: list[str] | None,
        agent_alias: str | None,
        state: str | None,
        params: Params,
    ) -> Page[Row[*tuple[Any, ...]]]:
        """List a project's tasks with their owner's names, most recently
        updated first.
        """
        stmt = self._with_owner_names().where(A2aTask.project_uuid == project_uuid)
        # Plain ifs: filter_if takes single-entity statements, not this
        # three-column select
        if route_names is not None:
            stmt = stmt.where(A2aTask.route_name.in_(route_names))
        if agent_alias is not None:
            stmt = stmt.where(A2aTask.agent_alias == agent_alias)
        if state is not None:
            stmt = stmt.where(A2aTask.state == state)
        # A total order, so a task never shows up on two pages
        stmt = stmt.order_by(
            A2aTask.updated_at.desc(),
            A2aTask.route_name,
            A2aTask.agent_alias,
            A2aTask.task_id,
        )
        async with self.db.begin_session() as session:
            return await apaginate(session, stmt, params, unique=False)
