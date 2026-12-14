// Hop limit of a route that does not set a2a_max_hops (gateway DEFAULT_A2A_MAX_HOPS).
export const DEFAULT_A2A_MAX_HOPS = 3;

export const routeA2aAgentAliases = (configuration) => configuration?.a2aAgents ?? [];

export const routeA2aMaxHops = (configuration) => configuration?.a2aMaxHops ?? DEFAULT_A2A_MAX_HOPS;

// The catalog entries of a route's agents, in the route's order. An alias the catalog does not list
// is kept, with no card and an unknown reachability.
export function routeA2aAgents(catalog, routeName, aliases) {
  const listed = (catalog ?? []).find((route) => route.routeName === routeName)?.agents ?? [];
  const byAlias = new Map(listed.map((agent) => [agent.alias, agent]));

  return aliases.map((alias) => byAlias.get(alias) ?? {
    alias, url: null, reachable: null, card: null,
  });
}
