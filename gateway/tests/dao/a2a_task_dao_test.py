import uuid

from fastapi_pagination import Params
from typing_extensions import override

from tests.common import db_mock
from tests.common.db_integration import AsyncDatabaseIntegration

from radicalbit_ai_gateway.db.dao.a2a_task_dao import A2aTaskDAO
from radicalbit_ai_gateway.models.a2a_task import A2aTaskOwner, A2aTaskUpdate

ROUTE = 'agents'


class A2aTaskDAOTest(AsyncDatabaseIntegration):
    @override
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dao = A2aTaskDAO(cls.db)
        cls.project_uuid = uuid.uuid4()
        cls.owner = A2aTaskOwner(key_uuid=uuid.uuid4(), group_uuid=uuid.uuid4())
        cls.other = A2aTaskOwner(key_uuid=uuid.uuid4(), group_uuid=uuid.uuid4())

    @override
    async def asyncSetUp(self):
        await self.insert(db_mock.get_sample_project(uuid=self.project_uuid))

    async def _upsert(self, agent, update, owner, hops=0, route=ROUTE):
        await self.dao.upsert(self.project_uuid, route, agent, update, owner, hops)

    async def test_get_missing_task_is_none(self):
        assert await self.dao.get(self.project_uuid, ROUTE, 'indexer', 't1') is None

    async def test_upsert_inserts_then_refreshes_only_context_and_state(self):
        await self._upsert(
            'indexer', A2aTaskUpdate('t1', 'c1', 'TASK_STATE_SUBMITTED'), self.owner, 1
        )
        first = await self.dao.get(self.project_uuid, ROUTE, 'indexer', 't1')
        assert first is not None
        assert (first.context_id, first.state, first.hops) == (
            'c1',
            'TASK_STATE_SUBMITTED',
            1,
        )
        assert first.owner_key_uuid == self.owner.key_uuid
        assert first.owner_group_uuid == self.owner.group_uuid

        # Another caller and hop count never take the task over
        await self._upsert(
            'indexer', A2aTaskUpdate('t1', None, 'TASK_STATE_WORKING'), self.other, 3
        )
        second = await self.dao.get(self.project_uuid, ROUTE, 'indexer', 't1')
        assert second is not None
        assert second.context_id == 'c1'  # kept: the update did not say
        assert second.state == 'TASK_STATE_WORKING'
        assert second.owner_key_uuid == self.owner.key_uuid
        assert second.owner_group_uuid == self.owner.group_uuid
        assert second.hops == 1
        assert second.created_at == first.created_at
        assert second.updated_at > first.updated_at

        await self._upsert('indexer', A2aTaskUpdate('t1', None, None), self.other)
        third = await self.dao.get(self.project_uuid, ROUTE, 'indexer', 't1')
        assert third is not None
        assert (third.context_id, third.state) == ('c1', 'TASK_STATE_WORKING')

    async def test_same_task_id_on_two_agents_are_two_tasks(self):
        await self._upsert('indexer', A2aTaskUpdate('t1', None, 'A'), self.owner)
        await self._upsert('pdf', A2aTaskUpdate('t1', None, 'B'), self.other)
        indexer = await self.dao.get(self.project_uuid, ROUTE, 'indexer', 't1')
        pdf = await self.dao.get(self.project_uuid, ROUTE, 'pdf', 't1')
        assert indexer is not None and pdf is not None
        assert (indexer.state, indexer.owner_key_uuid) == ('A', self.owner.key_uuid)
        assert (pdf.state, pdf.owner_key_uuid) == ('B', self.other.key_uuid)

    async def test_list_by_owner_filters_by_route_owner_and_agent(self):
        await self._upsert('indexer', A2aTaskUpdate('t1', None, None), self.owner)
        await self._upsert('pdf', A2aTaskUpdate('t2', None, None), self.owner)
        await self._upsert('pdf', A2aTaskUpdate('t3', None, None), self.other)
        await self._upsert(
            'pdf', A2aTaskUpdate('t4', None, None), self.owner, route='other'
        )

        owned = await self.dao.list_by_owner(
            self.project_uuid, ROUTE, self.owner.key_uuid
        )
        assert [t.task_id for t in owned] == ['t1', 't2']
        on_pdf = await self.dao.list_by_owner(
            self.project_uuid, ROUTE, self.owner.key_uuid, agent_alias='pdf'
        )
        assert [t.task_id for t in on_pdf] == ['t2']

    async def test_list_paginated_filters_orders_and_names_owners(self):
        group = await self.insert(
            db_mock.get_sample_group(uuid=self.owner.group_uuid, name='team')
        )
        await self.insert(
            db_mock.get_sample_key(
                uuid=self.owner.key_uuid, name='alice', group_uuid=group.uuid
            )
        )
        await self._upsert('indexer', A2aTaskUpdate('t1', 'c1', 'DONE'), self.owner, 1)
        await self._upsert('pdf', A2aTaskUpdate('t2', None, 'WORKING'), self.other)
        await self._upsert(
            'pdf', A2aTaskUpdate('t3', None, 'WORKING'), self.owner, route='other'
        )

        async def ids(**kwargs):
            filters = {'route_names': None, 'agent_alias': None, 'state': None}
            page = await self.dao.list_paginated(
                self.project_uuid, params=Params(page=1, size=50), **filters | kwargs
            )
            return [row[0].task_id for row in page.items]

        # Most recently updated first
        assert await ids() == ['t3', 't2', 't1']
        assert await ids(route_names=[ROUTE]) == ['t2', 't1']
        assert await ids(agent_alias='pdf') == ['t3', 't2']
        assert await ids(state='DONE') == ['t1']

        page = await self.dao.list_paginated(
            self.project_uuid, [ROUTE], None, None, Params(page=2, size=1)
        )
        assert page.total == 2
        [(task, key_name, group_name)] = page.items
        assert (task.task_id, key_name, group_name) == ('t1', 'alice', 'team')

    async def test_get_with_owner_names_is_null_named_once_owner_is_deleted(self):
        await self._upsert('indexer', A2aTaskUpdate('t1', None, None), self.other)
        row = await self.dao.get_with_owner_names(
            self.project_uuid, ROUTE, 'indexer', 't1'
        )
        assert row is not None
        task, key_name, group_name = row
        assert (task.task_id, key_name, group_name) == ('t1', None, None)
        assert (
            await self.dao.get_with_owner_names(self.project_uuid, ROUTE, 'pdf', 't1')
            is None
        )
