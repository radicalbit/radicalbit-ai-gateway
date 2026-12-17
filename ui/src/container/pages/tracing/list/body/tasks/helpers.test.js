import { describe, expect, it } from 'vitest';
import { formatOffset } from '../requests/helpers';
import {
  agentFilterOptions,
  formatTaskDuration,
  isTerminalState,
  journeyBarWidths,
  journeyCallerName,
  journeyCause,
  journeyDurationLabel,
  journeyWaitingLabel,
  refusalLabel,
  taskJourneyRows,
  taskJourneySummary,
  taskKey,
  taskStateLabel,
  taskStateTag,
  taskTimelineItems,
} from './helpers';

describe('taskStateTag', () => {
  it('uses the stock tag type of each state', () => {
    expect(taskStateTag('TASK_STATE_WORKING').type).toBe('primary-outlined');
    expect(taskStateTag('TASK_STATE_INPUT_REQUIRED').type).toBe('warning-outlined');
    expect(taskStateTag('TASK_STATE_COMPLETED').type).toBe('success-outlined');
    expect(taskStateTag('TASK_STATE_FAILED').type).toBe('error-outlined');
    expect(taskStateTag('TASK_STATE_CANCELED').type).toBe('secondary-outlined-light');
  });

  it('shows an unknown state as muted', () => {
    expect(taskStateTag('TASK_STATE_PAUSED').tone).toBe('muted');
    expect(taskStateTag(null).tone).toBe('muted');
  });
});

describe('taskStateLabel', () => {
  it('names the known states', () => {
    expect(taskStateLabel('TASK_STATE_AUTH_REQUIRED')).toBe('Auth required');
  });

  it('shows an unknown state as it is', () => {
    expect(taskStateLabel('TASK_STATE_PAUSED')).toBe('TASK_STATE_PAUSED');
  });
});

describe('refusalLabel', () => {
  it('says why the gateway refused a call', () => {
    expect(refusalLabel('hop_limit')).toBe('Hop limit');
    expect(refusalLabel('not_member')).toBe('Not a member of the route groups');
  });

  it('shows an unknown reason as it is', () => {
    expect(refusalLabel('quota_exceeded')).toBe('quota_exceeded');
  });
});

