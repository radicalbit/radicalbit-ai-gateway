// Query string of GET /projects/{uuid}/a2a/tasks: repeated `routes`, single `agent` and `state`, fastapi-pagination.
const tasksQueryParams = ({ routes = [], agent, state, page, limit }) => {
  const params = new URLSearchParams();

  routes.forEach((route) => {
    params.append('routes', route);
  });

  if (agent) {
    params.append('agent', agent);
  }

  if (state) {
    params.append('state', state);
  }

  if (page !== undefined) {
    params.append('_page', page);
  }

  if (limit !== undefined) {
    params.append('_limit', limit);
  }

  return params;
};

// The State filter value that lists the calls the gateway refused before any task existed, in place of the tasks.
const A2A_REFUSED_FILTER = 'REFUSED';

const isRefusedFilter = (state) => state === A2A_REFUSED_FILTER;

// A refused call in the shape of a task row: no task id nor state, the caller as owner, its time as last update.
const refusedCallRow = ({
  agentAlias, denied, groupName, groupUuid, hops, keyName, method, requestUuid, routeName, timestamp,
}) => ({
  routeName,
  agentAlias,
  taskId: null,
  state: null,
  denied,
  method,
  requestUuid,
  ownerKeyName: keyName,
  ownerGroupName: groupName,
  ownerGroupUuid: groupUuid,
  hops,
  updatedAt: timestamp,
});

const taskDetailPath = ({ projectUuid, routeName, agentAlias, taskId }) => `/projects/${projectUuid}/a2a/tasks/${encodeURIComponent(routeName)}/${encodeURIComponent(agentAlias)}/${encodeURIComponent(taskId)}`;

export {
  A2A_REFUSED_FILTER, isRefusedFilter, refusedCallRow, taskDetailPath, tasksQueryParams,
};
