import Lucide from '@Components/lucide';
import { DATE_FORMAT, DEFAULT_POLLING_INTERVAL } from '@Src/constants';
import { formatInt, formatText } from '@Src/helpers/column-formatters';
import { useGetA2aTaskByIdVertical, useGetA2aTasksWithRange } from '@State/a2a/vertical-hooks';
import {
  Board, CopyToClipboard, NewHeader, RelativeDateTime, Spin, Tag, TextWithBold, Timeline, Void,
} from '@radicalbit/radicalbit-design-system';
import { TriangleAlert } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { PanelError } from '../errors';
import { RELATIVE_DATE_REFRESH_SECONDS, RELATIVE_DATE_THRESHOLD } from '../requests/constants';
import { RequestLink } from '../requests/entity-links';
import { selectedRowKey } from '../requests/helpers';
import PanelSkeleton from '../requests/panel-skeleton';
import Step from '../requests/step';
import { SELECTED_TASK_PARAM, TASKS_PAGE_PARAM } from './constants';
import {
  formatTaskDuration, journeyCallerName, refusalLabel, taskKey, taskTimelineItems,
} from './helpers';
import Journey from './journey';
import LlmUsage from './llm-usage';
import PanelHeader from './panel-header';
import TaskStateTag from './task-state-tag';

function TaskPanel() {
  const [searchParams] = useSearchParams();
  const page = Number(searchParams.get(TASKS_PAGE_PARAM)) || 1;
  const selectedTaskParam = searchParams.get(SELECTED_TASK_PARAM);

  const { data: tasksData } = useGetA2aTasksWithRange({ page });
  const items = tasksData?.items ?? [];

  const selectedKey = selectedRowKey(items.map(taskKey), selectedTaskParam);
  const task = items.find((item) => taskKey(item) === selectedKey);

  const {
    currentData, data, error, isError, isFetching, isSuccess, refetch,
  } = useGetA2aTaskByIdVertical(task);

  usePollingGetTaskById(task);

  const isFirstLoad = isFetching && !data;
  const isSwitching = isFetching && !currentData && !!data;

  if (isFirstLoad) {
    return <PanelSkeleton label="Selected task" />;
  }

  if (isError) {
    return <IsError error={error} isFetching={isFetching} refetch={refetch} />;
  }

  if (isSwitching) {
    return (
      <Spin spinning>
        <TaskDetail detail={data} />
      </Spin>
    );
  }

  if (!isSuccess || !currentData) {
    return false;
  }

  return <TaskDetail detail={currentData} />;
}

function TaskDetail({ detail }) {
  const {
    agentAlias, ownerGroupName, ownerGroupUuid, ownerKeyName, routeName, state, taskId,
  } = detail.task;

  return (
    <section aria-label="Selected task" className="flex flex-col gap-4">
      <PanelHeader
        callerLabel="Created by"
        groupName={ownerGroupName}
        groupUuid={ownerGroupUuid}
        icon={<CopyToClipboard link={taskId} tooltip={{ mouseEnterDelay: 0 }} />}
        keyName={ownerKeyName}
        routeName={routeName}
        title={agentAlias}
        titleSuffix={<TaskStateTag state={state} />}
      />

      <Summary task={detail.task} />

      <Journey callerName={journeyCallerName(detail)} journey={detail.journey} />

      <LlmUsage llm={detail.llm} />

      <TaskTimeline events={detail.events} />
    </section>
  );
}

function Summary({ task }) {
  const { contextId, createdAt, hops, taskId, updatedAt } = task;

  return (
    <div className="flex flex-wrap items-center gap-x-7 gap-y-2">
      <TextWithBold bold={<span className="font-mono">{taskId}</span>} size="small" text="Task" textProps={{ type: 'secondary' }} />

      <TextWithBold bold={<span className="font-mono">{formatText(contextId)}</span>} size="small" text="Context" textProps={{ type: 'secondary' }} />

      <TextWithBold bold={formatInt(hops)} size="small" text="Hops" textProps={{ type: 'secondary' }} />

      <TextWithBold bold={<RelativeDateTime format={DATE_FORMAT} formatTooltip={DATE_FORMAT} refreshInterval={RELATIVE_DATE_REFRESH_SECONDS} threshold={RELATIVE_DATE_THRESHOLD} timestamp={createdAt * 1000} withTooltip />} size="small" text="Created" textProps={{ type: 'secondary' }} />

      <TextWithBold bold={<RelativeDateTime format={DATE_FORMAT} formatTooltip={DATE_FORMAT} refreshInterval={RELATIVE_DATE_REFRESH_SECONDS} threshold={RELATIVE_DATE_THRESHOLD} timestamp={updatedAt * 1000} withTooltip />} size="small" text="Updated" textProps={{ type: 'secondary' }} />
    </div>
  );
}

function TaskTimeline({ events }) {
  const steps = taskTimelineItems(events);
  const firstTime = steps[0]?.time;
  const callLabel = steps.length === 1 ? '· 1 call' : `· ${steps.length} calls`;

  const items = steps.map(({
    denied, fields, key, method, offsetMs, requestUuid, tone,
  }) => ({
    key,
    tone,
    title: formatTaskDuration(offsetMs),
    content: <Step fields={fields} title={<StepTitle denied={denied} method={method} requestUuid={requestUuid} />} />,
  }));

  return (
    <Board
      header={(
        <NewHeader
          details={{ one: firstTime && <span className="text-xs"><RelativeDateTime format={DATE_FORMAT} formatTooltip={DATE_FORMAT} refreshInterval={RELATIVE_DATE_REFRESH_SECONDS} threshold={RELATIVE_DATE_THRESHOLD} timestamp={firstTime} withTooltip /></span> }}
          padding="none"
          title={<TextWithBold bold={callLabel} boldProps={{ type: 'secondary' }} text={<strong>Timeline</strong>} />}
        />
      )}
      main={items.length > 0
        ? <Timeline items={items} mode="start" titleSpan={3} />
        : <Void description="No A2A call recorded for this task yet." size="small" title="No calls" />}
      mainProps={{ divider: true }}
      width="100%"
    />
  );
}

function StepTitle({ denied, method, requestUuid }) {
  if (denied) {
    return (
      <div className="flex items-center gap-2">
        <strong className="font-mono">{method}</strong>

        <Tag type="error">{`Refused · ${refusalLabel(denied)}`}</Tag>

        <RequestLink requestUuid={requestUuid} />
      </div>
    );
  }

  return (
    <div className="flex items-center gap-2">
      <strong className="font-mono">{method}</strong>

      <RequestLink requestUuid={requestUuid} />
    </div>
  );
}

function IsError({ error, isFetching, refetch }) {
  if (error?.status === 404) {
    return (
      <Board
        main={(
          <Void
            description="The task does not exist in this project"
            image={<Lucide icon={TriangleAlert} />}
            size="small"
            title="Task not found"
          />
        )}
        width="100%"
      />
    );
  }

  return <PanelError isFetching={isFetching} refetch={refetch} title="Unable to load the task" />;
}

const usePollingGetTaskById = (task) => {
  const [pollingInterval, setPollingInterval] = useState(DEFAULT_POLLING_INTERVAL);

  const { isError } = useGetA2aTaskByIdVertical(task, { pollingInterval });

  useEffect(() => {
    if (isError) {
      setPollingInterval(0);
    } else {
      setPollingInterval(DEFAULT_POLLING_INTERVAL);
    }
  }, [isError]);
};

export default TaskPanel;
