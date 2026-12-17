import { useGetA2aRefusedCallsWithRange } from '@State/a2a/vertical-hooks';
import {
  Board, DataTable, NewHeader, SectionTitle,
} from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import { selectedRequestUuid } from '../requests/helpers';
import { refusedCallColumns } from './columns';
import { SELECTED_REFUSED_CALL_PARAM, TASKS_PAGE_PARAM } from './constants';

function RefusedCallsList() {
  const [searchParams, setSearchParams] = useSearchParams();
  const page = Number(searchParams.get(TASKS_PAGE_PARAM)) || 1;
  const requestUuid = searchParams.get(SELECTED_REFUSED_CALL_PARAM);

  const { data } = useGetA2aRefusedCallsWithRange({ page });
  const items = data?.items ?? [];
  const total = data?.total;
  const size = data?.size;

  const selectedUuid = selectedRequestUuid(items, requestUuid);
  const totalLabel = total === 1 ? '1 refused call' : `${total} refused calls`;

  const handleOnTableChange = (pagination) => {
    setSearchParams((prev) => {
      prev.set(TASKS_PAGE_PARAM, pagination.current);
      prev.delete(SELECTED_REFUSED_CALL_PARAM);
      return prev;
    });
  };

  const handleOnRow = (call) => ({
    onClick: () => {
      setSearchParams((prev) => {
        prev.set(SELECTED_REFUSED_CALL_PARAM, call.requestUuid);
        return prev;
      });
    },
  });

  const handleOnRowClassName = (call) => {
    if (call.requestUuid === selectedUuid) {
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
          title={<SectionTitle subtitle="Refused by the gateway before any task was created" title="Refused calls" />}
        />
      )}
      headerProps={{ divider: true, padding: 'compact' }}
      main={(
        <DataTable
          clickable
          columns={refusedCallColumns}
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
          rowKey="requestUuid"
          size="small"
        />
      )}
      mainProps={{ padding: 'none' }}
      width="100%"
    />
  );
}

export default RefusedCallsList;
