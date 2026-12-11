-- +goose Up
-- A2A invocation identity, promoted out of the attributes map like the MCP
-- columns of migrations 009 and 010. One A2A_INVOCATION event is written per
-- JSON-RPC call to an agent behind a route, refusals included.
--
-- The method is a protocol verb and the agent alias is checked against the
-- route's configured agents. The task and context ids come from the caller or
-- the agent, so they are plain String, not LowCardinality. The state is the
-- last TASK_STATE_* seen, empty when none was. A2A_DENIED is the refusal
-- reason, empty when the call was forwarded.
--
-- A task's history is looked up by A2A_TASK_ID, which is not in the ORDER BY
-- of event: the bloom filter skips the granules within a partition.
--
-- No backfill. Older events read as empty values and zero hops.
ALTER TABLE default.event
    ADD COLUMN IF NOT EXISTS A2A_METHOD String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_AGENT String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_TASK_ID String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_CONTEXT_ID String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_STATE String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_HOPS UInt16 DEFAULT 0,
    ADD COLUMN IF NOT EXISTS A2A_DENIED String DEFAULT '';

ALTER TABLE default.event
    ADD INDEX IF NOT EXISTS idx_a2a_task_id A2A_TASK_ID TYPE bloom_filter(0.01) GRANULARITY 1;

-- +goose Down
ALTER TABLE default.event
    DROP INDEX IF EXISTS idx_a2a_task_id;

ALTER TABLE default.event
    DROP COLUMN IF EXISTS A2A_METHOD,
    DROP COLUMN IF EXISTS A2A_AGENT,
    DROP COLUMN IF EXISTS A2A_TASK_ID,
    DROP COLUMN IF EXISTS A2A_CONTEXT_ID,
    DROP COLUMN IF EXISTS A2A_STATE,
    DROP COLUMN IF EXISTS A2A_HOPS,
    DROP COLUMN IF EXISTS A2A_DENIED;
