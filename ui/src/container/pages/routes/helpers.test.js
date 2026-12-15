import { describe, expect, it } from 'vitest';
import { routeA2aAgents } from './helpers';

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
    expect(routeA2aAgents(catalog, 'travel', ['critic'])).toEqual([{ alias: 'critic', url: null, card: null }]);
  });

  it('keeps every alias when there is no catalog', () => {
    expect(routeA2aAgents(undefined, 'travel', ['critic'])).toEqual([{ alias: 'critic', url: null, card: null }]);
  });
});
