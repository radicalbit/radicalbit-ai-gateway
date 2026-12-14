import { describe, expect, it } from 'vitest';
import {
  A2A_REFUSED_FILTER, isRefusedFilter, refusedCallRow, taskDetailPath, tasksQueryParams,
} from './helpers';

describe('tasksQueryParams', () => {
  it('sends only the pagination when no filter is set', () => {
    expect(tasksQueryParams({ page: 1, limit: 50 }).toString()).toBe('_page=1&_limit=50');
  });

  it('repeats the routes and adds the agent and the state', () => {
    const params = tasksQueryParams({
      routes: ['support', 'billing'], agent: 'researcher', state: 'TASK_STATE_WORKING', page: 2, limit: 50,
    });

    expect(params.getAll('routes')).toEqual(['support', 'billing']);
    expect(params.get('agent')).toBe('researcher');
    expect(params.get('state')).toBe('TASK_STATE_WORKING');
    expect(params.get('_page')).toBe('2');
  });

  it('skips the empty filters', () => {
    expect(tasksQueryParams({ routes: [], agent: null, state: '' }).toString()).toBe('');
  });
});

describe('taskDetailPath', () => {
  it('escapes every segment', () => {
    expect(taskDetailPath({
      projectUuid: 'p1', routeName: 'my route', agentAlias: 'a/b', taskId: 'task:1',
    })).toBe('/projects/p1/a2a/tasks/my%20route/a%2Fb/task%3A1');
  });
});

describe('isRefusedFilter', () => {
  it('is true only for the Refused state filter', () => {
    expect(isRefusedFilter(A2A_REFUSED_FILTER)).toBe(true);
    expect(isRefusedFilter('TASK_STATE_FAILED')).toBe(false);
    expect(isRefusedFilter(null)).toBe(false);
  });
});

describe('refusedCallRow', () => {
  it('shapes a refused call as a task row with no task and its caller as owner', () => {
    expect(refusedCallRow({
      timestamp: '2026-12-14T12:40:14Z',
      requestUuid: 'r1',
      routeName: 'agents',
      agentAlias: 'case-coordinator',
      method: 'SendMessage',
      hops: 5,
      denied: 'hop_limit',
      keyUuid: 'k1',
      keyName: 'reply-writer',
      groupUuid: 'g1',
      groupName: 'support-agents',
    })).toEqual({
      routeName: 'agents',
      agentAlias: 'case-coordinator',
      taskId: null,
      state: null,
      denied: 'hop_limit',
      method: 'SendMessage',
      requestUuid: 'r1',
      ownerKeyName: 'reply-writer',
      ownerGroupName: 'support-agents',
      ownerGroupUuid: 'g1',
      hops: 5,
      updatedAt: '2026-12-14T12:40:14Z',
    });
  });
});
