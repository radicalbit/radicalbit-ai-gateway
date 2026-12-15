import Lucide from '@Components/lucide';
import { DEFAULT_POLLING_INTERVAL } from '@Src/constants';
import { useGetA2aRefusedCallsWithRange, useGetA2aTasksWithRange } from '@State/a2a/vertical-hooks';
import {
  Board, Skeleton, Void,
} from '@radicalbit/radicalbit-design-system';
import { Inbox } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ListError } from '../errors';
import PanelSkeleton from '../requests/panel-skeleton';
import useClearSelectionOnFilterChange from '../use-clear-selection-on-filter-change';
import useResetPageWhenOutOfRange from '../use-reset-page-when-out-of-range';
import {
  FILTER_PARAMS, REFUSED_STATE_FILTER, SELECTED_REFUSED_CALL_PARAM, SELECTED_TASK_PARAM, TASKS_PAGE_PARAM,
} from './constants';
import TasksList from './list';
import TaskPanel from './panel';
import RefusedCallPanel from './refused-call-panel';
import RefusedCallsList from './refused-calls-list';

const SELECTION_PARAMS = [SELECTED_TASK_PARAM, SELECTED_REFUSED_CALL_PARAM, TASKS_PAGE_PARAM];

function Tasks() {
  const [searchParams] = useSearchParams();
  const page = Number(searchParams.get(TASKS_PAGE_PARAM)) || 1;
  const isRefused = searchParams.get('taskState') === REFUSED_STATE_FILTER;

  const tasks = useGetA2aTasksWithRange({ page }, { skip: isRefused });
  const refusedCalls = useGetA2aRefusedCallsWithRange({ page }, { skip: !isRefused });

  const {
    data, isError, isFetching, isLoading, isSuccess, refetch,
  } = isRefused ? refusedCalls : tasks;
  const items = data?.items ?? [];
  const total = data?.total;

  const isPageOutOfRange = items.length === 0 && total > 0;

  usePollingGetTasks(page, isRefused);

  usePollingGetRefusedCalls(page, isRefused);

  useClearSelectionOnFilterChange(FILTER_PARAMS, SELECTION_PARAMS);

  useResetPageWhenOutOfRange(isPageOutOfRange, SELECTION_PARAMS);

  if (isLoading) {
    return (
      <div className="flex flex-row flex-wrap items-start gap-4">
        <div className="c-observability__pane">
          <Board main={<Skeleton active block />} width="100%" />
        </div>

        <div className="c-observability__pane">
          <PanelSkeleton label={isRefused ? 'Selected refused call' : 'Selected task'} />
        </div>
      </div>
    );
  }

  if (isError) {
    return <ListError isFetching={isFetching} refetch={refetch} title={isRefused ? 'Unable to load refused calls' : 'Unable to load A2A tasks'} />;
  }

  if (items.length === 0 && !isPageOutOfRange) {
    return <IsEmpty isRefused={isRefused} />;
  }

  if (!isSuccess || isPageOutOfRange) {
    return false;
  }

  if (isRefused) {
    return (
      <div className="flex flex-row flex-wrap items-start gap-4">
        <div className="c-observability__pane">
          <RefusedCallsList />
        </div>

        <div className="c-observability__pane c-observability__panel">
          <RefusedCallPanel />
        </div>
      </div>
    );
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

function IsEmpty({ isRefused }) {
  const title = isRefused ? 'No refused calls' : 'No tasks';
  const description = isRefused
    ? 'No A2A call matching the filters was refused before a task existed.'
    : 'No A2A task matches the filters. Tasks appear here as soon as an agent is called through the gateway.';

  return (
    <Board
      main={(
        <Void
          description={description}
          image={<Lucide icon={Inbox} />}
          size="small"
          title={title}
        />
      )}
      width="100%"
    />
  );
}

const usePollingGetTasks = (page, isRefused) => {
  const [pollingInterval, setPollingInterval] = useState(DEFAULT_POLLING_INTERVAL);

  const { isError } = useGetA2aTasksWithRange({ page }, { pollingInterval, skip: isRefused });

  useEffect(() => {
    if (isError) {
      setPollingInterval(0);
    } else {
      setPollingInterval(DEFAULT_POLLING_INTERVAL);
    }
  }, [isError]);
};

const usePollingGetRefusedCalls = (page, isRefused) => {
  const [pollingInterval, setPollingInterval] = useState(DEFAULT_POLLING_INTERVAL);

  const { isError } = useGetA2aRefusedCallsWithRange({ page }, { pollingInterval, skip: !isRefused });

  useEffect(() => {
    if (isError) {
      setPollingInterval(0);
    } else {
      setPollingInterval(DEFAULT_POLLING_INTERVAL);
    }
  }, [isError]);
};

export default Tasks;
