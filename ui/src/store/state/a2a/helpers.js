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

const taskDetailPath = ({ projectUuid, routeName, agentAlias, taskId }) => `/projects/${projectUuid}/a2a/tasks/${encodeURIComponent(routeName)}/${encodeURIComponent(agentAlias)}/${encodeURIComponent(taskId)}`;

export { taskDetailPath, tasksQueryParams };
