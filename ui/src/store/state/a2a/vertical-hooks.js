import { A2A_TASKS_POLLING_INTERVAL, a2aTasksPageSize } from '@Src/constants';
import { useGetA2aAgentsQuery, useGetA2aTaskQuery, useGetA2aTasksQuery } from '@State/a2a/api';
import { useEffect, useMemo, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';

const A2A_SEARCH_PARAMS = {
  tab: 'agentsTab',
  routes: 'routes',
  agent: 'agent',
  state: 'state',
  page: 'agentsTasksPage',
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

const useGetA2aTaskVertical = (options) => {
  const [searchParams] = useSearchParams();
  const projectUuid = searchParams.get('projectUuid') || null;
  const { route: routeName, agent: agentAlias, taskId } = useParams();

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
