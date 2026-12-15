import { A2aTaskStateEnum } from '@Src/constants';

export const TASKS_PAGE_PARAM = 'tasks-page';

export const SELECTED_TASK_PARAM = 'task';

export const SELECTED_REFUSED_CALL_PARAM = 'refusedCall';

export const FILTER_PARAMS = ['projectUuid', 'routes', 'taskAgent', 'taskState'];

export const REFUSED_STATE_FILTER = 'REFUSED';

export const TERMINAL_STATES = [
  A2aTaskStateEnum.COMPLETED,
  A2aTaskStateEnum.FAILED,
  A2aTaskStateEnum.REJECTED,
  A2aTaskStateEnum.CANCELED,
];

export const WORKING_STATES = [A2aTaskStateEnum.SUBMITTED, A2aTaskStateEnum.WORKING];

export const WAITING_STATES = [A2aTaskStateEnum.INPUT_REQUIRED, A2aTaskStateEnum.AUTH_REQUIRED];

export const TASK_STATE_TAG = {
  [A2aTaskStateEnum.SUBMITTED]: { type: 'primary-outlined', tone: 'primary', className: 'bg-[var(--coo-primary)]' },
  [A2aTaskStateEnum.WORKING]: { type: 'primary-outlined', tone: 'primary', className: 'bg-[var(--coo-primary)]' },
  [A2aTaskStateEnum.INPUT_REQUIRED]: { type: 'warning-outlined', tone: 'warning', className: 'bg-[var(--coo-warning)]' },
  [A2aTaskStateEnum.AUTH_REQUIRED]: { type: 'warning-outlined', tone: 'warning', className: 'bg-[var(--coo-warning)]' },
  [A2aTaskStateEnum.COMPLETED]: { type: 'success-outlined', tone: 'success', className: 'bg-[var(--coo-success)]' },
  [A2aTaskStateEnum.FAILED]: { type: 'error-outlined', tone: 'error', className: 'bg-[var(--coo-error)]' },
  [A2aTaskStateEnum.REJECTED]: { type: 'error-outlined', tone: 'error', className: 'bg-[var(--coo-error)]' },
  [A2aTaskStateEnum.CANCELED]: { type: 'secondary-outlined-light', tone: 'muted', className: 'bg-[var(--coo-secondary-03)]' },
};

export const UNKNOWN_STATE_TAG = { type: 'secondary-outlined-light', tone: 'muted', className: 'bg-[var(--coo-secondary-03)]' };

export const PROCESSING_TAG = { type: 'dashed-secondary', tone: 'neutral', className: 'bg-[var(--coo-secondary-02)]' };

export const REFUSAL_LABELS = {
  hop_limit: 'Hop limit',
  unauthenticated: 'Unauthenticated',
  not_member: 'Not a member of the route groups',
  upstream_unreachable: 'Agent unreachable',
  invalid: 'Invalid request',
  limit_exceeded: 'Rate or budget limit',
};

export const JOURNEY_CAUSES = {
  [A2aTaskStateEnum.SUBMITTED]: 'Task created by the agent',
  [A2aTaskStateEnum.WORKING]: 'Agent working',
  [A2aTaskStateEnum.INPUT_REQUIRED]: 'Waiting for the caller\'s input',
  [A2aTaskStateEnum.AUTH_REQUIRED]: 'Waiting for the caller\'s authorization',
  [A2aTaskStateEnum.COMPLETED]: 'Finished',
  [A2aTaskStateEnum.FAILED]: 'Failed',
  [A2aTaskStateEnum.REJECTED]: 'Rejected by the agent',
  [A2aTaskStateEnum.CANCELED]: 'Canceled',
};

export const RESUMED_CAUSE = 'Caller answered · agent working again';
