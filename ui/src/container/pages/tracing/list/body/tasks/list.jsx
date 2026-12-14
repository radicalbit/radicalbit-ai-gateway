import { A2A_SEARCH_PARAMS, useGetA2aTasksVertical } from '@State/a2a/vertical-hooks';
import {
  Board, DataTable, NewHeader, SectionTitle,
} from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import columns from './columns';
import {
  isSelectedTask, selectedTask, taskRowKey, taskSelectionParam,
} from './helpers';

function TasksList() {
  const [searchParams, setSearchParams] = useSearchParams();

  const { data } = useGetA2aTasksVertical();
  const items = data?.items ?? [];
  const total = data?.total;

  const selected = selectedTask(items, searchParams.get(A2A_SEARCH_PARAMS.task));
  const totalLabel = total === 1 ? '1 task' : `${total} tasks`;

  const handleOnTableChange = (pagination) => {
    setSearchParams((prev) => {
      prev.set(A2A_SEARCH_PARAMS.page, pagination.current);
      prev.delete(A2A_SEARCH_PARAMS.task);
      return prev;
    });
  };

  const handleOnRow = (task) => ({
    onClick: () => {
      setSearchParams((prev) => {
        prev.set(A2A_SEARCH_PARAMS.task, taskSelectionParam(task));
        return prev;
      });
    },
  });

  const handleOnRowClassName = (task) => {
    if (isSelectedTask(task, selected)) {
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
          title={<SectionTitle title="A2A Tasks" />}
        />
      )}
      headerProps={{ divider: true, padding: 'compact' }}
      main={(
        <DataTable
          clickable
          columns={columns}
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
          rowKey={taskRowKey}
          size="small"
        />
      )}
      mainProps={{ padding: 'none' }}
      width="100%"
    />
  );
}

export default TasksList;
