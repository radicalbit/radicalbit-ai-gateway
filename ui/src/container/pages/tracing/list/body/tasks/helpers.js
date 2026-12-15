import { A2A_TASK_STATE_LABELS, A2aTaskStateEnum } from '@Src/constants';
import { formatOffset, isShown } from '../requests/helpers';
import {
  JOURNEY_CAUSES, REFUSAL_LABELS, RESUMED_CAUSE, TASK_STATE_TAG, TERMINAL_STATES, UNKNOWN_STATE_TAG, WAITING_STATES, WORKING_STATES,
} from './constants';

const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;
const SECONDS_PER_HOUR = 3600;
const SECONDS_PER_DAY = 86400;

const taskKey = ({ routeName, agentId, taskId }) => [routeName, agentId, taskId]
  .map(encodeURIComponent)
  .join('/');

const taskStateLabel = (state) => A2A_TASK_STATE_LABELS[state] ?? state;

const taskStateTag = (state) => TASK_STATE_TAG[state] ?? UNKNOWN_STATE_TAG;

const refusalLabel = (denied) => REFUSAL_LABELS[denied] ?? denied;

const isTerminalState = (state) => TERMINAL_STATES.includes(state);

const isResumed = (state, previousState) => state === A2aTaskStateEnum.WORKING && WAITING_STATES.includes(previousState);

const formatTaskDuration = (ms) => {
  if (ms === null || ms === undefined) {
    return '--';
  }

  if (ms < MS_PER_SECOND) {
    return formatOffset(ms);
  }

  const seconds = Math.floor(ms / MS_PER_SECOND);
  const days = Math.floor(seconds / SECONDS_PER_DAY);
  const hours = Math.floor((seconds % SECONDS_PER_DAY) / SECONDS_PER_HOUR);
  const minutes = Math.floor((seconds % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE);

  if (days) {
    return `${days}d ${hours}h`;
  }

  if (hours) {
    return `${hours}h ${minutes}m`;
  }

  if (minutes) {
    return `${minutes}m ${seconds % SECONDS_PER_MINUTE}s`;
  }

  return `${seconds}s`;
};

const timelineFields = ({ groupName, hops, keyName, method, state }) => [
  { name: 'method', value: method },
  { name: 'caller', value: keyName },
  { name: 'group', value: groupName },
  { name: 'state', value: state ? taskStateLabel(state) : null },
  { name: 'hops', value: hops },
]
  .filter(isShown)
  .map(({ name, value }) => ({ name, value: String(value) }));

const taskTimelineItems = (events = []) => {
  const sortedEvents = events
    .map((event, index) => ({ event, index, time: Date.parse(event.timestamp) }))
    .sort((a, b) => a.time - b.time || a.index - b.index);

  const firstTime = sortedEvents[0]?.time;

  return sortedEvents.map(({ event, index, time }) => ({
    key: `${index}-${event.requestUuid}`,
    time,
    offsetMs: time - firstTime,
    requestUuid: event.requestUuid,
    method: event.method,
    denied: event.denied || null,
    tone: event.denied ? 'error' : taskStateTag(event.state).tone,
    fields: timelineFields(event),
  }));
};

const processingCause = (callerName) => {
  if (callerName) {
    return `Request from ${callerName}, answered in one response`;
  }

  return 'Request answered in one response';
};

const journeyCause = (state, previousState = null) => {
  if (isResumed(state, previousState)) {
    return RESUMED_CAUSE;
  }

  return JOURNEY_CAUSES[state] ?? state;
};

const taskJourneyRows = (journey, now = Date.now(), callerName = null) => {
  const states = journey?.states ?? [];

  if (states.length === 0) {
    return [];
  }

  const rows = [];
  const [first] = states;

  if (typeof first.observedAfterMs === 'number') {
    rows.push({
      key: 'processing',
      processing: true,
      state: null,
      time: Date.parse(first.enteredAt) - first.observedAfterMs,
      durationMs: first.observedAfterMs,
      final: false,
      ongoing: false,
      cause: processingCause(callerName),
      requestUuid: first.requestUuid ?? null,
    });
  }

  states.forEach(({ durationMs, enteredAt, requestUuid, state }, index) => {
    const time = Date.parse(enteredAt);
    const last = index === states.length - 1;
    const final = last && isTerminalState(state);
    const ongoing = last && !final;
    const previousState = states[index - 1]?.state ?? null;
    let ms = durationMs ?? 0;

    if (final) {
      ms = 0;
    } else if (ongoing) {
      ms = Math.max(0, now - time);
    }

    rows.push({
      key: `${index}-${state}`,
      processing: false,
      state,
      time,
      durationMs: ms,
      final,
      ongoing,
      cause: journeyCause(state, previousState),
      requestUuid: isResumed(state, previousState) ? requestUuid ?? null : null,
    });
  });

  const startTime = rows[0].time;

  return rows.map((row) => ({ ...row, offsetMs: row.time - startTime }));
};

const journeyDurationLabel = ({ durationMs, final, ongoing }) => {
  if (final) {
    return 'final';
  }

  if (ongoing) {
    return `${formatTaskDuration(durationMs)} · ongoing`;
  }

  return formatTaskDuration(durationMs);
};

const sumDurations = (rows) => rows.reduce((total, { durationMs }) => total + durationMs, 0);

const taskJourneySummary = (rows = []) => {
  const last = rows.at(-1);
  const working = rows.filter(({ processing, state }) => processing || WORKING_STATES.includes(state));
  const waiting = rows.filter(({ state }) => WAITING_STATES.includes(state));

  return {
    totalMs: sumDurations(rows),
    workingMs: working.length > 0 ? sumDurations(working) : null,
    waitingMs: sumDurations(waiting),
    waitingOngoing: !!last?.ongoing && WAITING_STATES.includes(last.state),
    singleResponse: rows.some(({ processing }) => processing),
    state: last?.state ?? null,
    final: !!last?.final,
  };
};

const journeyCallerName = ({ events = [], journey, task } = {}) => {
  const requestUuid = journey?.states?.[0]?.requestUuid;
  const event = requestUuid ? events.find((e) => e.requestUuid === requestUuid) : null;

  return event?.keyName || task?.ownerKeyName || null;
};

const journeyWaitingLabel = (waitingMs, ongoing) => {
  if (ongoing) {
    return `${formatTaskDuration(waitingMs)} · ongoing`;
  }

  return waitingMs ? formatTaskDuration(waitingMs) : 'None';
};

const journeyBarWidths = (rows = [], minPercent = 4) => {
  const n = rows.length;

  if (n === 0) {
    return [];
  }

  const total = sumDurations(rows);

  if (total === 0 || n * minPercent >= 100) {
    return rows.map(() => 100 / n);
  }

  const share = 100 - n * minPercent;

  return rows.map(({ durationMs }) => minPercent + (share * durationMs) / total);
};

const agentFilterOptions = (catalog = [], selectedRoutes = []) => {
  const agentIds = catalog
    .filter(({ routeName }) => selectedRoutes.length === 0 || selectedRoutes.includes(routeName))
    .flatMap(({ agents = [] }) => agents.map(({ agentId }) => agentId));

  return [...new Set(agentIds)]
    .sort((a, b) => a.localeCompare(b))
    .map((agentId) => ({ label: agentId, value: agentId }));
};

export {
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
};
