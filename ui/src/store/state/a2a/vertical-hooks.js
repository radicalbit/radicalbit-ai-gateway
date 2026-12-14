import { A2A_TASKS_POLLING_INTERVAL, a2aTasksPageSize } from '@Src/constants';
import { useGetA2aAgentsQuery, useGetA2aTaskQuery, useGetA2aTasksQuery } from '@State/a2a/api';
import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';

// The A2A Tasks tab of Observability: `routes` is the Observability routes filter, `task` the selected task.
const A2A_SEARCH_PARAMS = {
  routes: 'routes',
  agent: 'taskAgent',
  state: 'taskState',
  page: 'tasks-page',
  task: 'task',
};

const useA2aTaskFilters = () => {
  const [searchParams] = useSearchParams();
  const projectUuid = searchParams.get('projectUuid') || null;
  const routesKey = searchParams.get(A2A_SEARCH_PARAMS.routes) || '';
  const agent = searchParams.get(A2A_SEARCH_PARAMS.agent) || null;
  const state = searchParams.get(A2A_SEARCH_PARAMS.state) || null;
  const page = Number(searchParams.get(A2A_SEARCH_PARAMS.page)) || 1;

  const routes = useMemo(() => (routesKey ? routesKey.split(',') : []), [routesKey]);

  return {
    projectUuid, routes, agent, state, page,
  };
};

// Polls every 3 s, and stops while the endpoint fails (as the Routes page does).
const usePollingWhileHealthy = (useQuery, args, options) => {
  const [pollingInterval, setPollingInterval] = useState(A2A_TASKS_POLLING_INTERVAL);

  const result = useQuery(args, { pollingInterval, skipPollingIfUnfocused: true, ...options });
  const { isError } = result;

  useEffect(() => {
    setPollingInterval(isError ? 0 : A2A_TASKS_POLLING_INTERVAL);
  }, [isError]);

  return result;
};

const useGetA2aAgentsVertical = (options) => {
  const [searchParams] = useSearchParams();
  const projectUuid = searchParams.get('projectUuid') || null;

  return useGetA2aAgentsQuery({ projectUuid }, { skip: !projectUuid, ...options });
};

const useGetA2aTasksVertical = (options) => {
  const { projectUuid, routes, agent, state, page } = useA2aTaskFilters();

  return usePollingWhileHealthy(useGetA2aTasksQuery, {
    projectUuid, routes, agent, state, page, limit: a2aTasksPageSize,
  }, { skip: !projectUuid, ...options });
};

// `task` is the selected task: its `routeName`, `agentAlias` and `taskId`.
const useGetA2aTaskVertical = (task, options) => {
  const [searchParams] = useSearchParams();
  const projectUuid = searchParams.get('projectUuid') || null;
  const { routeName, agentAlias, taskId } = task ?? {};

  return usePollingWhileHealthy(useGetA2aTaskQuery, {
    projectUuid, routeName, agentAlias, taskId,
  }, { skip: !projectUuid || !routeName || !agentAlias || !taskId, ...options });
};

export {
  A2A_SEARCH_PARAMS,
  useA2aTaskFilters,
  useGetA2aAgentsVertical,
  useGetA2aTaskVertical,
  useGetA2aTasksVertical,
};
