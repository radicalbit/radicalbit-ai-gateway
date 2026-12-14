import { A2A_REFUSED_FILTER } from '@State/a2a/helpers';

// A2A task states as the gateway stores them (`TASK_STATE_*`), in lifecycle order.
const TASK_STATES = [
  { value: 'TASK_STATE_SUBMITTED', key: 'submitted', label: 'Submitted' },
  { value: 'TASK_STATE_WORKING', key: 'working', label: 'Working' },
  { value: 'TASK_STATE_INPUT_REQUIRED', key: 'input_required', label: 'Input required' },
  { value: 'TASK_STATE_AUTH_REQUIRED', key: 'auth_required', label: 'Auth required' },
  { value: 'TASK_STATE_COMPLETED', key: 'completed', label: 'Completed' },
  { value: 'TASK_STATE_FAILED', key: 'failed', label: 'Failed' },
  { value: 'TASK_STATE_REJECTED', key: 'rejected', label: 'Rejected' },
  { value: 'TASK_STATE_CANCELED', key: 'canceled', label: 'Canceled' },
];

// The last option is not a state: it lists the calls refused before any task existed.
const TASK_STATE_OPTIONS = [
  ...TASK_STATES.map(({ label, value }) => ({ label, value })),
  { label: 'Refused (no task)', value: A2A_REFUSED_FILTER },
];

const STATE_COLORS = {
  submitted: 'blue',
  working: 'blue',
  input_required: 'orange',
  auth_required: 'orange',
  completed: 'green',
  failed: 'red',
  rejected: 'red',
  canceled: 'grey',
};

// Design-system Tag props per colour. The design system has no blue tag: blue is the info colour on an outlined tag.
const TAG_PROPS_BY_COLOR = {
  blue: { type: 'secondary-outlined', style: { backgroundColor: 'rgba(var(--coo-rgb-info), 0.1)', borderColor: 'var(--coo-info)' } },
  orange: { type: 'warning-outlined' },
  green: { type: 'success-outlined' },
  red: { type: 'error-outlined' },
  grey: { type: 'secondary-outlined-light' },
};

const TIMELINE_TONES_BY_COLOR = {
  blue: 'primary',
  orange: 'warning',
  green: 'success',
  red: 'error',
  grey: 'muted',
};

// Accepts `TASK_STATE_INPUT_REQUIRED`, `input-required` (A2A 0.x JSON) and British `cancelled`.
const normalizeTaskState = (state) => {
  if (!state) {
    return null;
  }

  const key = String(state).replace(/^TASK_STATE_/i, '').replace(/-/g, '_').toLowerCase();

  return key === 'cancelled' ? 'canceled' : key;
};

const taskStateLabel = (state) => {
  const key = normalizeTaskState(state);

  if (!key) {
    return '--';
  }

  const known = TASK_STATES.find((s) => s.key === key);

  return known ? known.label : key;
};

const taskStateColor = (state) => STATE_COLORS[normalizeTaskState(state)] ?? 'grey';

const taskStateTagProps = (state) => TAG_PROPS_BY_COLOR[taskStateColor(state)];

const REFUSAL_LABELS = {
  hop_limit: 'Refused — hop limit',
  unauthenticated: 'Refused — unauthenticated',
  not_member: 'Refused — not a member of the route groups',
  upstream_unreachable: 'Refused — agent unreachable',
  invalid: 'Refused — invalid request',
  limit_exceeded: 'Refused — rate or budget limit',
};

const refusalLabel = (denied) => {
  if (!denied) {
    return null;
  }

  return REFUSAL_LABELS[denied] ?? `Refused — ${denied.replace(/_/g, ' ')}`;
};

const SHORT_ID_LENGTH = 8;

const shortTaskId = (taskId) => {
  if (!taskId) {
    return '--';
  }

  return taskId.length > SHORT_ID_LENGTH ? `${taskId.slice(0, SHORT_ID_LENGTH)}…` : taskId;
};

// The API may send epoch seconds (ClickHouse rows) or ISO strings (Postgres rows): both become epoch milliseconds.
const toMillis = (timestamp) => {
  if (timestamp === null || timestamp === undefined || timestamp === '') {
    return null;
  }

  if (typeof timestamp === 'number') {
    return timestamp < 1e12 ? timestamp * 1000 : timestamp;
  }

  const numeric = Number(timestamp);

  if (!Number.isNaN(numeric)) {
    return toMillis(numeric);
  }

  const parsed = Date.parse(timestamp);

  return Number.isNaN(parsed) ? null : parsed;
};

