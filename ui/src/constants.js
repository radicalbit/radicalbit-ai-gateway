const GATEWAY_OWNER = 'gateway';
const pageSize = 20;
const requestsPageSize = 50;
const mcpKeysPageSize = 20;
const a2aKeysPageSize = 20;
const a2aTasksPageSize = 50;
const startPage = 1;
const DEFAULT_POLLING_INTERVAL = 2000;

const PathsEnum = {
  ALERTS: 'alerts',
  CONFIG: 'config',
  CONFIGURATIONS: 'configs',
  GROUPS: 'groups',
  CREDENTIALS: 'credentials',
  PROJECTS: 'projects',
  OBSERVABILITY: 'observability',
  ROUTES: 'routes',
  SECRETS: 'secrets',
  TRACING: 'tracing',
  USAGE: 'usage',
};

const SEARCH_PARAMS = {
  routes: 'searchRoute',
  groups: 'searchGroup',
  credentials: 'searchCredential',
  projects: 'searchProject',
  configurations: 'searchConfiguration',
  secrets: 'searchSecret',
};

const SortOrderEnum = {
  ASCEND: 'ascend',
  DESCEND: 'descend',
};

const NamespaceEnum = {};

const userLocale = navigator.languages && navigator.languages.length
  ? navigator.languages[0]
  : navigator.language || 'en-US';

const numberFormatterInt = (number) => {
  if (number === null || number === undefined) {
    return undefined;
  }

  return new Intl.NumberFormat(userLocale, { maximumFractionDigits: 0 }).format(number);
};

const numberFormatterFloat = (number, options = {}) => {
  if (number === null || number === undefined) {
    return undefined;
  }

  return new Intl.NumberFormat(userLocale, { maximumFractionDigits: 2, minimumFractionDigits: 2, ...options }).format(number);
};

const CHART_COLORS = ['#00E6C7', '#B61CD4', '#00A35C', '#D16900', '#006FFA', '#F33D23', '#ED32B9', '#FF8C00'];

const DATE_FORMAT = ' DD MMM YYYY, HH:mm:ss';

const DATE_FORMAT_SHORT = ' DD MMM YYYY';

const ROTATION_FORMAT = 'DD MMM YYYY, HH:mm';

const ConfigStatusEnum = {
  EMPTY: 'EMPTY',
  DRAFT: 'DRAFT',
  READY_TO_SERVE: 'READY_TO_SERVE',
  SERVED: 'SERVED',
};

const ConfigListFilterEnum = {
  ALL: 'all',
  PUBLISHED: 'published',
  REQUEST_TO_PUBLISH: 'request_to_publish',
  DRAFT: 'draft',
};

const CONFIG_LIST_FILTER_LABELS = {
  [ConfigListFilterEnum.ALL]: 'All',
  [ConfigListFilterEnum.PUBLISHED]: 'Published',
  [ConfigListFilterEnum.REQUEST_TO_PUBLISH]: 'Request to Publish',
  [ConfigListFilterEnum.DRAFT]: 'Draft',
};

const ProjectStatusEnum = {
  DEV: 'DEV',
  PROD: 'PROD',
};

const CredentialStateEnum = {
  ACTIVE: 'active',
  EXPIRING: 'expiring',
  EXPIRED: 'expired',
};

const RotationStateEnum = {
  NONE: 'none',
  IN_GRACE: 'in_grace',
  GRACE_ENDING: 'grace_ending',
  ROTATED: 'rotated',
};

const EXPIRES_ON_FORMAT = 'YYYY-MM-DD';

const SecretStatusEnum = {
  UNAVAILABLE: 'unavailable',
};

const AlertScopeEnum = {
  ROUTE: 'route',
  PROJECT: 'project',
  CREDENTIAL: 'credential',
};

const ALERT_SCOPE_LABELS = {
  [AlertScopeEnum.ROUTE]: 'Route',
  [AlertScopeEnum.PROJECT]: 'Project',
  [AlertScopeEnum.CREDENTIAL]: 'Credential',
};

const AlertTimeAggregationEnum = {
  INSTANT: 'instant',
  LIMIT_WINDOW: 'limit_window',
  WINDOW: 'window',
};

const ALERT_TIME_AGGREGATION_LABELS = {
  [AlertTimeAggregationEnum.INSTANT]: 'Instant',
  [AlertTimeAggregationEnum.LIMIT_WINDOW]: 'Limit window',
  [AlertTimeAggregationEnum.WINDOW]: 'Window',
};

