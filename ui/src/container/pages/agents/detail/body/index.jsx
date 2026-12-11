import HtmlAnchor from '@Components/html-anchor';
import Lucide from '@Components/lucide';
import useModals, { modals } from '@Hooks/use-modals';
import { DATE_FORMAT, PathsEnum } from '@Src/constants';
import dateFormatter from '@Src/helpers/date-formatter';
import { formatInt } from '@Src/helpers/column-formatters';
import formatCost from '@Src/helpers/format-cost';
import { useGetA2aTaskVertical } from '@State/a2a/vertical-hooks';
import {
  Board, Button, NewHeader, RelativeDateTime, SectionTitle, Skeleton, Tag, TextWithBold, Timeline, Void,
} from '@radicalbit/radicalbit-design-system';
import { TriangleAlert } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { taskTimelineItems, toMillis } from '../../helpers';

const TIME_FORMAT = 'HH:mm:ss';

function AgentTaskDetail() {
  const {
    data, error, isError, isFetching, isLoading, refetch,
  } = useGetA2aTaskVertical();

  if (isLoading) {
    return <IsLoading />;
  }

  if (isError) {
    return <IsError error={error} isFetching={isFetching} refetch={refetch} />;
  }

  if (!data?.task) {
    return false;
  }

  return (
    <div className="flex flex-col gap-4">
      <Summary task={data.task} />

      <LlmCost llm={data.llm} />

      <TaskTimeline events={data.events} />
    </div>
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

// Opens the request detail and its trace, as Observability → Requests does.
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
    <div className="flex flex-col gap-4">
      <Skeleton active paragraph={{ rows: 2 }} />

      <Skeleton active paragraph={{ rows: 5 }} />
    </div>
  );
}

function IsError({ error, isFetching, refetch }) {
  const navigate = useNavigate();

  const handleOnBack = () => {
    const { search } = window.location;
    navigate(`/${PathsEnum.AGENTS}${search}`);
  };

  if (error?.status === 404) {
    return (
      <Board
        main={(
          <Void
            actions={<Button onClick={handleOnBack}>Back</Button>}
            description="The task does not exist in this project"
            image={<Lucide icon={TriangleAlert} />}
            title="Task not found"
          />
        )}
        type="secondary"
      />
    );
  }

  return (
    <Board
      main={(
        <Void
          actions={(
            <>
              <Button onClick={handleOnBack}>Back</Button>

              <Button loading={isFetching} onClick={refetch}>Retry</Button>
            </>
          )}
          description={(
            <>
              This might be temporary
              <br />
              please retry later
            </>
          )}
          image={<Lucide icon={TriangleAlert} />}
          title="Unable to load the task"
        />
      )}
    />
  );
}

export default AgentTaskDetail;
