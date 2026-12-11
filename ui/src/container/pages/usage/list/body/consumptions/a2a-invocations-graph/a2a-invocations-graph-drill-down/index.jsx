import Lucide from '@Components/lucide';
import useDarkModeChart, { updateTheme } from '@Hooks/use-chart-dark-mode';
import { useGetGroupQuery } from '@State/groups/api';
import { useGetKeyQuery } from '@State/keys/api';
import withChartAria from '@Helpers/chart-aria';
import {
  useGetA2aInvocationsByGroupStreamWithRange,
  useGetA2aInvocationsByKeyStreamWithRange,
  useGetA2aInvocationsByAgentStreamWithRange,
} from '@State/usage/vertical-hooks';
import {
  Board, Button, Spinner, Void,
} from '@radicalbit/radicalbit-design-system';
import ReactEChartsCore from 'echarts-for-react/esm/core';
import { BarChart } from 'echarts/charts';
import {
  AriaComponent,
  DataZoomComponent,
  GraphicComponent,
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components';
import * as echarts from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { ArrowLeft, TriangleAlert } from 'lucide-react';
import { useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { A2A_GROUP_BY } from '../group-by';
import option from './option';

echarts.use([AriaComponent,
  BarChart,
  GridComponent,
  TooltipComponent,
  DataZoomComponent,
  GraphicComponent,
  LegendComponent,
  CanvasRenderer,
  TitleComponent,
]);

const chartWidthAndHeight = {
  width: '100%',
  height: '25rem',
};

const UNRESOLVED_ALIAS_LABEL = 'Unresolved alias';

function A2aInvocationsGraphDrillDown() {
  const [retryNonce, setRetryNonce] = useState(0);

  const { data } = useA2aDrillDownChart(retryNonce);

  const handleOnRetry = () => {
    setRetryNonce((prev) => prev + 1);
  };

  if (data?.isSseLoading) {
    return <IsLoading />;
  }

  if (data?.isSseError) {
    return <IsError onRetry={handleOnRetry} />;
  }

  if (!data?.chart?.data?.length) {
    return <IsEmpty />;
  }

  if (!data?.isSseSuccess) {
    return false;
  }

  return <IsSuccess chart={data.chart} />;
}

function IsLoading() {
  return (
    <div className="relative">
      <Board
        main={(
          <>
            <Void
              actions={<Spinner spinning />}
              description="Fetching the latest A2A invocations. The chart will appear as soon as it is ready."
              style={chartWidthAndHeight}
              title="Loading A2A Invocations"
            />

            <BackButton />
          </>
        )}
        size="xsmall"
      />
    </div>
  );
}

function IsError({ onRetry }) {
  return (
    <div className="relative">
      <Board
        main={(
          <>
            <Void
              actions={<Button onClick={onRetry}>Retry</Button>}
              description={(
                <>
                  This might be temporary
                  <br />
                  please retry later
                </>
              )}
              image={<Lucide icon={TriangleAlert} />}
              style={chartWidthAndHeight}
              title="Unable to load A2A invocations"
            />

            <BackButton />
          </>
        )}
        size="xsmall"
      />
    </div>
  );
}

function IsEmpty() {
  return (
    <div className="relative">
      <Board
        main={(
          <>
            <Void
              description="No A2A invocations data available yet. Chart will appear automatically when some data arrived."
              style={chartWidthAndHeight}
              title="A2A Invocations Overview"
            />

            <BackButton />
          </>
        )}
        size="xsmall"
      />
    </div>
  );
}

function IsSuccess({ chart }) {
  const [searchParams] = useSearchParams();
  const drillDownEntity = searchParams.get('a2aDrillDownEntity');
  const chartRef = useRef(null);

  const series = useMemo(() => (chart?.data || []).map(({ name, data: d }) => ({
    name: name || UNRESOLVED_ALIAS_LABEL,
    data: d || [],
  })), [chart?.data]);

  const handleOnChartReady = () => {
    updateTheme(chartRef);
  };

  useDarkModeChart(chartRef, series);

  return (
    <div className="relative">
      <ReactEChartsCore
        echarts={echarts}
        lazyUpdate
        notMerge={false}
        onChartReady={handleOnChartReady}
        option={withChartAria(option({
          xAxisData: chart?.timestamp || [],
          series,
          granularity: chart?.granularity,
          total: chart?.total,
          drillDownEntity,
        }))}
        ref={chartRef}
        style={{
          ...chartWidthAndHeight,
          borderRadius: 'var(--coo-border-radius-small)',
          overflow: 'hidden',
        }}
      />

      <BackButton />
    </div>
  );
}

function BackButton() {
  const [, setSearchParams] = useSearchParams();

  const handleOnClick = () => {
    setSearchParams((prev) => {
      prev.delete('a2aDrillDownEntity');
      prev.delete('a2aDrillDownId');
      return prev;
    });
  };

  return (
    <div className="absolute right-8 top-4 z-10">
      <Button onClick={handleOnClick} suffix={<Label />} type="primary">
        <Lucide icon={ArrowLeft} />
      </Button>
    </div>
  );
}

function Label() {
  const [searchParams] = useSearchParams();
  const a2aDrillDownEntity = searchParams.get('a2aDrillDownEntity');
  const a2aDrillDownId = searchParams.get('a2aDrillDownId');

  const { data: groupData, isLoading: isLoadingGroup } = useGetGroupQuery(a2aDrillDownId, { skip: a2aDrillDownEntity !== A2A_GROUP_BY.groups.key });
  const { data: keyData, isLoading: isLoadingKey } = useGetKeyQuery(a2aDrillDownId, { skip: a2aDrillDownEntity !== A2A_GROUP_BY.credentials.key });

  if (isLoadingGroup || isLoadingKey) {
    return <span>Loading ...</span>;
  }

  switch (a2aDrillDownEntity) {
    case A2A_GROUP_BY.agents.key:
      return <span>{`Agent: ${a2aDrillDownId}`}</span>;

    case A2A_GROUP_BY.groups.key:
      return <span>{`Group: ${groupData?.name}`}</span>;

    case A2A_GROUP_BY.credentials.key:
      return <span>{`Credential: ${keyData?.name}`}</span>;

    default:
      return <span />;
  }
}

const useA2aDrillDownChart = (retryNonce) => {
  const [searchParams] = useSearchParams();
  const a2aDrillDownEntity = searchParams.get('a2aDrillDownEntity');
  const a2aDrillDownId = searchParams.get('a2aDrillDownId');
  const routes = searchParams.get('routes')
    ? searchParams.get('routes').split(',')
    : [];

  const isAgents = a2aDrillDownEntity === A2A_GROUP_BY.agents.key;
  const isGroups = a2aDrillDownEntity === A2A_GROUP_BY.groups.key;
  const isKeys = a2aDrillDownEntity === A2A_GROUP_BY.credentials.key;

  const agentResult = useGetA2aInvocationsByAgentStreamWithRange(
    { agentAlias: a2aDrillDownId, routes, retryNonce },
    { skip: !isAgents },
  );

  const groupResult = useGetA2aInvocationsByGroupStreamWithRange(
    { groupUuid: a2aDrillDownId, routes, retryNonce },
    { skip: !isGroups },
  );

  const keyResult = useGetA2aInvocationsByKeyStreamWithRange(
    { keyUuid: a2aDrillDownId, routes, retryNonce },
    { skip: !isKeys },
  );

  switch (a2aDrillDownEntity) {
    case A2A_GROUP_BY.groups.key:
      return groupResult;
    case A2A_GROUP_BY.credentials.key:
      return keyResult;
    default:
      return agentResult;
  }
};

export default A2aInvocationsGraphDrillDown;
