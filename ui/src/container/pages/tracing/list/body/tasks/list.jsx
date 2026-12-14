import { A2A_SEARCH_PARAMS, useGetA2aTasksTabVertical } from '@State/a2a/vertical-hooks';
import {
  Board, DataTable, NewHeader, SectionTitle,
} from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import columns, { refusedColumns } from './columns';
import {
  isSelectedTask, selectedRefusedCall, selectedTask, taskRowKey, taskSelectionParam,
} from './helpers';

// The tasks, or with the Refused state filter the calls refused before any task existed, selected by request.
const TASKS_VIEW = {
  title: 'A2A Tasks',
  unit: ['task', 'tasks'],
  columns,
  rowKey: taskRowKey,
  selected: selectedTask,
  isSelected: isSelectedTask,
  selectionParam: taskSelectionParam,
};

const REFUSED_VIEW = {
  title: 'Refused calls',
  subtitle: 'Refused by the gateway before any task was created',
  unit: ['refused call', 'refused calls'],
  columns: refusedColumns,
  rowKey: 'requestUuid',
  selected: selectedRefusedCall,
  isSelected: (call, selected) => !!selected && call.requestUuid === selected.requestUuid,
  selectionParam: ({ requestUuid }) => requestUuid,
};

function TasksList() {
  const [searchParams, setSearchParams] = useSearchParams();

  const { data, refused } = useGetA2aTasksTabVertical();
  const items = data?.items ?? [];
  const total = data?.total;

  const view = refused ? REFUSED_VIEW : TASKS_VIEW;
  const selected = view.selected(items, searchParams.get(A2A_SEARCH_PARAMS.task));
  const totalLabel = `${total} ${total === 1 ? view.unit[0] : view.unit[1]}`;

  const handleOnTableChange = (pagination) => {
    setSearchParams((prev) => {
      prev.set(A2A_SEARCH_PARAMS.page, pagination.current);
      prev.delete(A2A_SEARCH_PARAMS.task);
      return prev;
    });
  };

  const handleOnRow = (row) => ({
    onClick: () => {
      setSearchParams((prev) => {
        prev.set(A2A_SEARCH_PARAMS.task, view.selectionParam(row));
        return prev;
      });
    },
  });

  const handleOnRowClassName = (row) => {
    if (view.isSelected(row, selected)) {
      return DataTable.ROW_PRIMARY_LIGHT;
    }

    return '';
  };

  return (
    <Board
      header={(
        <NewHeader
          details={{ one: <div className="text-xs">{totalLabel}</div> }}
          padding="none"
          title={<SectionTitle subtitle={view.subtitle} title={view.title} />}
        />
      )}
      headerProps={{ divider: true, padding: 'compact' }}
      main={(
        <DataTable
          clickable
          columns={view.columns}
          dataSource={items}
          onChange={handleOnTableChange}
          onRow={handleOnRow}
          pagination={{
            current: data?.page,
            hideOnSinglePage: true,
            pageSize: data?.size,
            showSizeChanger: false,
            total,
          }}
          rowClassName={handleOnRowClassName}
          rowKey={view.rowKey}
          size="small"
        />
      )}
      mainProps={{ padding: 'none' }}
      width="100%"
    />
  );
}

export default TasksList;
