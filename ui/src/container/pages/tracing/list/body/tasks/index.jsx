import Lucide from '@Components/lucide';
import { A2A_SEARCH_PARAMS, useGetA2aTasksVertical } from '@State/a2a/vertical-hooks';
import {
  Board, Button, Skeleton, Void,
} from '@radicalbit/radicalbit-design-system';
import { Inbox, TriangleAlert } from 'lucide-react';
import { useEffect, useRef } from 'react';
import { useNavigationType, useSearchParams } from 'react-router-dom';
import TasksList from './list';
import TaskPanel from './panel';

const FILTER_PARAMS = ['projectUuid', A2A_SEARCH_PARAMS.routes, A2A_SEARCH_PARAMS.agent, A2A_SEARCH_PARAMS.state];

function Tasks() {
  const { data, isError, isFetching, isLoading, refetch } = useGetA2aTasksVertical();

  useClearSelectionOnFilterChange();

  if (isLoading) {
    return (
      <div className="flex flex-row flex-wrap items-start gap-4">
        <div className="c-observability__pane">
          <Board main={<Skeleton active block />} width="100%" />
        </div>

        <div className="c-observability__pane">
          <Board main={<Skeleton active paragraph={{ rows: 6 }} />} width="100%" />
        </div>
      </div>
    );
  }

  if (isError) {
    return <IsError isFetching={isFetching} refetch={refetch} />;
  }

  if (!data?.total) {
    return <IsEmpty />;
  }

  return (
    <div className="flex flex-row flex-wrap items-start gap-4">
      <div className="c-observability__pane">
        <TasksList />
      </div>

      <div className="c-observability__pane c-observability__panel">
        <TaskPanel />
      </div>
    </div>
  );
}

function IsEmpty() {
  return (
    <Board
      main={(
        <Void
          description="No A2A task matches these filters yet. Tasks appear here as soon as an agent is called through the gateway."
          image={<Lucide icon={Inbox} />}
          size="small"
          title="No tasks"
        />
      )}
      width="100%"
    />
  );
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
          title="Unable to load A2A tasks"
        />
      )}
      width="100%"
    />
  );
}

// A filter change goes back to the first page and to its first task, as in the Requests tab.
function useClearSelectionOnFilterChange() {
  const navigationType = useNavigationType();
  const [searchParams, setSearchParams] = useSearchParams();
  const filtersKey = FILTER_PARAMS.map((name) => searchParams.getAll(name).join(',')).join('|');

  const previousFiltersKey = useRef(filtersKey);

  useEffect(() => {
    if (previousFiltersKey.current === filtersKey) {
      return;
    }

    previousFiltersKey.current = filtersKey;

    if (navigationType !== 'PUSH') {
      return;
    }

    setSearchParams((prev) => {
      prev.delete(A2A_SEARCH_PARAMS.task);
      prev.delete(A2A_SEARCH_PARAMS.page);
      return prev;
    }, { replace: true });
  }, [filtersKey, navigationType, setSearchParams]);
}

export default Tasks;
