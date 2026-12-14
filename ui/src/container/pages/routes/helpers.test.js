import { describe, expect, it } from 'vitest';
import {
  DEFAULT_A2A_MAX_HOPS,
  routeA2aAgentAliases,
  routeA2aAgents,
  routeA2aMaxHops,
} from './helpers';

describe('routeA2aAgentAliases', () => {
  it('reads the aliases of the route configuration', () => {
    expect(routeA2aAgentAliases({ a2aAgents: ['planner', 'writer'] })).toEqual(['planner', 'writer']);
  });

  it('has no aliases when the route exposes no agent', () => {
    expect(routeA2aAgentAliases({ a2aAgents: null })).toEqual([]);
    expect(routeA2aAgentAliases(undefined)).toEqual([]);
  });
});

describe('routeA2aMaxHops', () => {
  it('reads the hop limit of the route', () => {
    expect(routeA2aMaxHops({ a2aMaxHops: 5 })).toBe(5);
  });

  it('falls back to the gateway default', () => {
    expect(routeA2aMaxHops({ a2aMaxHops: null })).toBe(DEFAULT_A2A_MAX_HOPS);
    expect(routeA2aMaxHops(undefined)).toBe(3);
  });
});

describe('routeA2aAgents', () => {
  const planner = {
    alias: 'planner', url: 'http://planner', reachable: true, card: { name: 'Planner' },
  };
  const writer = {
    alias: 'writer', url: 'http://writer', reachable: false, card: null,
  };
  const catalog = [
    { routeName: 'other', agents: [{ alias: 'planner', url: 'http://elsewhere', reachable: true, card: null }] },
    { routeName: 'travel', agents: [writer, planner] },
  ];

  it('picks the catalog entries of the route, in the route order', () => {
    expect(routeA2aAgents(catalog, 'travel', ['planner', 'writer'])).toEqual([planner, writer]);
  });

  it('keeps an alias the catalog does not list, with no card', () => {
    expect(routeA2aAgents(catalog, 'travel', ['critic'])).toEqual([{
      alias: 'critic', url: null, reachable: null, card: null,
    }]);
    expect(routeA2aAgents(undefined, 'travel', ['critic'])[0].card).toBeNull();
  });
});
