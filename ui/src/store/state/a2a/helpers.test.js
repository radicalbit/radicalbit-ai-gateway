import { describe, expect, it } from 'vitest';
import { taskDetailPath, tasksQueryParams } from './helpers';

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
