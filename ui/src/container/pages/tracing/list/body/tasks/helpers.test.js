import { A2A_REFUSED_FILTER } from '@State/a2a/helpers';
import { describe, expect, it } from 'vitest';
import {
  agentFilterOptions,
  formatTaskDuration,
  inputWaitLabel,
  isSelectedTask,
  normalizeTaskState,
  parseTaskSelectionParam,
  refusalLabel,
  selectedRefusedCall,
  selectedTask,
  shortTaskId,
  TASK_STATE_OPTIONS,
  taskJourneySteps,
  taskSelectionParam,
  taskStateColor,
  taskStateLabel,
  taskStateTagProps,
  taskTimelineItems,
  toMillis,
} from './helpers';

describe('normalizeTaskState', () => {
  it('reads the gateway, A2A 0.x and British spellings alike', () => {
    expect(normalizeTaskState('TASK_STATE_INPUT_REQUIRED')).toBe('input_required');
    expect(normalizeTaskState('input-required')).toBe('input_required');
    expect(normalizeTaskState('TASK_STATE_CANCELLED')).toBe('canceled');
  });

  it('has no state for an empty value', () => {
    expect(normalizeTaskState('')).toBeNull();
    expect(normalizeTaskState(null)).toBeNull();
  });
});

describe('taskStateColor', () => {
  it.each([
    ['TASK_STATE_SUBMITTED', 'blue'],
    ['TASK_STATE_WORKING', 'blue'],
    ['TASK_STATE_INPUT_REQUIRED', 'orange'],
    ['TASK_STATE_AUTH_REQUIRED', 'orange'],
    ['TASK_STATE_COMPLETED', 'green'],
    ['TASK_STATE_FAILED', 'red'],
    ['TASK_STATE_REJECTED', 'red'],
    ['TASK_STATE_CANCELED', 'grey'],
    ['TASK_STATE_UNSPECIFIED', 'grey'],
    [null, 'grey'],
  ])('colours %s %s', (state, color) => {
    expect(taskStateColor(state)).toBe(color);
  });
});

describe('taskStateTagProps', () => {
  it('uses the design-system tag types', () => {
    expect(taskStateTagProps('TASK_STATE_COMPLETED')).toEqual({ type: 'success-outlined' });
    expect(taskStateTagProps('TASK_STATE_FAILED')).toEqual({ type: 'error-outlined' });
    expect(taskStateTagProps('TASK_STATE_INPUT_REQUIRED')).toEqual({ type: 'warning-outlined' });
    expect(taskStateTagProps('TASK_STATE_CANCELED')).toEqual({ type: 'secondary-outlined-light' });
  });

  it('paints the active states with the info blue', () => {
    expect(taskStateTagProps('TASK_STATE_WORKING').style.borderColor).toBe('var(--coo-info)');
  });
});

describe('taskStateLabel', () => {
  it('names the known states', () => {
    expect(taskStateLabel('TASK_STATE_AUTH_REQUIRED')).toBe('Auth required');
  });

  it('shows an unknown state as it is and a missing one as --', () => {
    expect(taskStateLabel('TASK_STATE_PAUSED')).toBe('paused');
    expect(taskStateLabel('')).toBe('--');
  });
});

describe('refusalLabel', () => {
  it.each([
    ['hop_limit', 'Refused — hop limit'],
    ['unauthenticated', 'Refused — unauthenticated'],
    ['not_member', 'Refused — not a member of the route groups'],
    ['upstream_unreachable', 'Refused — agent unreachable'],
    ['invalid', 'Refused — invalid request'],
    ['quota_exceeded', 'Refused — quota exceeded'],
  ])('says why %s was refused', (denied, label) => {
    expect(refusalLabel(denied)).toBe(label);
  });

  it('says nothing for an accepted call', () => {
    expect(refusalLabel('')).toBeNull();
  });
});

describe('shortTaskId', () => {
  it('keeps the first 8 characters of a long id', () => {
    expect(shortTaskId('0f6e2c1a-93b4-4a77-b2d1-5c0d9a4e8f11')).toBe('0f6e2c1a…');
  });

  it('keeps a short id whole', () => {
    expect(shortTaskId('t-1')).toBe('t-1');
    expect(shortTaskId(null)).toBe('--');
  });
});

