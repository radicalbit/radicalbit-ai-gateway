const routeA2aAgents = (catalog, routeName, agentIds) => {
  const listed = (catalog ?? []).find((route) => route.routeName === routeName)?.agents ?? [];
  const byId = new Map(listed.map((agent) => [agent.agentId, agent]));

  return agentIds.map((agentId) => byId.get(agentId) ?? { agentId, url: null, card: null });
};

export { routeA2aAgents };
