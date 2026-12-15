import { useGetA2aTasksWithRange } from '@State/a2a/vertical-hooks';
import {
  Board, DataTable, NewHeader, SectionTitle,
} from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import { selectedRowKey } from '../requests/helpers';
import columns from './columns';
import { SELECTED_TASK_PARAM, TASKS_PAGE_PARAM } from './constants';
import { taskKey } from './helpers';

function TasksList() {
  const [searchParams, setSearchParams] = useSearchParams();
  const page = Number(searchParams.get(TASKS_PAGE_PARAM)) || 1;
  const selectedTaskParam = searchParams.get(SELECTED_TASK_PARAM);

  const { data } = useGetA2aTasksWithRange({ page });
  const items = data?.items ?? [];
  const total = data?.total;
  const size = data?.size;

  const selectedKey = selectedRowKey(items.map(taskKey), selectedTaskParam);
  const totalLabel = total === 1 ? '1 task' : `${total} tasks`;

  const handleOnTableChange = (pagination) => {
    setSearchParams((prev) => {
      prev.set(TASKS_PAGE_PARAM, pagination.current);
      prev.delete(SELECTED_TASK_PARAM);
      return prev;
    });
  };

  const handleOnRow = (task) => ({
    onClick: () => {
      setSearchParams((prev) => {
        prev.set(SELECTED_TASK_PARAM, taskKey(task));
        return prev;
      });
    },
  });

  const handleOnRowClassName = (task) => {
    if (taskKey(task) === selectedKey) {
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
            current: page,
            pageSize: size,
            showSizeChanger: false,
            total,
          }}
          rowClassName={handleOnRowClassName}
          rowKey={taskKey}
          size="small"
        />
      )}
      mainProps={{ padding: 'none' }}
      width="100%"
    />
  );
}

export default TasksList;