describe('toMillis', () => {
  it('reads epoch seconds, epoch milliseconds and ISO strings', () => {
    expect(toMillis(1764000000)).toBe(1764000000000);
    expect(toMillis(1764000000123)).toBe(1764000000123);
    expect(toMillis('1764000000')).toBe(1764000000000);
    expect(toMillis('2026-11-02T14:31:55.000Z')).toBe(Date.parse('2026-11-02T14:31:55.000Z'));
  });

  it('has no time for a missing or broken value', () => {
    expect(toMillis(null)).toBeNull();
    expect(toMillis('not a date')).toBeNull();
  });
});

const EVENT = {
  timestamp: '2026-11-02T14:31:55.000Z',
  requestUuid: 'r1',
  method: 'SendMessage',
  keyUuid: 'k1',
  keyName: 'orchestrator-key',
  groupName: 'agents',
  state: 'TASK_STATE_WORKING',
  hops: 1,
  denied: '',
};

describe('taskTimelineItems', () => {
  it('lists the calls oldest first', () => {
    const items = taskTimelineItems([
      { ...EVENT, requestUuid: 'r2', timestamp: '2026-11-02T14:32:10.000Z', state: 'TASK_STATE_COMPLETED' },
      EVENT,
    ]);

    expect(items.map(({ requestUuid }) => requestUuid)).toEqual(['r1', 'r2']);
  });

  it('shows method, caller, group, state and hops', () => {
    const [item] = taskTimelineItems([EVENT]);

    expect(item.title).toBe('SendMessage');
    expect(item.refused).toBe(false);
    expect(item.tone).toBe('primary');
    expect(item.fields).toEqual([
      { name: 'method', value: 'SendMessage' },
      { name: 'caller', value: 'orchestrator-key' },
      { name: 'group', value: 'agents' },
      { name: 'state', value: 'Working' },
      { name: 'hops', value: '1' },
    ]);
  });

  it('highlights a refusal with its reason', () => {
    const [item] = taskTimelineItems([{
      ...EVENT, method: 'GetTask', keyName: 'other', state: '', denied: 'hop_limit',
    }]);

    expect(item.title).toBe('Refused — hop limit');
    expect(item.refused).toBe(true);
    expect(item.tone).toBe('error');
    expect(item.fields).toEqual([
      { name: 'method', value: 'GetTask' },
      { name: 'caller', value: 'other' },
      { name: 'group', value: 'agents' },
      { name: 'hops', value: '1' },
    ]);
  });

  it('gives each call the tone of the state it left the task in', () => {
    const tones = taskTimelineItems([
      { ...EVENT, state: 'TASK_STATE_INPUT_REQUIRED' },
      { ...EVENT, state: 'TASK_STATE_COMPLETED' },
      { ...EVENT, state: 'TASK_STATE_FAILED' },
      { ...EVENT, state: 'TASK_STATE_CANCELED' },
    ]).map(({ tone }) => tone);

    expect(tones).toEqual(['warning', 'success', 'error', 'muted']);
  });

  it('shows a call by a deleted key without a caller', () => {
    const [item] = taskTimelineItems([{ ...EVENT, keyName: null }]);

    expect(item.fields.map(({ name }) => name)).not.toContain('caller');
  });

  it('lists nothing without events', () => {
    expect(taskTimelineItems()).toEqual([]);
  });
});

const CATALOG = [
  { routeName: 'support', agents: [{ alias: 'researcher' }, { alias: 'writer' }] },
  { routeName: 'billing', agents: [{ alias: 'researcher' }, { alias: 'auditor' }] },
  { routeName: 'chat', agents: [] },
];

describe('agentFilterOptions', () => {
  it('offers every agent once, sorted, when no route is selected', () => {
    expect(agentFilterOptions(CATALOG).map(({ value }) => value)).toEqual(['auditor', 'researcher', 'writer']);
  });

  it('offers the agents of the selected routes', () => {
    expect(agentFilterOptions(CATALOG, ['billing']).map(({ value }) => value)).toEqual(['auditor', 'researcher']);
  });
});

const TASK = { routeName: 'support', agentAlias: 'researcher', taskId: 'a/b' };

describe('taskSelectionParam', () => {
  it('names the task by route, agent and id, keeping a slash of the id apart', () => {
    expect(taskSelectionParam(TASK)).toBe('support/researcher/a%2Fb');
  });

  it('reads back as the same task', () => {
    expect(parseTaskSelectionParam(taskSelectionParam(TASK))).toEqual(TASK);
  });
});

