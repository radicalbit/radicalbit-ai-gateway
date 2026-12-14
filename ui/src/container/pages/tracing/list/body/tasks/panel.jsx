import HtmlAnchor from '@Components/html-anchor';
import Lucide from '@Components/lucide';
import useModals, { modals } from '@Hooks/use-modals';
import { DATE_FORMAT } from '@Src/constants';
import { formatInt } from '@Src/helpers/column-formatters';
import dateFormatter from '@Src/helpers/date-formatter';
import formatCost from '@Src/helpers/format-cost';
import { A2A_SEARCH_PARAMS, useGetA2aTaskVertical, useGetA2aTasksTabVertical } from '@State/a2a/vertical-hooks';
import {
  Board, Button, CopyToClipboard, NewHeader, RelativeDateTime, SectionTitle, Skeleton, Spin, Tag, TextWithBold, Timeline, Void,
} from '@radicalbit/radicalbit-design-system';
import { ChevronRight, TriangleAlert } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { CredentialLink, GroupLink } from '../requests/entity-links';
import {
  inputWaitLabel, selectedRefusedCall, selectedTask, shortTaskId, taskJourneySteps, taskTimelineItems, toMillis,
} from './helpers';
import TaskStateTag from './task-state-tag';

const TIME_FORMAT = 'HH:mm:ss';

function TaskPanel() {
  const [searchParams] = useSearchParams();

  const { data: rowsData, refused } = useGetA2aTasksTabVertical();
  const selection = searchParams.get(A2A_SEARCH_PARAMS.task);

  if (refused) {
    const call = selectedRefusedCall(rowsData?.items, selection);

    return call ? <RefusedCallDetail call={call} /> : false;
  }

  return <SelectedTask task={selectedTask(rowsData?.items, selection)} />;
}

function SelectedTask({ task }) {
  const {
    currentData, data, error, isError, isFetching, isSuccess, refetch,
  } = useGetA2aTaskVertical(task);

  const isFirstLoad = isFetching && !data;
  const isSwitching = isFetching && !currentData && !!data;

  if (isFirstLoad) {
    return <IsLoading />;
  }

  if (isError) {
    return <IsError error={error} isFetching={isFetching} refetch={refetch} />;
  }

  if (isSwitching && data.task) {
    return (
      <Spin spinning>
        <TaskDetail detail={data} />
      </Spin>
    );
  }

  if (!isSuccess || !currentData?.task) {
    return false;
  }

  return <TaskDetail detail={currentData} />;
}

function TaskDetail({ detail }) {
  return (
    <section aria-label="Selected task" className="flex flex-col gap-4">
      <Header task={detail.task} />

      <Summary task={detail.task} />

      <TaskJourney journey={detail.journey} />

      <LlmCost llm={detail.llm} />

      <TaskTimeline events={detail.events} />
    </section>
  );
}

function Header({ task }) {
  const {
    agentAlias, ownerGroupName, ownerGroupUuid, ownerKeyName, routeName, state, taskId,
  } = task;

  return (
    <NewHeader
      padding="none"
      title={(
        <SectionTitle
          icon={<CopyToClipboard link={taskId} tooltip={{ mouseEnterDelay: 0 }} />}
          level={2}
          subtitle={(
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              <TextWithBold bold={<CredentialLink apiKeyName={ownerKeyName} />} size="small" text="Created by" textProps={{ type: 'secondary' }} />

              <TextWithBold bold={<GroupLink groupName={ownerGroupName} groupUuid={ownerGroupUuid} />} size="small" text="Group" textProps={{ type: 'secondary' }} />

              <TextWithBold bold={routeName} size="small" text="Route" textProps={{ type: 'secondary' }} />
            </div>
          )}
          title={`${agentAlias} · ${shortTaskId(taskId)}`}
          titleSuffix={<TaskStateTag state={state} />}
        />
      )}
    />
  );
}

// A refused call has no task, so no timeline nor LLM cost: who called which agent, why it was refused, its request.
function RefusedCallDetail({ call }) {
  const {
    agentAlias, denied, hops, method, ownerGroupName, ownerGroupUuid, ownerKeyName, requestUuid, routeName, updatedAt,
  } = call;

  return (
    <section aria-label="Selected refused call" className="flex flex-col gap-4">
      <NewHeader
        padding="none"
        title={(
          <SectionTitle
            level={2}
            subtitle={(
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                <TextWithBold bold={<CredentialLink apiKeyName={ownerKeyName} />} size="small" text="Caller" textProps={{ type: 'secondary' }} />

                <TextWithBold bold={<GroupLink groupName={ownerGroupName} groupUuid={ownerGroupUuid} />} size="small" text="Group" textProps={{ type: 'secondary' }} />

                <TextWithBold bold={routeName} size="small" text="Route" textProps={{ type: 'secondary' }} />
              </div>
            )}
            title={method ? `${agentAlias} · ${method}` : agentAlias}
            titleSuffix={<TaskStateTag denied={denied} />}
          />
        )}
      />

      <div className="flex flex-wrap items-center gap-x-7 gap-y-2">
        <TextWithBold bold={formatInt(hops)} size="small" text="Hops" textProps={{ type: 'secondary' }} />

        <TextWithBold bold={<When timestamp={updatedAt} />} size="small" text="Refused" textProps={{ type: 'secondary' }} />

        <RequestLink requestUuid={requestUuid} />
      </div>
    </section>
  );
}