const isShown = (value) => value !== undefined && value !== null && value !== '';

const timelineFields = ({ method, keyName, groupName, state, hops }) => [
  { name: 'method', value: method },
  { name: 'caller', value: keyName },
  { name: 'group', value: groupName },
  { name: 'state', value: isShown(state) ? taskStateLabel(state) : null },
  { name: 'hops', value: hops },
]
  .filter(({ value }) => isShown(value))
  .map(({ name, value }) => ({ name, value: String(value) }));

// One timeline item per A2A invocation of the task, oldest first; refusals carry their reason and the error tone.
const taskTimelineItems = (events = []) => events
  .map((event, index) => ({ event, index, time: toMillis(event.timestamp) }))
  .sort((a, b) => (a.time ?? 0) - (b.time ?? 0) || a.index - b.index)
  .map(({ event, index, time }) => {
    const refusal = refusalLabel(event.denied);

    return {
      key: `${index}-${event.requestUuid ?? ''}`,
      time,
      requestUuid: event.requestUuid ?? null,
      title: refusal ?? event.method ?? 'A2A call',
      refused: !!refusal,
      tone: refusal ? 'error' : TIMELINE_TONES_BY_COLOR[taskStateColor(event.state)],
      fields: timelineFields(event),
    };
  });

// How long a task stayed in a state: from milliseconds to days, in its two largest units (`1h 5m`).
const formatTaskDuration = (ms) => {
  if (ms === null || ms === undefined) {
    return '--';
  }

  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }

  const seconds = Math.floor(ms / 1000);
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);

  if (days) {
    return `${days}d ${hours}h`;
  }

  if (hours) {
    return `${hours}h ${minutes}m`;
  }

  if (minutes) {
    return `${minutes}m ${seconds % 60}s`;
  }

  return `${seconds}s`;
};

// One step per state the task entered, oldest first. The current state has no duration: it is still going on.
const taskJourneySteps = (states = []) => states.map(({ state, enteredAt, durationMs }, index) => ({
  key: `${index}-${state}`,
  state,
  time: toMillis(enteredAt),
  duration: isShown(durationMs) ? formatTaskDuration(durationMs) : null,
}));

// The time the task waited for its caller (input or auth required), counted up to now while it still waits.
const inputWaitLabel = ({ inputWaitMs, inputWaitOngoing } = {}) => {
  if (inputWaitOngoing) {
    return `${formatTaskDuration(inputWaitMs)}, still waiting`;
  }

  return inputWaitMs ? formatTaskDuration(inputWaitMs) : 'None';
};

// The agents of the selected routes (all routes when none is selected), each alias once.
const agentFilterOptions = (catalog = [], selectedRoutes = []) => {
  const aliases = catalog
    .filter(({ routeName }) => selectedRoutes.length === 0 || selectedRoutes.includes(routeName))
    .flatMap(({ agents = [] }) => agents.map(({ alias }) => alias));

  return [...new Set(aliases)]
    .sort((a, b) => a.localeCompare(b))
    .map((alias) => ({ label: alias, value: alias }));
};

// The `task` query param names a task by route, agent and task id, each URI-encoded so that `/` can join them.
const taskSelectionParam = ({ routeName, agentAlias, taskId }) => [routeName, agentAlias, taskId]
  .map(encodeURIComponent)
  .join('/');

const parseTaskSelectionParam = (value) => {
  const parts = value ? value.split('/') : [];

  if (parts.length !== 3 || parts.some((part) => !part)) {
    return null;
  }

  try {
    const [routeName, agentAlias, taskId] = parts.map(decodeURIComponent);

    return { routeName, agentAlias, taskId };
  } catch {
    return null;
  }
};

// The task named in the URL, else the first task of the page (as the Requests tab selects its first request).
const selectedTask = (items = [], value = null) => parseTaskSelectionParam(value) ?? items[0] ?? null;

const isSelectedTask = (task, selected) => !!selected
  && task.routeName === selected.routeName
  && task.agentAlias === selected.agentAlias
  && task.taskId === selected.taskId;

const taskRowKey = ({ routeName, agentAlias, taskId }) => `${routeName}/${agentAlias}/${taskId}`;

// A refused call has no task: it is named by its request uuid, in the same `task` query param.
const selectedRefusedCall = (items = [], value = null) => items.find(({ requestUuid }) => requestUuid === value) ?? items[0] ?? null;

export {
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
  taskRowKey,
  taskSelectionParam,
  taskStateColor,
  taskStateLabel,
  taskStateTagProps,
  taskTimelineItems,
  toMillis,
};
