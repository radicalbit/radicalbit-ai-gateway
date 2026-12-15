import { DATE_FORMAT } from '@Src/constants';
import { formatInt, formatText } from '@Src/helpers/column-formatters';
import { useGetA2aRefusedCallsWithRange } from '@State/a2a/vertical-hooks';
import { RelativeDateTime, TextWithBold } from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import { RELATIVE_DATE_REFRESH_SECONDS, RELATIVE_DATE_THRESHOLD } from '../requests/constants';
import { RequestLink } from '../requests/entity-links';
import { selectedRequestUuid } from '../requests/helpers';
import { SELECTED_REFUSED_CALL_PARAM, TASKS_PAGE_PARAM } from './constants';
import PanelHeader from './panel-header';
import RefusalTag from './refusal-tag';

function RefusedCallPanel() {
  const [searchParams] = useSearchParams();
  const page = Number(searchParams.get(TASKS_PAGE_PARAM)) || 1;
  const requestUuid = searchParams.get(SELECTED_REFUSED_CALL_PARAM);

  const { data } = useGetA2aRefusedCallsWithRange({ page });
  const items = data?.items ?? [];

  const selectedUuid = selectedRequestUuid(items, requestUuid);
  const call = items.find((item) => item.requestUuid === selectedUuid);

  if (!call) {
    return false;
  }

  const {
    agentAlias, denied, groupName, groupUuid, hops, keyName, method, routeName, timestamp,
  } = call;

  return (
    <section aria-label="Selected refused call" className="flex flex-col gap-4">
      <PanelHeader
        callerLabel="Caller"
        groupName={groupName}
        groupUuid={groupUuid}
        keyName={keyName}
        routeName={routeName}
        title={agentAlias}
        titleSuffix={<RefusalTag denied={denied} />}
      />

      <div className="flex flex-wrap items-center gap-x-7 gap-y-2">
        <TextWithBold bold={formatText(method)} size="small" text="Method" textProps={{ type: 'secondary' }} />

        <TextWithBold bold={formatInt(hops)} size="small" text="Hops" textProps={{ type: 'secondary' }} />

        <TextWithBold bold={<RelativeDateTime format={DATE_FORMAT} formatTooltip={DATE_FORMAT} refreshInterval={RELATIVE_DATE_REFRESH_SECONDS} threshold={RELATIVE_DATE_THRESHOLD} timestamp={timestamp * 1000} withTooltip />} size="small" text="Refused" textProps={{ type: 'secondary' }} />

        <RequestLink requestUuid={selectedUuid} />
      </div>
    </section>
  );
}

export default RefusedCallPanel;
