CREATE TABLE IF NOT EXISTS spans (
    span_id            VARCHAR PRIMARY KEY,
    trace_id           VARCHAR NOT NULL,
    parent_span_id     VARCHAR,
    name               VARCHAR NOT NULL,
    start_time_ns      BIGINT NOT NULL,
    end_time_ns        BIGINT NOT NULL,
    duration_ms        DOUBLE NOT NULL,
    status_code        VARCHAR NOT NULL DEFAULT 'UNSET',
    status_message     VARCHAR,
    attributes         JSON NOT NULL DEFAULT '{}',
    agent_name         VARCHAR,
    agent_run_id       VARCHAR,
    tool_name          VARCHAR,
    model              VARCHAR,
    cost_usd           DOUBLE,
    tokens_input       INTEGER,
    tokens_output      INTEGER,
    ingested_at        TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_spans_trace_id ON spans(trace_id);
CREATE INDEX IF NOT EXISTS idx_spans_agent_run_id ON spans(agent_run_id);
CREATE INDEX IF NOT EXISTS idx_spans_agent_name_time ON spans(agent_name, start_time_ns);

CREATE TABLE IF NOT EXISTS traces (
    trace_id        VARCHAR PRIMARY KEY,
    root_span_id    VARCHAR,
    agent_name      VARCHAR,
    agent_run_id    VARCHAR,
    started_at      TIMESTAMP NOT NULL,
    ended_at        TIMESTAMP NOT NULL,
    duration_ms     DOUBLE NOT NULL,
    span_count      INTEGER NOT NULL,
    ingested_at     TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_traces_agent_name_time ON traces(agent_name, started_at);

CREATE TABLE IF NOT EXISTS agent_runs (
    run_id        VARCHAR PRIMARY KEY,
    agent_name    VARCHAR NOT NULL,
    started_at    TIMESTAMP NOT NULL,
    ended_at      TIMESTAMP,
    trace_ids     VARCHAR[] NOT NULL,
    metadata      JSON NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS eval_definitions (
    name          VARCHAR PRIMARY KEY,
    version       VARCHAR NOT NULL,
    description   VARCHAR,
    trigger       VARCHAR NOT NULL,
    threshold     DOUBLE NOT NULL DEFAULT 0.5,
    llm_judge     BOOLEAN NOT NULL DEFAULT FALSE,
    module_path   VARCHAR NOT NULL,
    registered_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS eval_results (
    id             UUID PRIMARY KEY DEFAULT uuid(),
    eval_name      VARCHAR NOT NULL,
    eval_version   VARCHAR NOT NULL,
    trace_id       VARCHAR NOT NULL,
    span_id        VARCHAR,
    score          DOUBLE NOT NULL,
    passed         BOOLEAN NOT NULL,
    reasoning      VARCHAR,
    metadata       JSON NOT NULL DEFAULT '{}',
    evaluated_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    execution_ms   DOUBLE NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_eval_results_trace ON eval_results(trace_id);
CREATE INDEX IF NOT EXISTS idx_eval_results_name_time ON eval_results(eval_name, evaluated_at);
