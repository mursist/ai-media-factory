"""Bounded automatic text-only planning; never creates paid media jobs."""
import uuid

ORDER=("SCOUT","NEXUS","ATLAS","NOVA","PIXEL","ECHO","GUARD","PULSE")

def migrate(conn):
    conn.execute("ALTER TABLE factory_settings ADD COLUMN IF NOT EXISTS auto_drafts BOOLEAN NOT NULL DEFAULT false")
    conn.execute("ALTER TABLE factory_settings ADD COLUMN IF NOT EXISTS draft_limit INTEGER NOT NULL DEFAULT 1 CHECK(draft_limit BETWEEN 1 AND 4)")
    conn.execute("""CREATE TABLE IF NOT EXISTS auto_draft_runs (
      content_id BIGINT PRIMARY KEY REFERENCES contents(id),
      run_day DATE NOT NULL, pipeline_id TEXT NOT NULL)""")

def enqueue(conn,cid):
    previous=None
    pid=uuid.uuid4().hex
    for agent in ORDER:
        previous=conn.execute("INSERT INTO jobs(content_id,agent,pipeline_id,depends_on) VALUES (%s,%s,%s,%s) RETURNING id",(cid,agent,pid,previous)).fetchone()[0]
    return pid

def schedule(conn):
    # Single transaction; serialize automatic planners and queue control.
    paused,enabled,limit=conn.execute("SELECT paused,auto_drafts,draft_limit FROM factory_settings WHERE id=1 FOR UPDATE").fetchone()
    if paused or not enabled:return 0
    day=conn.execute("SELECT (now() AT TIME ZONE 'Europe/Istanbul')::date").fetchone()[0]
    count=conn.execute("SELECT count(*) FROM auto_draft_runs WHERE run_day=%s",(day,)).fetchone()[0]
    if count>=limit:return 0
    # Choose the channel with the least automatic drafts; keep at most one unfinished draft chain overall.
    if conn.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():return 0
    row=conn.execute("""SELECT c.id FROM contents c JOIN channels ch ON ch.id=c.channel_id
      WHERE c.stage='Fikir' AND ch.profile <> '{}'::jsonb
      AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.content_id=c.id)
      ORDER BY (SELECT count(*) FROM auto_draft_runs a JOIN contents old ON old.id=a.content_id WHERE old.channel_id=c.channel_id),c.id
      FOR UPDATE OF c SKIP LOCKED LIMIT 1""").fetchone()
    if not row:return 0
    pid=enqueue(conn,row[0])
    conn.execute("INSERT INTO auto_draft_runs(content_id,run_day,pipeline_id) VALUES (%s,%s,%s)",(row[0],day,pid))
    return 1
