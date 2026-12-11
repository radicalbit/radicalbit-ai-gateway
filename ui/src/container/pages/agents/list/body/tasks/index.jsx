import Lucide from '@Components/lucide';
import { A2A_SEARCH_PARAMS, useGetA2aTasksVertical } from '@State/a2a/vertical-hooks';
import {
  Board, Button, DataTable, Skeleton, Void,
} from '@radicalbit/radicalbit-design-system';
import { Inbox, TriangleAlert } from 'lucide-react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { isSelectedTask, taskDetailUrl, taskRowKey } from '../../../helpers';
import VerticalResizableDivider from '../vertical-resizable-divider';
import columns from './columns';
import Filters from './filters';

const tableHeight = { height: '20rem', width: '100%' };

function Tasks() {
  return (
    <div className="flex flex-col gap-4 h-full p-4">
      <Filters />

      <TasksTable />

      <VerticalResizableDivider />
    </div>
  );
}

function TasksTable() {
  const { data, isError, isLoading, isFetching, refetch } = useGetA2aTasksVertical();

  if (isLoading) {
    return <Skeleton.Node active style={tableHeight} />;
  }

  if (isError) {
    return <IsError isFetching={isFetching} refetch={refetch} />;
  }

  if (!data?.total) {
    return <IsEmpty />;
  }

  return <IsSuccess data={data} />;
}

function IsError({ isFetching, refetch }) {
  return (
    <Board
      main={(
        <Void
          actions={<Button loading={isFetching} onClick={refetch}>Retry</Button>}
          description={(
            <>
              This might be temporary
              <br />
              please retry later
            </>
          )}
          image={<Lucide icon={TriangleAlert} />}
          style={tableHeight}
          title="Unable to load A2A tasks"
        />
      )}
      width="100%"
    />
  );
}

function IsEmpty() {
  return (
    <Board
      main={(
        <Void
          description="No A2A task matches these filters yet. Tasks appear here as soon as an agent is called through the gateway."
          image={<Lucide icon={Inbox} />}
          style={tableHeight}
          title="No tasks"
        />
      )}
      width="100%"
    />
  );
}

function IsSuccess({ data }) {
  const navigate = useNavigate();
  const params = useParams();
  const [, setSearchParams] = useSearchParams();

  const handleOnTableChange = (pagination) => {
    setSearchParams((prev) => {
      prev.set(A2A_SEARCH_PARAMS.page, pagination.current);
      return prev;
    });
  };

  const handleOnRowClick = (record) => {
    navigate(taskDetailUrl(record, window.location.search));
  };

  return (
    <DataTable
      clickable
      columns={columns}
      dataSource={data.items}
      onChange={handleOnTableChange}
      onRow={(record) => ({
        onClick: () => {
          handleOnRowClick(record);
        },
      })}
      pagination={{
        current: data.page,
        pageSize: data.size,
        total: data.total,
        hideOnSinglePage: true,
      }}
      rowClassName={(record) => (isSelectedTask(record, params) ? DataTable.ROW_PRIMARY_LIGHT : undefined)}
      rowKey={taskRowKey}
      size="small"
    />
  );
}

export default Tasks;
