import { CredentialLink, GroupLink } from '@Container/pages/tracing/list/body/requests/entity-links';
import { DATE_FORMAT } from '@Src/constants';
import { formatInt, formatText } from '@Src/helpers/column-formatters';
import { RelativeDateTime } from '@radicalbit/radicalbit-design-system';
import { toMillis } from './helpers';
import TaskId from './task-id';
import TaskStateTag from './task-state-tag';

function Owner({ ownerKeyName, ownerGroupName, ownerGroupUuid }) {
  return (
    <div className="flex flex-col">
      <CredentialLink apiKeyName={ownerKeyName} />

      <span className="text-xs">
        <GroupLink groupName={ownerGroupName} groupUuid={ownerGroupUuid} />
      </span>
    </div>
  );
}

function Updated({ updatedAt }) {
  const timestamp = toMillis(updatedAt);

  if (!timestamp) {
    return '--';
  }

  return <RelativeDateTime format={DATE_FORMAT} formatTooltip={DATE_FORMAT} timestamp={timestamp} withTooltip />;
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
    render: (state, { denied }) => <TaskStateTag denied={denied} state={state} />,
  },
  {
    title: 'Created by',
    dataIndex: 'ownerKeyName',
    align: 'left',
    render: (_, record) => <Owner {...record} />,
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
    render: (updatedAt) => <Updated updatedAt={updatedAt} />,
  },
];

// The same table lists the refused calls: their reason in the State column, their caller and their time.
const REFUSED_TITLES = { state: 'Reason', ownerKeyName: 'Caller', updatedAt: 'Time' };

const refusedColumns = columns.map((column) => ({ ...column, title: REFUSED_TITLES[column.dataIndex] ?? column.title }));

export { refusedColumns };

export default columns;
