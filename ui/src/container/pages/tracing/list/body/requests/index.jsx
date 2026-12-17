import Lucide from '@Components/lucide';
import { useGetRequestsWithRange } from '@State/requests/vertical-hooks';
import {
  Board,
  Skeleton,
  Void,
} from '@radicalbit/radicalbit-design-system';
import { Inbox } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { ListError } from '../errors';
import useClearSelectionOnFilterChange from '../use-clear-selection-on-filter-change';
import useResetPageWhenOutOfRange from '../use-reset-page-when-out-of-range';
import { FILTER_PARAMS, REQUESTS_PAGE_PARAM, SELECTED_REQUEST_PARAM } from './constants';
import RequestPanel from './panel';
import PanelSkeleton from './panel-skeleton';
import RequestsList from './list';

const SELECTION_PARAMS = [SELECTED_REQUEST_PARAM, REQUESTS_PAGE_PARAM];

function Requests() {
  const [searchParams] = useSearchParams();
  const page = Number(searchParams.get(REQUESTS_PAGE_PARAM)) || 1;

  const {
    data, isError, isFetching, isLoading, isSuccess, refetch,
  } = useGetRequestsWithRange({ page });
  const items = data?.items ?? [];
  const total = data?.total;

  const isPageOutOfRange = items.length === 0 && total > 0;

  useClearSelectionOnFilterChange(FILTER_PARAMS, SELECTION_PARAMS);

  useResetPageWhenOutOfRange(isPageOutOfRange, SELECTION_PARAMS);

  if (isLoading) {
    return (
      <div className="flex flex-row flex-wrap items-start gap-4">
        <div className="c-observability__pane">
          <Board main={<Skeleton active block />} width="100%" />
        </div>

        <div className="c-observability__pane">
          <PanelSkeleton />
        </div>
      </div>
    );
  }

  if (isError) {
    return <ListError isFetching={isFetching} refetch={refetch} title="Unable to load requests" />;
  }

  if (items.length === 0 && !isPageOutOfRange) {
    return <IsEmpty />;
  }

  if (!isSuccess || isPageOutOfRange) {
    return false;
  }

  return (
    <div className="flex flex-row flex-wrap items-start gap-4">
      <div className="c-observability__pane">
        <RequestsList />
      </div>

      <div className="c-observability__pane c-observability__panel">
        <RequestPanel />
      </div>
    </div>
  );
}

function IsEmpty() {
  return (
    <Board
      main={(
        <Void
          description="No request matches the filters. Try a wider time range or fewer filters."
          image={<Lucide icon={Inbox} />}
          size="small"
          title="No requests"
        />
      )}
      width="100%"
    />
  );
}

export default Requests;
