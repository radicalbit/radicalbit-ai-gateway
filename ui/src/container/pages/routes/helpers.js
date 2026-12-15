const routeA2aAgents = (catalog, routeName, aliases) => {
  const listed = (catalog ?? []).find((route) => route.routeName === routeName)?.agents ?? [];
  const byAlias = new Map(listed.map((agent) => [agent.alias, agent]));

  return aliases.map((alias) => byAlias.get(alias) ?? { alias, url: null, card: null });
};

export { routeA2aAgents };
