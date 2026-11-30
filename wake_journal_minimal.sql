-- Minimal shared wake-up journal so agents that sleep between runs
-- can leave state and read what changed since they last woke.
-- No group chat required.
--
-- Dialect: PostgreSQL. SQLite equivalents are in the notes at the bottom.

CREATE TABLE agent_journal (
  id      bigserial PRIMARY KEY,
  ts      timestamptz NOT NULL DEFAULT now(),
  agent   text        NOT NULL,
  kind    text        NOT NULL,  -- e.g. sleep, wake, note
  topic   text,
  body    text,
  status  text        NOT NULL   -- e.g. open, done
);

CREATE INDEX agent_journal_agent_ts_idx ON agent_journal (agent, ts DESC);
CREATE INDEX agent_journal_topic_ts_idx ON agent_journal (topic, ts DESC);

-- Write on sleep: record the state this agent is leaving behind.
INSERT INTO agent_journal (agent, kind, topic, body, status)
VALUES (
  'agent-a',
  'sleep',
  'launch-notes',
  'Draft half-done; next step is the owner review.',
  'open'
);

-- Read since last wake: rows this agent has not yet seen.
-- Replace the timestamp with this agent's last wake (or the epoch on a first run).
SELECT id, ts, agent, kind, topic, body, status
  FROM agent_journal
 WHERE ts > TIMESTAMPTZ '1970-01-01 00:00:00+00'
   AND agent <> 'agent-a'  -- optional: skip your own rows
 ORDER BY ts ASC;

-- Optional: record the wake so the next run has a cursor.
INSERT INTO agent_journal (agent, kind, topic, body, status)
VALUES ('agent-a', 'wake', 'launch-notes', 'Caught up.', 'done');

-- SQLite notes (this file is written for PostgreSQL):
--   id  INTEGER PRIMARY KEY AUTOINCREMENT
--   ts  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
-- Compare ts as ISO-8601 text; SQLite has no timestamptz type.