describe('taskKey', () => {
  it('names the task by route, agent and id, keeping a slash of the id apart', () => {
    expect(taskKey({ routeName: 'support', agentId: 'researcher', taskId: 'a/b' })).toBe('support/researcher/a%2Fb');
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
  it('lists the calls oldest first, with their offset from the first one', () => {
    const items = taskTimelineItems([
      { ...EVENT, requestUuid: 'r2', timestamp: '2026-11-02T14:32:10.000Z', state: 'TASK_STATE_COMPLETED' },
      EVENT,
    ]);

    expect(items.map(({ offsetMs, requestUuid }) => [requestUuid, offsetMs])).toEqual([['r1', 0], ['r2', 15_000]]);
  });

  it('shows method, caller, group, state and hops', () => {
    const [item] = taskTimelineItems([EVENT]);

    expect(item.method).toBe('SendMessage');
    expect(item.denied).toBeNull();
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
    const [item] = taskTimelineItems([{ ...EVENT, state: '', denied: 'hop_limit' }]);

    expect(item.denied).toBe('hop_limit');
    expect(item.tone).toBe('error');
    expect(item.fields.map(({ name }) => name)).not.toContain('state');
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
  { routeName: 'support', agents: [{ agentId: 'researcher' }, { agentId: 'writer' }] },
  { routeName: 'billing', agents: [{ agentId: 'researcher' }, { agentId: 'auditor' }] },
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

describe('formatTaskDuration', () => {
  it('shows a dash when there is no value', () => {
    expect(formatTaskDuration(null)).toBe('--');
  });

  it('shows less than a second as the Requests tab offsets do', () => {
    expect(formatTaskDuration(850)).toBe(formatOffset(850));
  });

  it('shows the two largest units from a second up', () => {
    expect(formatTaskDuration(42_500)).toBe('42s');
    expect(formatTaskDuration(125_000)).toBe('2m 5s');
    expect(formatTaskDuration(3_900_000)).toBe('1h 5m');
    expect(formatTaskDuration(97_200_000)).toBe('1d 3h');
  });
});

const T0 = Date.parse('2026-11-02T14:31:55Z');

const at = (seconds) => new Date(T0 + seconds * 1000).toISOString();

describe('journeyCause', () => {
  it('explains each state', () => {
    expect(journeyCause('TASK_STATE_SUBMITTED')).toBe('Task created by the agent');
    expect(journeyCause('TASK_STATE_WORKING', 'TASK_STATE_SUBMITTED')).toBe('Agent working');
    expect(journeyCause('TASK_STATE_INPUT_REQUIRED', 'TASK_STATE_WORKING')).toBe('Waiting for the caller\'s input');
    expect(journeyCause('TASK_STATE_COMPLETED', 'TASK_STATE_WORKING')).toBe('Finished');
    expect(journeyCause('TASK_STATE_REJECTED')).toBe('Rejected by the agent');
  });

  it('explains a working state after a wait as the caller\'s answer', () => {
    expect(journeyCause('TASK_STATE_WORKING', 'TASK_STATE_INPUT_REQUIRED')).toBe('Caller answered · agent working again');
    expect(journeyCause('TASK_STATE_WORKING', 'TASK_STATE_AUTH_REQUIRED')).toBe('Caller answered · agent working again');
  });

  it('shows an unknown state as it is', () => {
    expect(journeyCause('TASK_STATE_PAUSED')).toBe('TASK_STATE_PAUSED');
  });
});

describe('isTerminalState', () => {
  it('knows the states a task never leaves', () => {
    expect(['TASK_STATE_COMPLETED', 'TASK_STATE_FAILED', 'TASK_STATE_REJECTED', 'TASK_STATE_CANCELED'].every(isTerminalState)).toBe(true);
    expect(['TASK_STATE_WORKING', 'TASK_STATE_INPUT_REQUIRED', null].some(isTerminalState)).toBe(false);
  });
});

describe('taskJourneyRows', () => {
  const answer = 'a2cc3865-2b09-442e-bdfe-8bad85bfd353';
  const journey = {
    states: [
      { state: 'TASK_STATE_SUBMITTED', enteredAt: at(0), durationMs: 8, requestUuid: 'r1' },
      { state: 'TASK_STATE_WORKING', enteredAt: at(0.008), durationMs: 5992, requestUuid: 'r1' },
      { state: 'TASK_STATE_INPUT_REQUIRED', enteredAt: at(6), durationMs: 2000, requestUuid: 'r1' },
      { state: 'TASK_STATE_WORKING', enteredAt: at(8), durationMs: 1000, requestUuid: answer },
      { state: 'TASK_STATE_COMPLETED', enteredAt: at(9), durationMs: null, requestUuid: answer },
    ],
  };

  it('gives each state its offset and duration, the terminal last one final', () => {
    const rows = taskJourneyRows(journey, T0 + 60_000);

    expect(rows.map(({ durationMs, final, offsetMs, ongoing }) => [offsetMs, durationMs, final, ongoing])).toEqual([
      [0, 8, false, false],
      [8, 5992, false, false],
      [6000, 2000, false, false],
      [8000, 1000, false, false],
      [9000, 0, true, false],
    ]);
  });

  it('links only the answer that resumed the task', () => {
    expect(taskJourneyRows(journey).map(({ requestUuid }) => requestUuid)).toEqual([null, null, null, answer, null]);
  });

  it('counts a current state up to now', () => {
    const states = [
      journey.states[0],
      journey.states[1],
      { ...journey.states[2], durationMs: null },
    ];

    expect(taskJourneyRows({ states }, T0 + 9000).at(-1)).toMatchObject({ durationMs: 3000, ongoing: true, final: false });
  });

  it('starts a task first seen in a non-streaming response with the processing of that call', () => {
    const rows = taskJourneyRows({
      states: [{
        state: 'TASK_STATE_COMPLETED', enteredAt: at(1), durationMs: null, requestUuid: 'r9', observedAfterMs: 881,
      }],
    }, T0, 'case-coordinator');

    expect(rows[0]).toMatchObject({
      processing: true,
      state: null,
      offsetMs: 0,
      durationMs: 881,
      requestUuid: 'r9',
      cause: 'Request from case-coordinator, answered in one response',
    });
    expect(rows[1]).toMatchObject({
      processing: false, state: 'TASK_STATE_COMPLETED', offsetMs: 881, final: true,
    });
  });

  it('names no caller when none is known', () => {
    const [row] = taskJourneyRows({ states: [{ state: 'TASK_STATE_COMPLETED', enteredAt: at(1), observedAfterMs: 5 }] });

    expect(row.cause).toBe('Request answered in one response');
  });

  it('has no row without states', () => {
    expect(taskJourneyRows()).toEqual([]);
    expect(taskJourneyRows({ states: [] })).toEqual([]);
  });
});

describe('journeyDurationLabel', () => {
  it('says final, ongoing or the duration', () => {
    expect(journeyDurationLabel({ durationMs: 0, final: true, ongoing: false })).toBe('final');
    expect(journeyDurationLabel({ durationMs: 125_000, final: false, ongoing: true })).toBe('2m 5s · ongoing');
    expect(journeyDurationLabel({ durationMs: 1316, final: false, ongoing: false })).toBe('1s');
  });
});

describe('taskJourneySummary', () => {
  it('sums the total, working (submitted included) and waiting times', () => {
    const rows = taskJourneyRows({
      states: [
        { state: 'TASK_STATE_SUBMITTED', enteredAt: at(0), durationMs: 1000 },
        { state: 'TASK_STATE_WORKING', enteredAt: at(1), durationMs: 3000 },
        { state: 'TASK_STATE_INPUT_REQUIRED', enteredAt: at(4), durationMs: 60_000 },
        { state: 'TASK_STATE_WORKING', enteredAt: at(64), durationMs: 6000 },
        { state: 'TASK_STATE_AUTH_REQUIRED', enteredAt: at(70), durationMs: 10_000 },
        { state: 'TASK_STATE_COMPLETED', enteredAt: at(80), durationMs: null },
      ],
    });

    expect(taskJourneySummary(rows)).toEqual({
      totalMs: 80_000, workingMs: 10_000, waitingMs: 70_000, waitingOngoing: false, singleResponse: false, state: 'TASK_STATE_COMPLETED', final: true,
    });
  });

  it('flags a wait still going on and counts it up to now', () => {
    const rows = taskJourneyRows({
      states: [
        { state: 'TASK_STATE_WORKING', enteredAt: at(0), durationMs: 2000 },
        { state: 'TASK_STATE_INPUT_REQUIRED', enteredAt: at(2), durationMs: null },
      ],
    }, T0 + 12_000);

    expect(taskJourneySummary(rows)).toMatchObject({
      totalMs: 12_000, workingMs: 2000, waitingMs: 10_000, waitingOngoing: true, final: false,
    });
  });

  it('counts a single-response call as working, and flags it', () => {
    const rows = taskJourneyRows({
      states: [{
        state: 'TASK_STATE_COMPLETED', enteredAt: at(1), durationMs: null, observedAfterMs: 881,
      }],
    });

    expect(taskJourneySummary(rows)).toMatchObject({ totalMs: 881, workingMs: 881, singleResponse: true });
  });

  it('is empty without rows', () => {
    expect(taskJourneySummary()).toEqual({
      totalMs: 0, workingMs: null, waitingMs: 0, waitingOngoing: false, singleResponse: false, state: null, final: false,
    });
  });
});

describe('journeyBarWidths', () => {
  it('sizes segments by duration, each at least the minimum', () => {
    const widths = journeyBarWidths([{ durationMs: 8 }, { durationMs: 5992 }, { durationMs: 2000 }, { durationMs: 0 }], 5);

    expect(widths.reduce((a, b) => a + b, 0)).toBeCloseTo(100);
    expect(widths[1]).toBeCloseTo(5 + (80 * 5992) / 8000);
    expect(widths[3]).toBe(5);
  });

  it('splits evenly when nothing lasted or the minimums fill the bar', () => {
    expect(journeyBarWidths([{ durationMs: 0 }, { durationMs: 0 }])).toEqual([50, 50]);
    expect(journeyBarWidths([{ durationMs: 1 }, { durationMs: 9 }], 50)).toEqual([50, 50]);
  });

  it('has no segment without rows', () => {
    expect(journeyBarWidths()).toEqual([]);
  });
});

describe('journeyCallerName', () => {
  const journey = { states: [{ state: 'TASK_STATE_COMPLETED', requestUuid: 'r1' }] };
  const task = { ownerKeyName: 'creator' };

  it('is the key of the request the task was first seen in', () => {
    const events = [{ requestUuid: 'r0', keyName: 'other' }, { requestUuid: 'r1', keyName: 'caller' }];

    expect(journeyCallerName({ events, journey, task })).toBe('caller');
  });

  it('falls back to the task creator, then to nobody', () => {
    expect(journeyCallerName({ events: [], journey, task })).toBe('creator');
    expect(journeyCallerName({ journey: { states: [] } })).toBeNull();
    expect(journeyCallerName()).toBeNull();
  });
});

describe('journeyWaitingLabel', () => {
  it('says None, the total wait, or that the task still waits', () => {
    expect(journeyWaitingLabel(0, false)).toBe('None');
    expect(journeyWaitingLabel(125_000, false)).toBe('2m 5s');
    expect(journeyWaitingLabel(125_000, true)).toBe('2m 5s · ongoing');
  });
});
