from uuid import UUID

from fastapi import APIRouter

from radicalbit_ai_gateway.models.tag_dto import TagKeysDTO, TagKeyValuesDTO
from radicalbit_ai_gateway.services.project_service import ProjectService
from radicalbit_ai_gateway.services.request_event_service import RequestEventService


class TagRoute:
    @staticmethod
    def get_tag_router(
        request_event_service: RequestEventService,
        project_service: ProjectService,
    ) -> APIRouter:
        router = APIRouter(tags=['tags_api'])

        @router.get(
            '/projects/{project_uuid}/tags/keys',
            status_code=200,
            response_model=TagKeysDTO,
        )
        async def get_tag_keys(project_uuid: UUID):
            await project_service.get_by_uuid(project_uuid)
            return await request_event_service.get_tag_keys(project_uuid)

        @router.get(
            '/projects/{project_uuid}/tags/keys/{tag_key}/values',
            status_code=200,
            response_model=TagKeyValuesDTO,
        )
        async def get_tag_key_values(project_uuid: UUID, tag_key: str):
            await project_service.get_by_uuid(project_uuid)
            return await request_event_service.get_tag_key_values(project_uuid, tag_key)

        return router