const AlertWindowSizeEnum = {
  FIVE_MINUTES: '5m',
  FIFTEEN_MINUTES: '15m',
  ONE_HOUR: '1h',
  SIX_HOURS: '6h',
  ONE_DAY: '24h',
};

const ALERT_WINDOW_SIZE_LABELS = {
  [AlertWindowSizeEnum.FIVE_MINUTES]: '5 minutes',
  [AlertWindowSizeEnum.FIFTEEN_MINUTES]: '15 minutes',
  [AlertWindowSizeEnum.ONE_HOUR]: '1 hour',
  [AlertWindowSizeEnum.SIX_HOURS]: '6 hours',
  [AlertWindowSizeEnum.ONE_DAY]: '24 hours',
};

const AlertableEventAggregationEnum = {
  SELECTABLE: 'selectable',
  LIMIT_WINDOW: 'limit_window',
};

const AlertChannelEnum = {
  EMAIL: 'email',
};

const ALERT_CHANNEL_LABELS = {
  [AlertChannelEnum.EMAIL]: 'Email',
};

const RequestTypeEnum = {
  CHAT_COMPLETIONS: 'chat_completions',
  EMBEDDINGS: 'embeddings',
  TRANSCRIPTIONS: 'transcriptions',
  DECISION_MODEL: 'decision_model',
  MCP: 'mcp',
  A2A: 'a2a',
};

const REQUEST_TYPE_LABELS = {
  [RequestTypeEnum.CHAT_COMPLETIONS]: 'Chat',
  [RequestTypeEnum.EMBEDDINGS]: 'Embeddings',
  [RequestTypeEnum.TRANSCRIPTIONS]: 'Transcription',
  [RequestTypeEnum.DECISION_MODEL]: 'Decision model',
  [RequestTypeEnum.MCP]: 'MCP',
  [RequestTypeEnum.A2A]: 'A2A',
};

const A2aTaskStateEnum = {
  SUBMITTED: 'TASK_STATE_SUBMITTED',
  WORKING: 'TASK_STATE_WORKING',
  INPUT_REQUIRED: 'TASK_STATE_INPUT_REQUIRED',
  AUTH_REQUIRED: 'TASK_STATE_AUTH_REQUIRED',
  COMPLETED: 'TASK_STATE_COMPLETED',
  FAILED: 'TASK_STATE_FAILED',
  REJECTED: 'TASK_STATE_REJECTED',
  CANCELED: 'TASK_STATE_CANCELED',
};

const A2A_TASK_STATE_LABELS = {
  [A2aTaskStateEnum.SUBMITTED]: 'Submitted',
  [A2aTaskStateEnum.WORKING]: 'Working',
  [A2aTaskStateEnum.INPUT_REQUIRED]: 'Input required',
  [A2aTaskStateEnum.AUTH_REQUIRED]: 'Auth required',
  [A2aTaskStateEnum.COMPLETED]: 'Completed',
  [A2aTaskStateEnum.FAILED]: 'Failed',
  [A2aTaskStateEnum.REJECTED]: 'Rejected',
  [A2aTaskStateEnum.CANCELED]: 'Canceled',
};

export {
  A2aTaskStateEnum,
  A2A_TASK_STATE_LABELS,
  AlertScopeEnum,
  ALERT_SCOPE_LABELS,
  AlertTimeAggregationEnum,
  ALERT_TIME_AGGREGATION_LABELS,
  AlertWindowSizeEnum,
  ALERT_WINDOW_SIZE_LABELS,
  AlertableEventAggregationEnum,
  AlertChannelEnum,
  ALERT_CHANNEL_LABELS,
  ConfigListFilterEnum,
  CONFIG_LIST_FILTER_LABELS,
  ConfigStatusEnum,
  CredentialStateEnum,
  CHART_COLORS,
  DATE_FORMAT,
  DATE_FORMAT_SHORT,
  DEFAULT_POLLING_INTERVAL,
  EXPIRES_ON_FORMAT,
  GATEWAY_OWNER,
  SEARCH_PARAMS,
  NamespaceEnum,
  numberFormatterInt,
  numberFormatterFloat,
  pageSize,
  PathsEnum,
  ROTATION_FORMAT,
  RotationStateEnum,
  ProjectStatusEnum,
  RequestTypeEnum,
  REQUEST_TYPE_LABELS,
  SecretStatusEnum,
  SortOrderEnum,
  startPage,
  a2aKeysPageSize,
  a2aTasksPageSize,
  mcpKeysPageSize,
  requestsPageSize,
};