function Summary({ task }) {
  const { contextId, createdAt, hops, updatedAt } = task;

  return (
    <div className="flex flex-wrap items-center gap-x-7 gap-y-2">
      <TextWithBold bold={formatInt(hops)} size="small" text="Hops" textProps={{ type: 'secondary' }} />

      <TextWithBold bold={<When timestamp={createdAt} />} size="small" text="Created" textProps={{ type: 'secondary' }} />

      <TextWithBold bold={<When timestamp={updatedAt} />} size="small" text="Updated" textProps={{ type: 'secondary' }} />

      {/* In the body, not the header subtitle: a full context id would wrap and get clipped there. */}
      <TextWithBold bold={<span className="font-mono">{contextId || '--'}</span>} size="small" text="Context" textProps={{ type: 'secondary' }} />
    </div>
  );
}

function When({ timestamp }) {
  const ms = toMillis(timestamp);

  if (!ms) {
    return '--';
  }

  return <RelativeDateTime format={DATE_FORMAT} formatTooltip={DATE_FORMAT} timestamp={ms} withTooltip />;
}

// The states the gateway saw the task go through, each with how long it lasted, and the time it waited for its caller.
function TaskJourney({ journey }) {
  const steps = taskJourneySteps(journey?.states);
  const waitProps = journey?.inputWaitOngoing ? { type: 'warning' } : undefined;

  return (
    <Board
      header={<SectionTitle size="small" subtitle="The states the gateway saw the task go through" title="Journey" />}
      main={steps.length > 0
        ? (
          <div className="flex flex-col gap-3">
            <TextWithBold bold={inputWaitLabel(journey)} boldProps={waitProps} size="small" text="Waiting for input" textProps={{ type: 'secondary' }} />

            <div className="flex flex-wrap items-center gap-x-1 gap-y-2">
              {steps.map(({ duration, key, state, time }, index) => (
                <JourneyStep key={key} duration={duration} first={index === 0} state={state} time={time} />
              ))}
            </div>
          </div>
        )
        : <Void description="No state change recorded for this task yet." size="small" title="No journey" />}
      width="100%"
    />
  );
}

// The current state has no duration yet: it shows when it began.
function JourneyStep({ duration, first, state, time }) {
  const at = time ? dateFormatter(time, TIME_FORMAT) : '--';

  return (
    <span className="flex items-center gap-1" title={`Since ${at}`}>
      {!first && <Lucide icon={ChevronRight} />}

      <TaskStateTag state={state} />

      <span className="color-secondary-01">{duration ?? `since ${at}`}</span>
    </span>
  );
}

// The LLM calls tagged with this task id (X-RB-Tags a2a_task_id), summed by the gateway.
function LlmCost({ llm }) {
  return (
    <Board
      header={<SectionTitle size="small" subtitle="LLM requests tagged with this task" title="LLM cost" />}
      main={(
        <div className="flex flex-wrap items-center gap-x-7 gap-y-2">
          <TextWithBold bold={formatInt(llm?.calls ?? 0)} size="small" text="Calls" textProps={{ type: 'secondary' }} />

          <TextWithBold bold={formatInt(llm?.inputTokens ?? 0)} size="small" text="Input tokens" textProps={{ type: 'secondary' }} />

          <TextWithBold bold={formatInt(llm?.outputTokens ?? 0)} size="small" text="Output tokens" textProps={{ type: 'secondary' }} />

          <TextWithBold bold={formatCost(llm?.cost ?? 0)} size="small" text="Cost" textProps={{ type: 'secondary' }} />
        </div>
      )}
      width="100%"
    />
  );
}

function TaskTimeline({ events = [] }) {
  const steps = taskTimelineItems(events);
  const callLabel = steps.length === 1 ? '· 1 call' : `· ${steps.length} calls`;

  const items = steps.map(({
    key, time, title, refused, tone, fields, requestUuid,
  }) => ({
    key,
    tone,
    title: time ? dateFormatter(time, TIME_FORMAT) : '--',
    content: <Step fields={fields} refused={refused} requestUuid={requestUuid} title={title} />,
  }));

  return (
    <Board
      header={(
        <NewHeader
          padding="none"
          title={<TextWithBold bold={callLabel} boldProps={{ type: 'secondary' }} text={<strong>Timeline</strong>} />}
        />
      )}
      main={items.length > 0
        ? <Timeline items={items} mode="start" titleSpan={4} />
        : <Void description="No A2A call recorded for this task yet." size="small" title="No calls" />}
      mainProps={{ divider: true }}
      width="100%"
    />
  );
}

function Step({ fields, refused, requestUuid, title }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center gap-2">
        {refused ? <Tag type="error">{title}</Tag> : <strong className="font-mono">{title}</strong>}

        <RequestLink requestUuid={requestUuid} />
      </div>

      <div className="flex flex-wrap gap-1">
        {fields.map(({ name, value }) => (
          <Tag key={name} type="secondary">
            {`${name} `}

            <strong>{value}</strong>
          </Tag>
        ))}
      </div>
    </div>
  );
}

// Opens the request detail and its trace, as the Requests tab does.
function RequestLink({ requestUuid }) {
  const { showModal } = useModals();

  if (!requestUuid) {
    return false;
  }

  const handleOnClick = () => {
    showModal(modals.TRACE_DETAIL, { requestUuid });
  };

  return <HtmlAnchor onClick={handleOnClick}>Open request</HtmlAnchor>;
}

function IsLoading() {
  return (
    <section aria-busy aria-label="Selected task" className="flex flex-col gap-4">
      <Skeleton active paragraph={{ rows: 2 }} />

      <Skeleton active paragraph={{ rows: 5 }} />
    </section>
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

  return (
    <Board
      main={(
        <Void
          actions={<Button loading={isFetching} onClick={refetch}>Retry</Button>}
          description="This might be temporary, please retry later"
          image={<Lucide icon={TriangleAlert} />}
          size="small"
          title="Unable to load the task"
        />
      )}
      width="100%"
    />
  );
}

export default TaskPanel;
