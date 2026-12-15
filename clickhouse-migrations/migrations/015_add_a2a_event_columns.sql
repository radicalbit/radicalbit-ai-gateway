-- +goose Up
-- A2A invocation identity, promoted out of the attributes map like the MCP
-- columns of migrations 009 and 010. One A2A_INVOCATION event is written per
-- JSON-RPC call to an agent behind a route, refusals included.
--
-- Two are bounded, so LowCardinality. The agent alias is checked against the
-- route's configured agents before it is recorded, and is empty when it did
-- not resolve. A2A_DENIED is the refusal reason the gateway names, empty when
-- the call was forwarded.
--
-- The others are plain String. The method is the caller's, checked against
-- nothing. The task and context ids come from the caller or the agent, and
-- the state is the last one the agent reported, empty when none was.
--
-- A task's history is looked up by A2A_TASK_ID, which is not in the ORDER BY
-- of event: the bloom filter skips the granules within a partition.
--
-- No backfill. Older events read as empty values and zero hops.
ALTER TABLE default.event
    ADD COLUMN IF NOT EXISTS A2A_METHOD String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_AGENT LowCardinality(String) DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_TASK_ID String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_CONTEXT_ID String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_STATE String DEFAULT '',
    ADD COLUMN IF NOT EXISTS A2A_HOPS UInt16 DEFAULT 0,
    ADD COLUMN IF NOT EXISTS A2A_DENIED LowCardinality(String) DEFAULT '';

ALTER TABLE default.event
    ADD INDEX IF NOT EXISTS idx_a2a_task_id A2A_TASK_ID TYPE bloom_filter(0.01) GRANULARITY 1;

-- Build the index for the parts already stored. Runs as a background
-- mutation; until it finishes, lookups still work, only slower.
ALTER TABLE default.event
    MATERIALIZE INDEX idx_a2a_task_id;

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
