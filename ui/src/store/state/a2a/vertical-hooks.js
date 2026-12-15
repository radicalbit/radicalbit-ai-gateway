import { a2aTasksPageSize } from '@Src/constants';
import {
  useGetA2aAgentsQuery, useGetA2aRefusedCallsQuery, useGetA2aTaskByIdQuery, useGetA2aTasksQuery,
} from '@State/a2a/api';
import { useQueryRangeParams } from '@State/tracing/vertical-hooks';
import { useSearchParams } from 'react-router-dom';

const useGetA2aAgentsVertical = (options) => {
  const { projectUuid } = useQueryRangeParams();

  return useGetA2aAgentsQuery({ projectUuid }, { skip: !projectUuid, ...options });
};

const useGetA2aTasksWithRange = ({ page }, options) => {
  const [searchParams] = useSearchParams();
  const { routes, projectUuid } = useQueryRangeParams();

  const agent = searchParams.get('taskAgent') || null;
  const state = searchParams.get('taskState') || null;

  return useGetA2aTasksQuery({
    projectUuid, routes, agent, state, page, limit: a2aTasksPageSize,
  }, { skip: !projectUuid, ...options });
};

const useGetA2aRefusedCallsWithRange = ({ page }, options) => {
  const [searchParams] = useSearchParams();
  const { routes, projectUuid } = useQueryRangeParams();

  const agent = searchParams.get('taskAgent') || null;

  return useGetA2aRefusedCallsQuery({
    projectUuid, routes, agent, page, limit: a2aTasksPageSize,
  }, { skip: !projectUuid, ...options });
};

const useGetA2aTaskByIdVertical = (task, options) => {
  const { projectUuid } = useQueryRangeParams();

  const routeName = task?.routeName;
  const agentAlias = task?.agentAlias;
  const taskId = task?.taskId;

  return useGetA2aTaskByIdQuery({
    projectUuid, routeName, agentAlias, taskId,
  }, { skip: !projectUuid || !taskId, ...options });
};

export {
  useGetA2aAgentsVertical,
  useGetA2aRefusedCallsWithRange,
  useGetA2aTaskByIdVertical,
  useGetA2aTasksWithRange,
};
