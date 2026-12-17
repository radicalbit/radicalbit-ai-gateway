import InfoPopover from '@Components/info-popover';
import useNowSeconds from '@Components/limits/use-now-seconds';
import {
  Board, DataTable, SectionTitle, Tag, TextWithBold, Void,
} from '@radicalbit/radicalbit-design-system';
import classNames from 'classnames';
import { journeyColumns } from './columns';
import { PROCESSING_TAG } from './constants';
import {
  formatTaskDuration, isTerminalState, journeyBarWidths, journeyDurationLabel, journeyWaitingLabel,
  taskJourneyRows, taskJourneySummary, taskStateTag,
} from './helpers';
import TaskStateTag from './task-state-tag';

const ONGOING_TICK_MS = 1000;

function Journey({ callerName, journey }) {
  const last = journey?.states?.at(-1);
  const isOngoing = !!last && !isTerminalState(last.state);
  const nowSeconds = useNowSeconds(isOngoing ? ONGOING_TICK_MS : undefined);
  const rows = taskJourneyRows(journey, nowSeconds * 1000, callerName);

  return (
    <Board
      header={<SectionTitle size="small" subtitle="How the task's state changed, as seen by the gateway" title="Journey" />}
      main={rows.length > 0
        ? (
          <div className="flex flex-col gap-4">
            <JourneySummary rows={rows} />

            <JourneyBar rows={rows} />

            <DataTable
              columns={journeyColumns}
              dataSource={rows}
              pagination={false}
              rowKey="key"
              size="small"
            />
          </div>
        )
        : <Void description="No state change recorded for this task yet." size="small" title="No journey" />}
      width="100%"
    />
  );
}

function JourneySummary({ rows }) {
  const {
    final, singleResponse, state, totalMs, waitingMs, waitingOngoing, workingMs,
  } = taskJourneySummary(rows);

  return (
    <div className="flex flex-wrap items-center gap-x-7 gap-y-2">
      <TextWithBold bold={formatTaskDuration(totalMs)} size="small" text="Total time" textProps={{ type: 'secondary' }} />

      <TextWithBold
        bold={singleResponse ? `${formatTaskDuration(workingMs)} · single response` : formatTaskDuration(workingMs)}
        size="small"
        text="Working"
        textProps={{ type: 'secondary' }}
      />

      <TextWithBold
        bold={journeyWaitingLabel(waitingMs, waitingOngoing)}
        boldProps={waitingOngoing ? { type: 'warning' } : undefined}
        size="small"
        text="Waiting for input"
        textProps={{ type: 'secondary' }}
      />

      <TextWithBold bold={<TaskStateTag state={state} />} size="small" text={final ? 'Final state' : 'Current state'} textProps={{ type: 'secondary' }} />
    </div>
  );
}

function JourneyBar({ rows }) {
  const widths = journeyBarWidths(rows);

  return (
    <div aria-label="Time spent in each state" className="flex w-full h-3 gap-0.5" role="group">
      {rows.map((row, index) => (
        <div key={row.key} className="min-w-1 w-[var(--journey-segment-width)]" style={{ '--journey-segment-width': `${widths[index]}%` }}>
          <InfoPopover content={<SegmentInfo row={row} />} minWidth="200" triggerClassName="w-full h-3 align-top">
            <span className={classNames('block w-full h-3 rounded-sm', row.processing ? PROCESSING_TAG.className : taskStateTag(row.state).className)} />
          </InfoPopover>
        </div>
      ))}
    </div>
  );
}

function SegmentInfo({ row }) {
  const { cause, processing, state } = row;

  return (
    <div className="flex flex-col gap-1">
      <div>
        {processing ? <Tag type={PROCESSING_TAG.type}>Processing</Tag> : <TaskStateTag state={state} />}
      </div>

      <div>{journeyDurationLabel(row)}</div>

      <div className="text-xs color-secondary-01">{cause}</div>
    </div>
  );
}

export default Journey;