describe('parseTaskSelectionParam', () => {
  it.each([null, '', 'support/researcher', 'support//t1', 'a/b/c/d', 'support/researcher/%E0%A4%A'])('has no task for %j', (value) => {
    expect(parseTaskSelectionParam(value)).toBeNull();
  });
});

describe('selectedTask', () => {
  const items = [
    { routeName: 'support', agentAlias: 'writer', taskId: 't1' },
    { routeName: 'support', agentAlias: 'researcher', taskId: 't2' },
  ];

  it('picks the task named in the URL, even off the page', () => {
    expect(selectedTask(items, 'billing/auditor/t9')).toEqual({ routeName: 'billing', agentAlias: 'auditor', taskId: 't9' });
  });

  it('falls back to the first task of the page', () => {
    expect(selectedTask(items, null)).toBe(items[0]);
  });

  it('has no task on an empty page', () => {
    expect(selectedTask([], null)).toBeNull();
  });
});

describe('isSelectedTask', () => {
  it('matches the selected task', () => {
    const task = { routeName: 'support', agentAlias: 'researcher', taskId: 't1' };

    expect(isSelectedTask(task, { routeName: 'support', agentAlias: 'researcher', taskId: 't1' })).toBe(true);
    expect(isSelectedTask(task, { routeName: 'billing', agentAlias: 'researcher', taskId: 't1' })).toBe(false);
    expect(isSelectedTask(task, null)).toBe(false);
  });
});

describe('TASK_STATE_OPTIONS', () => {
  it('ends with the refused calls, which are not a task state', () => {
    expect(TASK_STATE_OPTIONS.at(-1)).toEqual({ label: 'Refused (no task)', value: A2A_REFUSED_FILTER });
  });
});

describe('selectedRefusedCall', () => {
  const calls = [{ requestUuid: 'a' }, { requestUuid: 'b' }];

  it('selects the call named in the URL, else the first one', () => {
    expect(selectedRefusedCall(calls, 'b')).toBe(calls[1]);
    expect(selectedRefusedCall(calls, null)).toBe(calls[0]);
    expect(selectedRefusedCall(calls, 'agents/indexer/t1')).toBe(calls[0]);
  });

  it('selects nothing on an empty page', () => {
    expect(selectedRefusedCall([], 'a')).toBeNull();
  });
});

describe('formatTaskDuration', () => {
  it.each([
    [null, '--'],
    [0, '0 ms'],
    [850, '850 ms'],
    [42_500, '42s'],
    [125_000, '2m 5s'],
    [3_900_000, '1h 5m'],
    [97_200_000, '1d 3h'],
  ])('formats %s ms as %s', (ms, label) => {
    expect(formatTaskDuration(ms)).toBe(label);
  });
});

describe('taskJourneySteps', () => {
  it('gives each closed state its duration and the current one none', () => {
    const steps = taskJourneySteps([
      { state: 'TASK_STATE_WORKING', enteredAt: '2026-11-02T14:31:55Z', durationMs: 3000 },
      { state: 'TASK_STATE_INPUT_REQUIRED', enteredAt: '2026-11-02T14:31:58Z', durationMs: null },
    ]);

    expect(steps).toEqual([
      {
        key: '0-TASK_STATE_WORKING', state: 'TASK_STATE_WORKING', time: Date.parse('2026-11-02T14:31:55Z'), duration: '3s',
      },
      {
        key: '1-TASK_STATE_INPUT_REQUIRED', state: 'TASK_STATE_INPUT_REQUIRED', time: Date.parse('2026-11-02T14:31:58Z'), duration: null,
      },
    ]);
  });

  it('has no step without states', () => {
    expect(taskJourneySteps()).toEqual([]);
  });
});

describe('inputWaitLabel', () => {
  it('says when the task never waited', () => {
    expect(inputWaitLabel({ inputWaitMs: 0, inputWaitOngoing: false })).toBe('None');
    expect(inputWaitLabel()).toBe('None');
  });

  it('shows the total wait', () => {
    expect(inputWaitLabel({ inputWaitMs: 125_000, inputWaitOngoing: false })).toBe('2m 5s');
  });

  it('flags a wait still going on', () => {
    expect(inputWaitLabel({ inputWaitMs: 125_000, inputWaitOngoing: true })).toBe('2m 5s, still waiting');
  });
});
