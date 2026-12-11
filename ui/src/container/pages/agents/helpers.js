import { PathsEnum } from '@Src/constants';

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

const TASK_STATE_OPTIONS = TASK_STATES.map(({ label, value }) => ({ label, value }));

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
  not_owned: 'Refused — not the task owner',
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

const routeFilterOptions = (catalog = []) => catalog
  .filter(({ agents = [] }) => agents.length > 0)
  .map(({ routeName }) => ({ label: routeName, value: routeName }));

// The agents of the selected routes (all routes when none is selected), each alias once.
const agentFilterOptions = (catalog = [], selectedRoutes = []) => {
  const aliases = catalog
    .filter(({ routeName }) => selectedRoutes.length === 0 || selectedRoutes.includes(routeName))
    .flatMap(({ agents = [] }) => agents.map(({ alias }) => alias));

  return [...new Set(aliases)]
    .sort((a, b) => a.localeCompare(b))
    .map((alias) => ({ label: alias, value: alias }));
};

const taskDetailUrl = ({ routeName, agentAlias, taskId }, search = '') => (
  `/${PathsEnum.AGENTS}/tasks/${encodeURIComponent(routeName)}/${encodeURIComponent(agentAlias)}/${encodeURIComponent(taskId)}${search}`
);

const isSelectedTask = (task, params) => task.routeName === params.route
  && task.agentAlias === params.agent
  && task.taskId === params.taskId;

const taskRowKey = ({ routeName, agentAlias, taskId }) => `${routeName}/${agentAlias}/${taskId}`;

export {
  agentFilterOptions,
  isSelectedTask,
  normalizeTaskState,
  refusalLabel,
  routeFilterOptions,
  shortTaskId,
  TASK_STATE_OPTIONS,
  taskDetailUrl,
  taskRowKey,
  taskStateColor,
  taskStateLabel,
  taskStateTagProps,
  taskTimelineItems,
  toMillis,
};
