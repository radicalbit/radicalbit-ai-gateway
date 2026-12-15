import { DATE_FORMAT } from '@Src/constants';
import { formatInt, formatText } from '@Src/helpers/column-formatters';
import formatCost from '@Src/helpers/format-cost';
import { RelativeDateTime, Tag } from '@radicalbit/radicalbit-design-system';
import { RELATIVE_DATE_REFRESH_SECONDS, RELATIVE_DATE_THRESHOLD } from '../requests/constants';
import { CredentialLink, GroupLink, RequestLink } from '../requests/entity-links';
import { PROCESSING_TAG } from './constants';
import { formatTaskDuration, journeyDurationLabel } from './helpers';
import RefusalTag from './refusal-tag';
import TaskId from './task-id';
import TaskStateTag from './task-state-tag';

function Caller({ groupName, groupUuid, keyName }) {
  return (
    <div className="flex flex-col">
      <CredentialLink apiKeyName={keyName} />

      <span className="text-xs">
        <GroupLink groupName={groupName} groupUuid={groupUuid} />
      </span>
    </div>
  );
}

function Timestamp({ seconds }) {
  return <RelativeDateTime format={DATE_FORMAT} formatTooltip={DATE_FORMAT} refreshInterval={RELATIVE_DATE_REFRESH_SECONDS} threshold={RELATIVE_DATE_THRESHOLD} timestamp={seconds * 1000} withTooltip />;
}

const columns = [
  {
    title: 'Agent',
    dataIndex: 'agentAlias',
    align: 'left',
    render: formatText,
  },
  {
    title: 'Task',
    dataIndex: 'taskId',
    align: 'left',
    render: (taskId) => <TaskId taskId={taskId} />,
  },
  {
    title: 'State',
    dataIndex: 'state',
    align: 'left',
    render: (state) => <TaskStateTag state={state} />,
  },
  {
    title: 'Created by',
    dataIndex: 'ownerKeyName',
    align: 'left',
    render: (_, { ownerGroupName, ownerGroupUuid, ownerKeyName }) => <Caller groupName={ownerGroupName} groupUuid={ownerGroupUuid} keyName={ownerKeyName} />,
  },
  {
    title: 'Hops',
    dataIndex: 'hops',
    align: 'right',
    render: formatInt,
  },
  {
    title: 'Route',
    dataIndex: 'routeName',
    align: 'left',
    render: formatText,
  },
  {
    title: 'Updated',
    dataIndex: 'updatedAt',
    align: 'right',
    render: (updatedAt) => <Timestamp seconds={updatedAt} />,
  },
];

const refusedCallColumns = [
  {
    title: 'Agent',
    dataIndex: 'agentAlias',
    align: 'left',
    render: formatText,
  },
  {
    title: 'Method',
    dataIndex: 'method',
    align: 'left',
    render: formatText,
  },
  {
    title: 'Reason',
    dataIndex: 'denied',
    align: 'left',
    render: (denied) => <RefusalTag denied={denied} />,
  },
  {
    title: 'Caller',
    dataIndex: 'keyName',
    align: 'left',
    render: (_, { groupName, groupUuid, keyName }) => <Caller groupName={groupName} groupUuid={groupUuid} keyName={keyName} />,
  },
  {
    title: 'Hops',
    dataIndex: 'hops',
    align: 'right',
    render: formatInt,
  },
  {
    title: 'Route',
    dataIndex: 'routeName',
    align: 'left',
    render: formatText,
  },
  {
    title: 'Time',
    dataIndex: 'timestamp',
    align: 'right',
    render: (timestamp) => <Timestamp seconds={timestamp} />,
  },
];

const journeyColumns = [
  {
    title: 'Start',
    dataIndex: 'offsetMs',
    align: 'left',
    render: formatTaskDuration,
  },
  {
    title: 'State',
    dataIndex: 'state',
    align: 'left',
    render: (state, { processing }) => (processing ? <Tag type={PROCESSING_TAG.type}>Processing</Tag> : <TaskStateTag state={state} />),
  },
  {
    title: 'Duration',
    dataIndex: 'durationMs',
    align: 'right',
    render: (_, row) => journeyDurationLabel(row),
  },
  {
    title: 'Cause',
    dataIndex: 'cause',
    align: 'left',
    render: (cause, { requestUuid }) => (
      <div className="flex flex-wrap items-center gap-x-2">
        {cause}

        <RequestLink requestUuid={requestUuid} />
      </div>
    ),
  },
];

const llmCallColumns = [
  {
    title: 'Time',
    dataIndex: 'timestamp',
    align: 'left',
    render: (timestamp) => <Timestamp seconds={timestamp} />,
  },
  {
    title: 'Model',
    dataIndex: 'model',
    align: 'left',
    render: formatText,
  },
  {
    title: 'Input tokens',
    dataIndex: 'inputTokens',
    align: 'right',
    render: formatInt,
  },
  {
    title: 'Output tokens',
    dataIndex: 'outputTokens',
    align: 'right',
    render: formatInt,
  },
  {
    title: 'Cost',
    dataIndex: 'cost',
    align: 'right',
    render: formatCost,
  },
  {
    title: '',
    dataIndex: 'requestUuid',
    align: 'right',
    render: (requestUuid) => <RequestLink requestUuid={requestUuid} />,
  },
];

export { journeyColumns, llmCallColumns, refusedCallColumns };

export default columns;
