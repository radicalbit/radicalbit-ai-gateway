import { formatInt } from '@Src/helpers/column-formatters';
import formatCost from '@Src/helpers/format-cost';
import {
  Board, DataTable, SectionTitle, TextWithBold, Void,
} from '@radicalbit/radicalbit-design-system';
import { llmCallColumns } from './columns';

function LlmUsage({ llm }) {
  const calls = llm?.calls ?? 0;
  const cost = llm?.cost;
  const inputTokens = llm?.inputTokens;
  const items = llm?.items ?? [];
  const outputTokens = llm?.outputTokens;

  return (
    <Board
      header={<SectionTitle size="small" subtitle="Model calls the agent made while working on this task (requests tagged with this task id)" title="LLM usage" />}
      main={calls > 0
        ? (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-x-7 gap-y-2">
              <TextWithBold bold={formatInt(calls)} size="small" text="Calls" textProps={{ type: 'secondary' }} />

              <TextWithBold bold={formatInt(inputTokens)} size="small" text="Input tokens" textProps={{ type: 'secondary' }} />

              <TextWithBold bold={formatInt(outputTokens)} size="small" text="Output tokens" textProps={{ type: 'secondary' }} />

              <TextWithBold bold={formatCost(cost)} size="small" text="Cost" textProps={{ type: 'secondary' }} />
            </div>

            {items.length > 0 && (
              <DataTable
                columns={llmCallColumns}
                dataSource={items}
                pagination={false}
                rowKey="requestUuid"
                size="small"
              />
            )}

            {calls > items.length && <span className="text-xs color-secondary-01">{`Showing the first ${items.length} of ${formatInt(calls)} calls.`}</span>}
          </div>
        )
        : <Void description="No LLM calls were tagged with this task." size="small" title="No LLM calls" />}
      width="100%"
    />
  );
}

export default LlmUsage;
